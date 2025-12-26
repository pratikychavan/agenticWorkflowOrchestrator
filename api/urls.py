"""
API URL Configuration

Maps REST endpoints to views.

Endpoint structure:
- /api/organizations/             - Organization CRUD
- /api/organizations/{id}/projects/ - List projects in org
- /api/projects/                  - Project CRUD
- /api/projects/{id}/agents/      - List agents in project
- /api/tools/                     - Tool CRUD
- /api/tools/{id}/                - Tool details
- /api/agents/                    - Agent CRUD
- /api/agents/{id}/tools/         - List agent tools
- /api/agents/{id}/tools/link/    - Link tool to agent
- /api/agents/{id}/tools/unlink/  - Unlink tool from agent
- /api/agents/{id}/validate/      - Validate agent
- /api/agents/{id}/activate/      - Activate agent
- /api/agents/{id}/deactivate/    - Deactivate agent
- /api/agents/{id}/runs/          - Trigger/list runs
- /api/agents/{id}/runtime-spec   - Get runtime spec (for runners)
- /api/agent-runs/                - Query runs
- /api/agent-runs/{id}/           - Get run details
- /api/agent-runs/{id}/cancel/    - Cancel run
- /api/tool-executions/           - Query tool executions
- /api/tool-executions/{id}/      - Get execution details
- /api/health                     - Health check
"""

from django.urls import path, include
from rest_framework.routers import DefaultRouter
from .views import (
    OrganizationViewSet,
    ProjectViewSet,
    ToolViewSet,
    AgentViewSet,
    AgentRunViewSet,
    ToolExecutionViewSet,
    AgentRuntimeSpecView,
    HealthCheckView
)

# DRF router for viewsets
router = DefaultRouter()
router.register(r'organizations', OrganizationViewSet, basename='organization')
router.register(r'projects', ProjectViewSet, basename='project')
router.register(r'tools', ToolViewSet, basename='tool')
router.register(r'agents', AgentViewSet, basename='agent')
router.register(r'agent-runs', AgentRunViewSet, basename='agent-run')
router.register(r'tool-executions', ToolExecutionViewSet, basename='tool-execution')

urlpatterns = [
    # Router URLs (agents, agent-runs, tool-executions)
    path('', include(router.urls)),
    
    # Custom endpoints
    path('agents/<uuid:agent_id>/runtime-spec', AgentRuntimeSpecView.as_view(), name='agent-runtime-spec'),
    path('health', HealthCheckView.as_view(), name='health'),
]
