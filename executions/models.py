import uuid
from django.db import models
from django.utils import timezone
from agents.models import Agent
from tools.models import Tool


class AgentRun(models.Model):
    """
    Represents a single execution of an agent.
    State transitions: submitted -> running -> completed/failed/cancelled
    """
    STATE_SUBMITTED = "submitted"
    STATE_RUNNING = "running"
    STATE_COMPLETED = "completed"
    STATE_FAILED = "failed"
    STATE_CANCELLED = "cancelled"

    STATE_CHOICES = [
        (STATE_SUBMITTED, "Submitted"),
        (STATE_RUNNING, "Running"),
        (STATE_COMPLETED, "Completed"),
        (STATE_FAILED, "Failed"),
        (STATE_CANCELLED, "Cancelled"),
    ]

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    agent = models.ForeignKey(Agent, on_delete=models.CASCADE, related_name="runs")
    
    # Input to the agent
    input_data = models.JSONField()
    
    # Final result (only populated on completion)
    final_result = models.JSONField(null=True, blank=True)
    
    # Current state
    state = models.CharField(
        max_length=20, 
        choices=STATE_CHOICES, 
        default=STATE_SUBMITTED,
        db_index=True
    )
    
    # Error tracking
    error_message = models.TextField(blank=True)
    error_details = models.JSONField(null=True, blank=True)
    
    # Step tracking
    current_step = models.IntegerField(default=0)
    max_steps = models.IntegerField()  # Copied from agent at creation time
    
    # Timestamps
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)
    started_at = models.DateTimeField(null=True, blank=True)
    finished_at = models.DateTimeField(null=True, blank=True)
    last_heartbeat_at = models.DateTimeField(null=True, blank=True)
    
    # Metadata for debugging and observability
    metadata = models.JSONField(default=dict, blank=True)
    
    class Meta:
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["state", "last_heartbeat_at"]),
            models.Index(fields=["agent", "state"]),
        ]

    def __str__(self):
        return f"AgentRun {self.id} ({self.state})"


class ToolExecution(models.Model):
    """
    Represents a single tool execution within an agent run.
    State transitions: submitted -> running -> completed/failed/cancelled
    All tool executions are asynchronous at the orchestration layer.
    """
    STATE_SUBMITTED = "submitted"
    STATE_RUNNING = "running"
    STATE_COMPLETED = "completed"
    STATE_FAILED = "failed"
    STATE_CANCELLED = "cancelled"

    STATE_CHOICES = [
        (STATE_SUBMITTED, "Submitted"),
        (STATE_RUNNING, "Running"),
        (STATE_COMPLETED, "Completed"),
        (STATE_FAILED, "Failed"),
        (STATE_CANCELLED, "Cancelled"),
    ]

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    
    # Linkage
    agent_run = models.ForeignKey(
        AgentRun, 
        on_delete=models.CASCADE, 
        related_name="tool_executions"
    )
    tool = models.ForeignKey(Tool, on_delete=models.CASCADE)
    
    # Execution order within the run
    step_number = models.IntegerField()
    
    # Input and output
    input_args = models.JSONField()
    output_result = models.JSONField(null=True, blank=True)
    
    # State
    state = models.CharField(
        max_length=20,
        choices=STATE_CHOICES,
        default=STATE_SUBMITTED,
        db_index=True
    )
    
    # Error tracking
    error_message = models.TextField(blank=True)
    error_details = models.JSONField(null=True, blank=True)
    
    # Timestamps
    created_at = models.DateTimeField(auto_now_add=True)
    started_at = models.DateTimeField(null=True, blank=True)
    finished_at = models.DateTimeField(null=True, blank=True)
    last_heartbeat_at = models.DateTimeField(null=True, blank=True)
    
    # Executor-specific data (e.g., Kubernetes job ID, container ID, etc.)
    executor_metadata = models.JSONField(default=dict, blank=True)
    
    class Meta:
        ordering = ["agent_run", "step_number"]
        indexes = [
            models.Index(fields=["state", "last_heartbeat_at"]),
            models.Index(fields=["agent_run", "step_number"]),
        ]

    def __str__(self):
        return f"ToolExecution {self.id} ({self.tool.name}, step {self.step_number})"


class StateTransition(models.Model):
    """
    Audit log of all state transitions for observability and debugging.
    This enables answering questions like:
    - When did this execution get stuck?
    - How long was it in the running state?
    - What caused the transition to failed?
    """
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    
    # Polymorphic reference - either agent_run or tool_execution
    agent_run = models.ForeignKey(
        AgentRun, 
        null=True, 
        blank=True,
        on_delete=models.CASCADE,
        related_name="state_transitions"
    )
    tool_execution = models.ForeignKey(
        ToolExecution,
        null=True,
        blank=True, 
        on_delete=models.CASCADE,
        related_name="state_transitions"
    )
    
    from_state = models.CharField(max_length=20)
    to_state = models.CharField(max_length=20)
    
    # Why did this transition happen?
    reason = models.TextField(blank=True)
    metadata = models.JSONField(default=dict, blank=True)
    
    transitioned_at = models.DateTimeField(auto_now_add=True, db_index=True)
    
    class Meta:
        ordering = ["-transitioned_at"]
        indexes = [
            models.Index(fields=["agent_run", "transitioned_at"]),
            models.Index(fields=["tool_execution", "transitioned_at"]),
        ]

    def __str__(self):
        entity = self.agent_run_id or self.tool_execution_id
        return f"{entity}: {self.from_state} -> {self.to_state}"
