"""
Execution State Management Services

These services manage the lifecycle of agent runs and tool executions.
All state transitions are tracked for observability.
"""

from typing import Dict, Any, Optional
from django.db import transaction
from django.utils import timezone
from django.core.exceptions import ValidationError

from executions.models import AgentRun, ToolExecution, StateTransition
from agents.models import Agent


class StateTransitionError(Exception):
    """Raised when an invalid state transition is attempted"""
    pass


class StateTransitionService:
    """
    Manages state transitions with audit logging.
    
    Valid transitions:
    - submitted -> running
    - running -> completed/failed/cancelled
    - submitted -> cancelled (if never started)
    """
    
    # Define valid state transitions
    VALID_TRANSITIONS = {
        "submitted": ["running", "cancelled"],
        "running": ["completed", "failed", "cancelled"],
        "completed": [],  # Terminal state
        "failed": [],     # Terminal state
        "cancelled": [],  # Terminal state
    }
    
    @staticmethod
    def _validate_transition(from_state: str, to_state: str) -> None:
        """Validate that a state transition is legal"""
        if to_state not in StateTransitionService.VALID_TRANSITIONS.get(from_state, []):
            raise StateTransitionError(
                f"Invalid state transition: {from_state} -> {to_state}"
            )
    
    @staticmethod
    @transaction.atomic
    def transition_agent_run(
        agent_run: AgentRun,
        to_state: str,
        reason: str = "",
        metadata: Optional[Dict[str, Any]] = None
    ) -> None:
        """
        Transition an agent run to a new state.
        
        Args:
            agent_run: The agent run to transition
            to_state: Target state
            reason: Human-readable reason for transition
            metadata: Additional context
        """
        from_state = agent_run.state
        
        # Validate transition
        StateTransitionService._validate_transition(from_state, to_state)
        
        # Update state
        agent_run.state = to_state
        
        # Update timestamps
        now = timezone.now()
        if to_state == AgentRun.STATE_RUNNING and not agent_run.started_at:
            agent_run.started_at = now
        elif to_state in [AgentRun.STATE_COMPLETED, AgentRun.STATE_FAILED, AgentRun.STATE_CANCELLED]:
            agent_run.finished_at = now
        
        agent_run.save()
        
        # Log transition
        StateTransition.objects.create(
            agent_run=agent_run,
            from_state=from_state,
            to_state=to_state,
            reason=reason,
            metadata=metadata or {}
        )
    
    @staticmethod
    @transaction.atomic
    def transition_tool_execution(
        tool_execution: ToolExecution,
        to_state: str,
        reason: str = "",
        metadata: Optional[Dict[str, Any]] = None
    ) -> None:
        """
        Transition a tool execution to a new state.
        
        Args:
            tool_execution: The tool execution to transition
            to_state: Target state
            reason: Human-readable reason for transition
            metadata: Additional context
        """
        from_state = tool_execution.state
        
        # Validate transition
        StateTransitionService._validate_transition(from_state, to_state)
        
        # Update state
        tool_execution.state = to_state
        
        # Update timestamps
        now = timezone.now()
        if to_state == ToolExecution.STATE_RUNNING and not tool_execution.started_at:
            tool_execution.started_at = now
        elif to_state in [ToolExecution.STATE_COMPLETED, ToolExecution.STATE_FAILED, ToolExecution.STATE_CANCELLED]:
            tool_execution.finished_at = now
        
        tool_execution.save()
        
        # Log transition
        StateTransition.objects.create(
            tool_execution=tool_execution,
            from_state=from_state,
            to_state=to_state,
            reason=reason,
            metadata=metadata or {}
        )


class AgentRunService:
    """
    Service for managing agent run lifecycle.
    """
    
    @staticmethod
    @transaction.atomic
    def create_agent_run(
        agent: Agent,
        input_data: Dict[str, Any],
        metadata: Optional[Dict[str, Any]] = None
    ) -> AgentRun:
        """
        Create a new agent run in submitted state.
        
        Args:
            agent: The agent to run
            input_data: Input data for the agent
            metadata: Optional metadata for debugging
            
        Returns:
            Created AgentRun instance
        """
        if not agent.is_active:
            raise ValidationError(f"Agent {agent.name} is not active")
        
        if not agent.materialized_spec:
            raise ValidationError(f"Agent {agent.name} has no materialized spec")
        
        agent_run = AgentRun.objects.create(
            agent=agent,
            input_data=input_data,
            state=AgentRun.STATE_SUBMITTED,
            max_steps=agent.max_steps,
            metadata=metadata or {}
        )
        
        # Log initial state
        StateTransition.objects.create(
            agent_run=agent_run,
            from_state="",
            to_state=AgentRun.STATE_SUBMITTED,
            reason="Agent run created"
        )
        
        return agent_run
    
    @staticmethod
    @transaction.atomic
    def mark_running(agent_run: AgentRun) -> None:
        """Mark an agent run as running"""
        StateTransitionService.transition_agent_run(
            agent_run,
            AgentRun.STATE_RUNNING,
            reason="Agent runner started execution"
        )
    
    @staticmethod
    @transaction.atomic
    def mark_completed(
        agent_run: AgentRun,
        final_result: Dict[str, Any]
    ) -> None:
        """Mark an agent run as completed with final result"""
        agent_run.final_result = final_result
        agent_run.save(update_fields=['final_result'])
        
        StateTransitionService.transition_agent_run(
            agent_run,
            AgentRun.STATE_COMPLETED,
            reason="Agent completed successfully"
        )
    
    @staticmethod
    @transaction.atomic
    def mark_failed(
        agent_run: AgentRun,
        error_message: str,
        error_details: Optional[Dict[str, Any]] = None
    ) -> None:
        """Mark an agent run as failed"""
        agent_run.error_message = error_message
        agent_run.error_details = error_details
        agent_run.save(update_fields=['error_message', 'error_details'])
        
        StateTransitionService.transition_agent_run(
            agent_run,
            AgentRun.STATE_FAILED,
            reason=error_message
        )
    
    @staticmethod
    @transaction.atomic
    def mark_cancelled(agent_run: AgentRun, reason: str = "") -> None:
        """Mark an agent run as cancelled"""
        StateTransitionService.transition_agent_run(
            agent_run,
            AgentRun.STATE_CANCELLED,
            reason=reason or "Cancelled by user"
        )
    
    @staticmethod
    @transaction.atomic
    def record_heartbeat(agent_run: AgentRun) -> None:
        """Record a heartbeat from the agent runner"""
        agent_run.last_heartbeat_at = timezone.now()
        agent_run.save(update_fields=['last_heartbeat_at'])
    
    @staticmethod
    @transaction.atomic
    def increment_step(agent_run: AgentRun) -> None:
        """Increment the current step counter"""
        agent_run.current_step += 1
        agent_run.save(update_fields=['current_step'])


class ToolExecutionService:
    """
    Service for managing tool execution lifecycle.
    
    All tool executions are asynchronous at the orchestration layer.
    """
    
    @staticmethod
    @transaction.atomic
    def create_tool_execution(
        agent_run: AgentRun,
        tool_id: str,
        step_number: int,
        input_args: Dict[str, Any]
    ) -> ToolExecution:
        """
        Create a new tool execution in submitted state.
        
        Args:
            agent_run: Parent agent run
            tool_id: UUID of the tool to execute
            step_number: Step number in the agent run
            input_args: Arguments for the tool
            
        Returns:
            Created ToolExecution instance
        """
        from tools.models import Tool
        
        tool = Tool.objects.get(id=tool_id)
        
        tool_execution = ToolExecution.objects.create(
            agent_run=agent_run,
            tool=tool,
            step_number=step_number,
            input_args=input_args,
            state=ToolExecution.STATE_SUBMITTED
        )
        
        # Log initial state
        StateTransition.objects.create(
            tool_execution=tool_execution,
            from_state="",
            to_state=ToolExecution.STATE_SUBMITTED,
            reason="Tool execution created"
        )
        
        return tool_execution
    
    @staticmethod
    @transaction.atomic
    def mark_running(
        tool_execution: ToolExecution,
        executor_metadata: Optional[Dict[str, Any]] = None
    ) -> None:
        """Mark a tool execution as running"""
        if executor_metadata:
            tool_execution.executor_metadata = executor_metadata
            tool_execution.save(update_fields=['executor_metadata'])
        
        StateTransitionService.transition_tool_execution(
            tool_execution,
            ToolExecution.STATE_RUNNING,
            reason="Tool executor started"
        )
    
    @staticmethod
    @transaction.atomic
    def mark_completed(
        tool_execution: ToolExecution,
        output_result: Dict[str, Any]
    ) -> None:
        """Mark a tool execution as completed with output"""
        tool_execution.output_result = output_result
        tool_execution.save(update_fields=['output_result'])
        
        StateTransitionService.transition_tool_execution(
            tool_execution,
            ToolExecution.STATE_COMPLETED,
            reason="Tool executed successfully"
        )
    
    @staticmethod
    @transaction.atomic
    def mark_failed(
        tool_execution: ToolExecution,
        error_message: str,
        error_details: Optional[Dict[str, Any]] = None
    ) -> None:
        """Mark a tool execution as failed"""
        tool_execution.error_message = error_message
        tool_execution.error_details = error_details
        tool_execution.save(update_fields=['error_message', 'error_details'])
        
        StateTransitionService.transition_tool_execution(
            tool_execution,
            ToolExecution.STATE_FAILED,
            reason=error_message
        )
    
    @staticmethod
    @transaction.atomic
    def mark_cancelled(tool_execution: ToolExecution, reason: str = "") -> None:
        """Mark a tool execution as cancelled"""
        StateTransitionService.transition_tool_execution(
            tool_execution,
            ToolExecution.STATE_CANCELLED,
            reason=reason or "Cancelled by system"
        )
    
    @staticmethod
    @transaction.atomic
    def record_heartbeat(tool_execution: ToolExecution) -> None:
        """Record a heartbeat from the tool executor"""
        tool_execution.last_heartbeat_at = timezone.now()
        tool_execution.save(update_fields=['last_heartbeat_at'])
