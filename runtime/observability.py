"""
Observability and Monitoring

This module provides:
1. Structured logging (JSON format)
2. Metrics collection (Prometheus-compatible)
3. Health check utilities
4. Stuck execution detection

Observability enables:
- Detecting stuck agents
- Cancelling runs
- Resuming or replaying executions
- Performance monitoring
- Debugging production issues
"""

import logging
import json
import time
from typing import Dict, Any, Optional, List
from datetime import datetime, timedelta
from django.utils import timezone
from django.db.models import Q

from executions.models import AgentRun, ToolExecution, StateTransition


class StructuredLogger:
    """
    Structured logger that outputs JSON logs.
    
    This makes logs machine-readable for log aggregation systems
    like ELK, Datadog, Splunk, etc.
    """
    
    def __init__(self, name: str):
        """
        Initialize structured logger.
        
        Args:
            name: Logger name (typically module name)
        """
        self.logger = logging.getLogger(name)
        self.default_fields = {
            "service": "agenticworkflows",
            "logger": name
        }
    
    def _log(
        self,
        level: str,
        message: str,
        extra: Optional[Dict[str, Any]] = None
    ) -> None:
        """
        Log structured message.
        
        Args:
            level: Log level (debug, info, warning, error, critical)
            message: Human-readable message
            extra: Additional structured fields
        """
        log_data = {
            "timestamp": datetime.utcnow().isoformat(),
            "level": level.upper(),
            "message": message,
            **self.default_fields
        }
        
        if extra:
            log_data.update(extra)
        
        log_method = getattr(self.logger, level)
        log_method(json.dumps(log_data))
    
    def debug(self, message: str, **kwargs) -> None:
        """Log debug message"""
        self._log("debug", message, kwargs)
    
    def info(self, message: str, **kwargs) -> None:
        """Log info message"""
        self._log("info", message, kwargs)
    
    def warning(self, message: str, **kwargs) -> None:
        """Log warning message"""
        self._log("warning", message, kwargs)
    
    def error(self, message: str, **kwargs) -> None:
        """Log error message"""
        self._log("error", message, kwargs)
    
    def critical(self, message: str, **kwargs) -> None:
        """Log critical message"""
        self._log("critical", message, kwargs)


class MetricsCollector:
    """
    Metrics collector for Prometheus-style metrics.
    
    In production, this would integrate with a metrics backend like:
    - Prometheus (via prometheus_client)
    - StatsD
    - Datadog
    - CloudWatch
    
    For now, this is a simple in-memory collector with export capability.
    """
    
    def __init__(self):
        """Initialize metrics collector."""
        self._counters: Dict[str, float] = {}
        self._gauges: Dict[str, float] = {}
        self._histograms: Dict[str, List[float]] = {}
    
    def increment_counter(self, name: str, value: float = 1.0, labels: Optional[Dict[str, str]] = None) -> None:
        """
        Increment a counter metric.
        
        Args:
            name: Metric name
            value: Amount to increment
            labels: Optional labels for multi-dimensional metrics
        """
        key = self._make_key(name, labels)
        self._counters[key] = self._counters.get(key, 0.0) + value
    
    def set_gauge(self, name: str, value: float, labels: Optional[Dict[str, str]] = None) -> None:
        """
        Set a gauge metric.
        
        Args:
            name: Metric name
            value: Current value
            labels: Optional labels
        """
        key = self._make_key(name, labels)
        self._gauges[key] = value
    
    def observe_histogram(self, name: str, value: float, labels: Optional[Dict[str, str]] = None) -> None:
        """
        Record a histogram observation.
        
        Args:
            name: Metric name
            value: Observed value
            labels: Optional labels
        """
        key = self._make_key(name, labels)
        if key not in self._histograms:
            self._histograms[key] = []
        self._histograms[key].append(value)
    
    def _make_key(self, name: str, labels: Optional[Dict[str, str]]) -> str:
        """Create metric key from name and labels"""
        if not labels:
            return name
        label_str = ",".join(f"{k}={v}" for k, v in sorted(labels.items()))
        return f"{name}{{{label_str}}}"
    
    def export_prometheus(self) -> str:
        """
        Export metrics in Prometheus text format.
        
        Returns:
            Prometheus-formatted metrics
        """
        lines = []
        
        # Counters
        for key, value in self._counters.items():
            lines.append(f"{key} {value}")
        
        # Gauges
        for key, value in self._gauges.items():
            lines.append(f"{key} {value}")
        
        # Histograms (simplified - just avg, min, max)
        for key, values in self._histograms.items():
            if values:
                lines.append(f"{key}_sum {sum(values)}")
                lines.append(f"{key}_count {len(values)}")
                lines.append(f"{key}_min {min(values)}")
                lines.append(f"{key}_max {max(values)}")
                lines.append(f"{key}_avg {sum(values) / len(values)}")
        
        return "\n".join(lines)


# Global metrics collector
_metrics = MetricsCollector()


def get_metrics_collector() -> MetricsCollector:
    """Get the global metrics collector."""
    return _metrics


class StuckExecutionDetector:
    """
    Detects stuck agent runs and tool executions.
    
    An execution is considered stuck if:
    - It's in 'running' state
    - Last heartbeat was more than threshold ago
    
    This enables automated recovery:
    - Mark as failed
    - Retry
    - Alert operators
    """
    
    def __init__(
        self,
        agent_run_timeout: int = 300,  # 5 minutes
        tool_execution_timeout: int = 600  # 10 minutes
    ):
        """
        Initialize stuck execution detector.
        
        Args:
            agent_run_timeout: Seconds without heartbeat before agent run is stuck
            tool_execution_timeout: Seconds without heartbeat before tool execution is stuck
        """
        self.agent_run_timeout = agent_run_timeout
        self.tool_execution_timeout = tool_execution_timeout
        self.logger = StructuredLogger(__name__)
    
    def find_stuck_agent_runs(self) -> List[AgentRun]:
        """
        Find agent runs that appear to be stuck.
        
        Returns:
            List of stuck AgentRun instances
        """
        threshold = timezone.now() - timedelta(seconds=self.agent_run_timeout)
        
        stuck_runs = AgentRun.objects.filter(
            state=AgentRun.STATE_RUNNING,
            last_heartbeat_at__lt=threshold
        )
        
        return list(stuck_runs)
    
    def find_stuck_tool_executions(self) -> List[ToolExecution]:
        """
        Find tool executions that appear to be stuck.
        
        Returns:
            List of stuck ToolExecution instances
        """
        threshold = timezone.now() - timedelta(seconds=self.tool_execution_timeout)
        
        stuck_executions = ToolExecution.objects.filter(
            state=ToolExecution.STATE_RUNNING,
            last_heartbeat_at__lt=threshold
        )
        
        return list(stuck_executions)
    
    def mark_stuck_as_failed(self) -> Dict[str, int]:
        """
        Mark stuck executions as failed.
        
        Returns:
            Dict with counts of marked executions
        """
        from executions.services import AgentRunService, ToolExecutionService
        
        stuck_runs = self.find_stuck_agent_runs()
        stuck_tools = self.find_stuck_tool_executions()
        
        # Mark agent runs as failed
        for agent_run in stuck_runs:
            self.logger.warning(
                "Marking stuck agent run as failed",
                agent_run_id=str(agent_run.id),
                last_heartbeat=agent_run.last_heartbeat_at.isoformat() if agent_run.last_heartbeat_at else None
            )
            
            AgentRunService.mark_failed(
                agent_run,
                error_message="Agent run stuck - no heartbeat received",
                error_details={
                    "type": "StuckExecution",
                    "timeout_seconds": self.agent_run_timeout
                }
            )
        
        # Mark tool executions as failed
        for tool_execution in stuck_tools:
            self.logger.warning(
                "Marking stuck tool execution as failed",
                tool_execution_id=str(tool_execution.id),
                last_heartbeat=tool_execution.last_heartbeat_at.isoformat() if tool_execution.last_heartbeat_at else None
            )
            
            ToolExecutionService.mark_failed(
                tool_execution,
                error_message="Tool execution stuck - no heartbeat received",
                error_details={
                    "type": "StuckExecution",
                    "timeout_seconds": self.tool_execution_timeout
                }
            )
        
        return {
            "stuck_agent_runs": len(stuck_runs),
            "stuck_tool_executions": len(stuck_tools)
        }


class ExecutionMetricsCollector:
    """
    Collects metrics about execution performance.
    
    Tracks:
    - Execution counts by state
    - Execution durations
    - Tool usage patterns
    - Error rates
    """
    
    def __init__(self, metrics: MetricsCollector):
        """
        Initialize execution metrics collector.
        
        Args:
            metrics: Global metrics collector
        """
        self.metrics = metrics
    
    def collect_agent_run_metrics(self) -> None:
        """Collect metrics about agent runs."""
        # Count by state
        for state_choice in AgentRun.STATE_CHOICES:
            state = state_choice[0]
            count = AgentRun.objects.filter(state=state).count()
            self.metrics.set_gauge(
                "agent_runs_by_state",
                count,
                labels={"state": state}
            )
        
        # Calculate durations for completed runs
        completed_runs = AgentRun.objects.filter(
            state__in=[
                AgentRun.STATE_COMPLETED,
                AgentRun.STATE_FAILED,
                AgentRun.STATE_CANCELLED
            ],
            started_at__isnull=False,
            finished_at__isnull=False
        )
        
        for run in completed_runs:
            duration = (run.finished_at - run.started_at).total_seconds()
            self.metrics.observe_histogram(
                "agent_run_duration_seconds",
                duration,
                labels={"state": run.state}
            )
    
    def collect_tool_execution_metrics(self) -> None:
        """Collect metrics about tool executions."""
        # Count by state
        for state_choice in ToolExecution.STATE_CHOICES:
            state = state_choice[0]
            count = ToolExecution.objects.filter(state=state).count()
            self.metrics.set_gauge(
                "tool_executions_by_state",
                count,
                labels={"state": state}
            )
        
        # Tool usage counts
        from django.db.models import Count
        tool_counts = ToolExecution.objects.values('tool__name').annotate(
            count=Count('id')
        )
        
        for item in tool_counts:
            self.metrics.set_gauge(
                "tool_execution_count",
                item['count'],
                labels={"tool": item['tool__name']}
            )


class HealthCheck:
    """
    Health check utilities for monitoring.
    
    Provides endpoints to check:
    - Database connectivity
    - System resource usage
    - Stuck execution counts
    """
    
    @staticmethod
    def check_database() -> Dict[str, Any]:
        """
        Check database connectivity.
        
        Returns:
            Health status dict
        """
        try:
            # Simple query to verify DB access
            count = AgentRun.objects.count()
            return {
                "status": "healthy",
                "message": "Database accessible",
                "agent_runs_count": count
            }
        except Exception as e:
            return {
                "status": "unhealthy",
                "message": f"Database error: {e}"
            }
    
    @staticmethod
    def check_stuck_executions() -> Dict[str, Any]:
        """
        Check for stuck executions.
        
        Returns:
            Health status dict
        """
        detector = StuckExecutionDetector()
        stuck_runs = detector.find_stuck_agent_runs()
        stuck_tools = detector.find_stuck_tool_executions()
        
        total_stuck = len(stuck_runs) + len(stuck_tools)
        
        if total_stuck > 0:
            return {
                "status": "warning",
                "message": f"Found {total_stuck} stuck executions",
                "stuck_agent_runs": len(stuck_runs),
                "stuck_tool_executions": len(stuck_tools)
            }
        else:
            return {
                "status": "healthy",
                "message": "No stuck executions detected"
            }
    
    @staticmethod
    def full_health_check() -> Dict[str, Any]:
        """
        Run full health check.
        
        Returns:
            Combined health status
        """
        db_health = HealthCheck.check_database()
        stuck_health = HealthCheck.check_stuck_executions()
        
        overall_status = "healthy"
        if db_health["status"] == "unhealthy":
            overall_status = "unhealthy"
        elif stuck_health["status"] == "warning":
            overall_status = "warning"
        
        return {
            "status": overall_status,
            "timestamp": datetime.utcnow().isoformat(),
            "checks": {
                "database": db_health,
                "stuck_executions": stuck_health
            }
        }
