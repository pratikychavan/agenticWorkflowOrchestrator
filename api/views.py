"""
Control Plane API Views

These views implement the REST API for managing agents and querying execution state.

CRITICAL DESIGN PRINCIPLES:
1. APIs only mutate control-plane state (Agent, AgentRun records)
2. APIs do NOT execute tools or call LLMs directly
3. Execution happens asynchronously via agent runners
4. State queries read from database (single source of truth)
5. All business logic delegated to service layer

WHY THIS BOUNDARY EXISTS:
- Keeps execution deterministic and observable
- Prevents API coupling to execution logic
- Enables horizontal scaling of runners
- Maintains clear separation of concerns
"""

import os
import sys
import subprocess
from rest_framework import viewsets, status
from rest_framework.decorators import action
from rest_framework.response import Response
from rest_framework.views import APIView
from django.shortcuts import get_object_or_404
from django.db import transaction
from django.conf import settings

from agents.models import Agent, AgentTool
from executions.models import AgentRun, ToolExecution
from organizations.models import Organization
from projects.models import Project
from tools.models import Tool
from agents.services import (
    AgentValidationService,
    AgentActivationService,
    AgentSpecService
)
from executions.services import AgentRunService
from .serializers import (
    AgentSerializer,
    AgentCreateSerializer,
    AgentRunSerializer,
    AgentRunCreateSerializer,
    ToolExecutionSerializer,
    AgentRuntimeSpecSerializer,
    OrganizationSerializer,
    ProjectSerializer,
    ToolSerializer,
    ToolCreateSerializer,
    AgentToolLinkSerializer
)


# ========================================
# Organization & Project ViewSets
# ========================================

class OrganizationViewSet(viewsets.ModelViewSet):
    """
    CRUD APIs for organizations.
    
    Endpoints:
    - GET    /api/organizations/         - List organizations
    - POST   /api/organizations/         - Create organization
    - GET    /api/organizations/{id}/    - Get organization details
    - PUT    /api/organizations/{id}/    - Update organization
    - DELETE /api/organizations/{id}/    - Delete organization
    """
    queryset = Organization.objects.all()
    serializer_class = OrganizationSerializer
    
    @action(detail=True, methods=['get'])
    def projects(self, request, pk=None):
        """
        List all projects in this organization.
        
        GET /api/organizations/{id}/projects/
        """
        organization = self.get_object()
        projects = organization.projects.all()
        serializer = ProjectSerializer(projects, many=True)
        return Response(serializer.data)


class ProjectViewSet(viewsets.ModelViewSet):
    """
    CRUD APIs for projects.
    
    Endpoints:
    - GET    /api/projects/         - List projects
    - POST   /api/projects/         - Create project
    - GET    /api/projects/{id}/    - Get project details
    - PUT    /api/projects/{id}/    - Update project
    - DELETE /api/projects/{id}/    - Delete project
    """
    queryset = Project.objects.all()
    serializer_class = ProjectSerializer
    
    def get_queryset(self):
        """
        Filter by organization_id if provided.
        """
        queryset = super().get_queryset()
        org_id = self.request.query_params.get('organization_id')
        if org_id:
            queryset = queryset.filter(organization_id=org_id)
        return queryset
    
    @action(detail=True, methods=['get'])
    def agents(self, request, pk=None):
        """
        List all agents in this project.
        
        GET /api/projects/{id}/agents/
        """
        project = self.get_object()
        agents = project.agents.all()
        serializer = AgentSerializer(agents, many=True)
        return Response(serializer.data)


# ========================================
# Tool ViewSet
# ========================================

class ToolViewSet(viewsets.ModelViewSet):
    """
    CRUD APIs for tools.
    
    Endpoints:
    - GET    /api/tools/         - List tools
    - POST   /api/tools/         - Create tool
    - GET    /api/tools/{id}/    - Get tool details
    - PUT    /api/tools/{id}/    - Update tool
    - DELETE /api/tools/{id}/    - Delete tool
    """
    queryset = Tool.objects.all()
    
    def get_serializer_class(self):
        if self.action in ['create', 'update', 'partial_update']:
            return ToolCreateSerializer
        return ToolSerializer
    
    def get_queryset(self):
        """
        Filter by scope if provided.
        """
        queryset = super().get_queryset()
        scope = self.request.query_params.get('scope')
        if scope:
            queryset = queryset.filter(scope=scope)
        return queryset
    
    def create(self, request, *args, **kwargs):
        """
        Create tool and return full tool data.
        """
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        tool = serializer.save()
        
        # Return full tool data using read serializer
        return Response(
            ToolSerializer(tool).data,
            status=status.HTTP_201_CREATED
        )


# ========================================
# Agent ViewSet
# ========================================

class AgentViewSet(viewsets.ModelViewSet):
    """
    Control plane APIs for agent management.
    
    Endpoints:
    - GET    /api/agents/          - List agents
    - POST   /api/agents/          - Create agent
    - GET    /api/agents/{id}/     - Get agent details
    - PUT    /api/agents/{id}/     - Update agent (only if inactive)
    - DELETE /api/agents/{id}/     - Delete agent
    - POST   /api/agents/{id}/validate/   - Validate agent config
    - POST   /api/agents/{id}/activate/   - Activate agent
    - POST   /api/agents/{id}/deactivate/ - Deactivate agent
    - POST   /api/agents/{id}/runs/       - Trigger agent run
    - GET    /api/agents/{id}/runs/       - List agent runs
    """
    queryset = Agent.objects.all()
    
    def get_serializer_class(self):
        if self.action == 'create':
            return AgentCreateSerializer
        return AgentSerializer
    
    def create(self, request, *args, **kwargs):
        """
        Create agent and return full agent data.
        """
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        agent = serializer.save()
        
        # Return full agent data
        output_serializer = AgentSerializer(agent)
        return Response(output_serializer.data, status=status.HTTP_201_CREATED)
    
    def get_queryset(self):
        """
        Filter agents by project/organization if provided.
        
        TODO: Add authentication and enforce user permissions
        """
        queryset = Agent.objects.select_related('project').prefetch_related('agenttool_set__tool')
        
        # Optional filtering
        project_id = self.request.query_params.get('project_id')
        if project_id:
            queryset = queryset.filter(project_id=project_id)
        
        return queryset
    
    def update(self, request, *args, **kwargs):
        """
        Update agent configuration.
        
        CONSTRAINT: Only inactive agents can be updated.
        Active agents have immutable materialized specs.
        """
        agent = self.get_object()
        
        if agent.is_active:
            return Response(
                {"error": "Cannot update active agent. Deactivate first."},
                status=status.HTTP_400_BAD_REQUEST
            )
        
        return super().update(request, *args, **kwargs)
    
    @action(detail=True, methods=['post'])
    def validate(self, request, pk=None):
        """
        Validate agent configuration.
        
        This is a control-plane operation that checks:
        - Agent has required fields
        - Agent has at least one tool
        - All tools are accessible
        
        Returns validation errors or success.
        """
        agent = self.get_object()
        
        try:
            AgentValidationService.validate_agent(agent)
            return Response({
                "valid": True,
                "message": "Agent configuration is valid"
            })
        except Exception as e:
            return Response({
                "valid": False,
                "errors": [str(e)]
            }, status=status.HTTP_400_BAD_REQUEST)
    
    @action(detail=True, methods=['post'])
    @transaction.atomic
    def activate(self, request, pk=None):
        """
        Activate agent for execution.
        
        This:
        1. Validates agent configuration
        2. Materializes immutable runtime spec
        3. Marks agent as active
        
        Once active, the agent cannot be modified (ensures determinism).
        """
        agent = self.get_object()
        
        try:
            AgentActivationService.activate_agent(agent)
            
            # Reload to get updated state
            agent.refresh_from_db()
            
            return Response({
                "status": "activated",
                "agent": AgentSerializer(agent).data
            })
        except Exception as e:
            return Response({
                "error": str(e)
            }, status=status.HTTP_400_BAD_REQUEST)
    
    @action(detail=True, methods=['post'])
    @transaction.atomic
    def deactivate(self, request, pk=None):
        """
        Deactivate agent.
        
        This allows the agent configuration to be modified again.
        Running agent runs are NOT affected (they use the materialized spec).
        """
        agent = self.get_object()
        
        try:
            AgentActivationService.deactivate_agent(agent)
            
            # Reload to get updated state
            agent.refresh_from_db()
            
            return Response({
                "status": "deactivated",
                "agent": AgentSerializer(agent).data
            })
        except Exception as e:
            return Response({
                "error": str(e)
            }, status=status.HTTP_400_BAD_REQUEST)
    
    @action(detail=True, methods=['get'])
    def tools(self, request, pk=None):
        """
        List all tools linked to this agent.
        
        GET /api/agents/{id}/tools/
        """
        agent = self.get_object()
        tools = Tool.objects.filter(agenttool__agent=agent)
        serializer = ToolSerializer(tools, many=True)
        return Response(serializer.data)
    
    @action(detail=True, methods=['post'], url_path='tools/link')
    @transaction.atomic
    def link_tool(self, request, pk=None):
        """
        Link a tool to this agent.
        
        POST /api/agents/{id}/tools/link/
        Body: {"tool_id": "<uuid>"}
        
        Only works if agent is inactive.
        """
        agent = self.get_object()
        
        if agent.is_active:
            return Response({
                "error": "Cannot modify tools for an active agent. Deactivate first."
            }, status=status.HTTP_400_BAD_REQUEST)
        
        serializer = AgentToolLinkSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        
        tool_id = serializer.validated_data['tool_id']
        tool = Tool.objects.get(id=tool_id)
        
        # Check if already linked
        if AgentTool.objects.filter(agent=agent, tool=tool).exists():
            return Response({
                "error": f"Tool '{tool.name}' is already linked to this agent"
            }, status=status.HTTP_400_BAD_REQUEST)
        
        # Create link
        AgentTool.objects.create(agent=agent, tool=tool)
        
        return Response({
            "status": "linked",
            "tool": ToolSerializer(tool).data
        })
    
    @action(detail=True, methods=['post'], url_path='tools/unlink')
    @transaction.atomic
    def unlink_tool(self, request, pk=None):
        """
        Unlink a tool from this agent.
        
        POST /api/agents/{id}/tools/unlink/
        Body: {"tool_id": "<uuid>"}
        
        Only works if agent is inactive.
        """
        agent = self.get_object()
        
        if agent.is_active:
            return Response({
                "error": "Cannot modify tools for an active agent. Deactivate first."
            }, status=status.HTTP_400_BAD_REQUEST)
        
        serializer = AgentToolLinkSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        
        tool_id = serializer.validated_data['tool_id']
        
        # Check if linked
        agent_tool = AgentTool.objects.filter(agent=agent, tool_id=tool_id).first()
        if not agent_tool:
            return Response({
                "error": "Tool is not linked to this agent"
            }, status=status.HTTP_400_BAD_REQUEST)
        
        # Delete link
        tool_name = agent_tool.tool.name
        agent_tool.delete()
        
        return Response({
            "status": "unlinked",
            "tool_name": tool_name
        })
    
    @action(detail=True, methods=['post'])
    @transaction.atomic
    def runs(self, request, pk=None):
        """
        Trigger a new agent run.
        
        This creates the run in 'submitted' state and automatically starts
        execution in the background via subprocess.
        
        The API returns immediately with the run ID.
        Clients should poll GET /api/agent-runs/{id}/ for status.
        
        Query params:
        - auto_execute=false : Disable automatic execution (default: true)
        """
        agent = self.get_object()
        
        serializer = AgentRunCreateSerializer(data={
            **request.data,
            'agent_id': str(agent.id)
        })
        
        if serializer.is_valid():
            agent_run = serializer.save()
            
            # Auto-execute unless explicitly disabled
            auto_execute = request.query_params.get('auto_execute', 'true').lower() != 'false'
            
            if auto_execute:
                # Launch agent runner in background subprocess
                python_executable = sys.executable
                manage_py = os.path.join(settings.BASE_DIR, 'manage.py')
                
                # Start the runner as a detached background process
                subprocess.Popen(
                    [python_executable, '-m', 'runtime.agent_runner', str(agent_run.id)],
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    start_new_session=True,  # Detach from parent process
                    cwd=settings.BASE_DIR
                )
            
            response_data = AgentRunSerializer(agent_run).data
            response_data['auto_execute'] = auto_execute
            
            return Response(
                response_data,
                status=status.HTTP_201_CREATED
            )
        
        return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)
    
    @runs.mapping.get
    def list_runs(self, request, pk=None):
        """
        List all runs for this agent.
        """
        agent = self.get_object()
        runs = AgentRun.objects.filter(agent=agent).order_by('-created_at')
        
        serializer = AgentRunSerializer(runs, many=True)
        return Response(serializer.data)


class AgentRunViewSet(viewsets.ReadOnlyModelViewSet):
    """
    APIs for querying agent run state.
    
    Endpoints:
    - GET  /api/agent-runs/           - List runs
    - GET  /api/agent-runs/{id}/      - Get run details
    - POST /api/agent-runs/{id}/cancel/ - Cancel run
    
    NOTE: These are read-only except for cancellation.
    Execution state is updated by agent runners, not via API.
    """
    queryset = AgentRun.objects.all()
    serializer_class = AgentRunSerializer
    
    def get_queryset(self):
        """
        Filter runs by agent, state, etc.
        
        TODO: Add authentication and enforce permissions
        """
        queryset = AgentRun.objects.select_related('agent').prefetch_related(
            'state_transitions',
            'tool_executions__tool'
        )
        
        # Optional filtering
        agent_id = self.request.query_params.get('agent_id')
        if agent_id:
            queryset = queryset.filter(agent_id=agent_id)
        
        state = self.request.query_params.get('state')
        if state:
            queryset = queryset.filter(state=state)
        
        return queryset.order_by('-created_at')
    
    @action(detail=True, methods=['get'], url_path='execution-flow')
    def execution_flow(self, request, pk=None):
        """
        Get detailed execution flow of an agent run.
        
        GET /api/agent-runs/{id}/execution-flow/
        
        Returns a comprehensive view of:
        - State transitions timeline
        - Tool executions with inputs/outputs
        - Duration at each stage
        - Error details if any
        - Step-by-step execution narrative
        """
        agent_run = self.get_object()
        
        from executions.models import StateTransition
        from django.db.models import Q
        
        # Get state transitions
        transitions = StateTransition.objects.filter(
            agent_run=agent_run
        ).order_by('transitioned_at')
        
        # Get tool executions
        tool_executions = agent_run.tool_executions.select_related('tool').order_by('step_number')
        
        # Build execution flow
        flow = {
            "run_id": str(agent_run.id),
            "agent_name": agent_run.agent.name,
            "state": agent_run.state,
            "input": agent_run.input_data,
            "output": agent_run.final_result,
            "error": agent_run.error_message if agent_run.error_message else None,
            
            "timeline": {
                "created_at": agent_run.created_at.isoformat(),
                "started_at": agent_run.started_at.isoformat() if agent_run.started_at else None,
                "finished_at": agent_run.finished_at.isoformat() if agent_run.finished_at else None,
                "total_duration_seconds": (
                    (agent_run.finished_at - agent_run.created_at).total_seconds()
                    if agent_run.finished_at else None
                ),
                "execution_duration_seconds": (
                    (agent_run.finished_at - agent_run.started_at).total_seconds()
                    if agent_run.started_at and agent_run.finished_at else None
                )
            },
            
            "state_transitions": [
                {
                    "from_state": t.from_state,
                    "to_state": t.to_state,
                    "timestamp": t.transitioned_at.isoformat(),
                    "reason": t.reason,
                    "metadata": t.metadata
                }
                for t in transitions
            ],
            
            "tool_executions": [
                {
                    "step": te.step_number,
                    "tool_name": f"{te.tool.name}:{te.tool.version}",
                    "state": te.state,
                    "input": te.input_args,
                    "output": te.output_result,
                    "error": te.error_message if te.error_message else None,
                    "timeline": {
                        "created_at": te.created_at.isoformat(),
                        "started_at": te.started_at.isoformat() if te.started_at else None,
                        "finished_at": te.finished_at.isoformat() if te.finished_at else None,
                        "duration_seconds": (
                            (te.finished_at - te.started_at).total_seconds()
                            if te.started_at and te.finished_at else None
                        )
                    }
                }
                for te in tool_executions
            ],
            
            "execution_narrative": self._build_execution_narrative(agent_run, transitions, tool_executions),
            
            "metrics": {
                "total_steps": agent_run.current_step,
                "max_steps": agent_run.max_steps,
                "tool_executions_count": tool_executions.count(),
                "state_transitions_count": transitions.count()
            }
        }
        
        return Response(flow)
    
    def _build_execution_narrative(self, agent_run, transitions, tool_executions):
        """Build a human-readable execution narrative."""
        narrative = []
        
        narrative.append(f"Run created at {agent_run.created_at.strftime('%H:%M:%S')}")
        
        for t in transitions:
            narrative.append(
                f"[{t.transitioned_at.strftime('%H:%M:%S')}] "
                f"State: {t.from_state} → {t.to_state}"
                + (f" ({t.reason})" if t.reason else "")
            )
        
        for te in tool_executions:
            status_icon = "✓" if te.state == "completed" else "✗" if te.state == "failed" else "⋯"
            narrative.append(
                f"{status_icon} Step {te.step_number}: {te.tool.name} "
                f"({te.state})"
            )
            if te.error_message:
                narrative.append(f"  Error: {te.error_message}")
        
        if agent_run.final_result:
            narrative.append(f"✓ Final result: {agent_run.final_result.get('answer', 'N/A')}")
        
        if agent_run.error_message:
            narrative.append(f"✗ Run failed: {agent_run.error_message}")
        
        return narrative
    
    @action(detail=True, methods=['post'])
    @transaction.atomic
    def cancel(self, request, pk=None):
        """
        Cancel a running agent run.
        
        This sets the state to 'cancelled'.
        The agent runner will detect this and stop execution gracefully.
        """
        agent_run = self.get_object()
        
        if agent_run.state not in [AgentRun.STATE_SUBMITTED, AgentRun.STATE_RUNNING]:
            return Response({
                "error": f"Cannot cancel run in state '{agent_run.state}'"
            }, status=status.HTTP_400_BAD_REQUEST)
        
        try:
            AgentRunService.mark_cancelled(
                agent_run,
                reason="Cancelled via API"
            )
            
            agent_run.refresh_from_db()
            
            return Response({
                "status": "cancelled",
                "agent_run": AgentRunSerializer(agent_run).data
            })
        except Exception as e:
            return Response({
                "error": str(e)
            }, status=status.HTTP_400_BAD_REQUEST)


class ToolExecutionViewSet(viewsets.ReadOnlyModelViewSet):
    """
    APIs for querying tool execution state.
    
    Endpoints:
    - GET /api/tool-executions/     - List tool executions
    - GET /api/tool-executions/{id}/ - Get execution details
    
    NOTE: Read-only. Tool executions are managed by executors, not via API.
    """
    queryset = ToolExecution.objects.all()
    serializer_class = ToolExecutionSerializer
    
    def get_queryset(self):
        """
        Filter tool executions by agent run, state, etc.
        """
        queryset = ToolExecution.objects.select_related('agent_run', 'tool')
        
        # Optional filtering
        agent_run_id = self.request.query_params.get('agent_run_id')
        if agent_run_id:
            queryset = queryset.filter(agent_run_id=agent_run_id)
        
        state = self.request.query_params.get('state')
        if state:
            queryset = queryset.filter(state=state)
        
        return queryset.order_by('-created_at')


class AgentRuntimeSpecView(APIView):
    """
    Bootstrap API for agent runners.
    
    Endpoint:
    - GET /api/agents/{agent_id}/runtime-spec
    
    PURPOSE:
    This endpoint provides the immutable runtime spec that agent runners
    need to execute an agent. The runner fetches this ONCE at startup.
    
    IMMUTABILITY:
    The runtime spec is materialized when the agent is activated.
    It does not change even if the agent configuration is updated.
    This ensures deterministic execution.
    
    USAGE:
    1. Agent runner receives agent_run_id
    2. Runner fetches agent_id from AgentRun
    3. Runner calls GET /api/agents/{agent_id}/runtime-spec
    4. Runner uses spec to execute agent loop
    5. Runner never calls this API again during execution
    
    NOTE: In production, runners may cache specs to avoid repeated fetches.
    """
    
    def get(self, request, agent_id):
        """
        Get immutable runtime spec for an agent.
        
        Returns 404 if agent has no materialized spec (not activated).
        """
        try:
            spec = AgentSpecService.get_active_agent_spec(agent_id)
            
            if not spec:
                return Response({
                    "error": f"Agent {agent_id} has no active runtime spec. Activate the agent first."
                }, status=status.HTTP_404_NOT_FOUND)
            
            # Return the spec directly
            # It already contains everything the runner needs
            return Response(spec)
            
        except Agent.DoesNotExist:
            return Response({
                "error": f"Agent {agent_id} not found"
            }, status=status.HTTP_404_NOT_FOUND)
        except Exception as e:
            return Response({
                "error": str(e)
            }, status=status.HTTP_500_INTERNAL_SERVER_ERROR)


class HealthCheckView(APIView):
    """
    Health check endpoint for monitoring.
    
    Endpoint:
    - GET /api/health
    
    Returns system health status.
    """
    
    def get(self, request):
        """
        Check system health.
        
        TODO: Add more comprehensive health checks
        - Database connectivity
        - Stuck execution detection
        - Resource usage
        """
        from runtime.observability import HealthCheck
        
        health_status = HealthCheck.full_health_check()
        
        # Map status to HTTP codes
        if health_status['status'] == 'healthy':
            return Response(health_status)
        elif health_status['status'] == 'warning':
            return Response(health_status, status=status.HTTP_200_OK)  # Warning still returns 200
        else:
            return Response(
                health_status,
                status=status.HTTP_503_SERVICE_UNAVAILABLE
            )
