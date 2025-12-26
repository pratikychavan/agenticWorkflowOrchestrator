import uuid
from django.db import models
from projects.models import Project


class Agent(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    project = models.ForeignKey(
        Project, on_delete=models.CASCADE, related_name="agents"
    )

    name = models.TextField()
    description = models.TextField(blank=True)
    planner_model = models.TextField()
    max_steps = models.IntegerField(default=1)
    
    # Activation state - agents must be explicitly activated
    is_active = models.BooleanField(default=False, db_index=True)
    
    # Materialized runtime spec (immutable once active)
    # This is the JSON that gets loaded by the agent runtime
    materialized_spec = models.JSONField(null=True, blank=True)
    materialized_at = models.DateTimeField(null=True, blank=True)

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        unique_together = ("project", "name")
        indexes = [
            models.Index(fields=["project", "is_active"]),
        ]

    def __str__(self):
        return self.name

from tools.models import Tool


class AgentTool(models.Model):
    agent = models.ForeignKey(Agent, on_delete=models.CASCADE)
    tool = models.ForeignKey(Tool, on_delete=models.CASCADE)

    allowed = models.BooleanField(default=True)
    priority = models.IntegerField(default=0)
    max_calls = models.IntegerField(null=True, blank=True)

    class Meta:
        unique_together = ("agent", "tool")
