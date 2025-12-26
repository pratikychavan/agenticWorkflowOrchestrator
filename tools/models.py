import uuid
from django.db import models
from organizations.models import Organization
from projects.models import Project


class Tool(models.Model):
    SCOPE_CHOICES = [("org", "Organization"), ("project", "Project")]
    EXECUTOR_CHOICES = [
        ("python", "Python"),
        ("docker", "Docker"),
        ("remote", "Remote"),
    ]

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)

    organization = models.ForeignKey(
        Organization, on_delete=models.CASCADE, related_name="tools"
    )

    name = models.TextField()
    version = models.TextField()
    scope = models.CharField(max_length=10, choices=SCOPE_CHOICES)

    project = models.ForeignKey(
        Project, null=True, blank=True, on_delete=models.CASCADE
    )

    executor = models.CharField(max_length=10, choices=EXECUTOR_CHOICES)
    entrypoint = models.TextField()
    schema = models.JSONField()

    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        unique_together = ("organization", "name", "version")

    def clean(self):
        if self.scope == "org" and self.project_id is not None:
            raise ValueError("Org-scoped tools cannot have project_id")
        if self.scope == "project" and self.project_id is None:
            raise ValueError("Project-scoped tools must have project_id")

    def __str__(self):
        return f"{self.name}:{self.version}"


class ProjectTool(models.Model):
    project = models.ForeignKey(Project, on_delete=models.CASCADE)
    tool = models.ForeignKey(Tool, on_delete=models.CASCADE)
    exposed = models.BooleanField(default=True)

    class Meta:
        unique_together = ("project", "tool")
