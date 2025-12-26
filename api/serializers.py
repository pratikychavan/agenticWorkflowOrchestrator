"""
API Serializers

These serializers control what data is exposed via REST APIs.

SECURITY NOTES:
- Do NOT expose tool entrypoints or executor internals
- Do NOT expose secrets or API keys
- Filter sensitive fields from responses
- Enforce read-only fields for immutable data
"""

from rest_framework import serializers
from agents.models import Agent, AgentTool
from executions.models import AgentRun, ToolExecution, StateTransition
from organizations.models import Organization
from projects.models import Project
from tools.models import Tool


# ========================================
# Organization & Project Serializers
# ========================================

class OrganizationSerializer(serializers.ModelSerializer):
    """
    Organization CRUD serializer.
    
    Lists related projects on read operations.
    """
    project_count = serializers.SerializerMethodField()
    
    class Meta:
        model = Organization
        fields = ['id', 'name', 'created_at', 'project_count']
        read_only_fields = ['id', 'created_at']
    
    def get_project_count(self, obj):
        return obj.projects.count()


class ProjectSerializer(serializers.ModelSerializer):
    """
    Project CRUD serializer.
    
    Enforces organization_id on create.
    """
    organization_name = serializers.CharField(source='organization.name', read_only=True)
    agent_count = serializers.SerializerMethodField()
    
    class Meta:
        model = Project
        fields = [
            'id',
            'organization',
            'organization_name',
            'name',
            'created_at',
            'agent_count'
        ]
        read_only_fields = ['id', 'created_at']
    
    def get_agent_count(self, obj):
        return obj.agents.count()


# ========================================
# Tool Serializers
# ========================================

class ToolSerializer(serializers.ModelSerializer):
    """
    Tool representation for API responses.
    
    Excludes: entrypoint details (security), executor internals
    """
    class Meta:
        model = Tool
        fields = [
            'id',
            'name',
            'version',
            'scope',
            'schema',  # Safe to expose - used by agents
            'created_at'
        ]
        read_only_fields = fields


class ToolCreateSerializer(serializers.ModelSerializer):
    """
    Serializer for creating tools.
    """
    organization_id = serializers.UUIDField(write_only=True, required=False)
    project_id = serializers.UUIDField(write_only=True, required=False)
    
    class Meta:
        model = Tool
        fields = [
            'name',
            'version',
            'scope',
            'organization_id',
            'project_id',
            'executor',
            'entrypoint',
            'schema'
        ]
    
    def validate(self, data):
        scope = data.get('scope')
        
        # For project scope, require project_id
        if scope == 'project' and not data.get('project_id'):
            raise serializers.ValidationError({
                'project_id': 'Required for project-scoped tools'
            })
        
        # For org scope, require organization_id
        if scope == 'org' and not data.get('organization_id'):
            raise serializers.ValidationError({
                'organization_id': 'Required for organization-scoped tools'
            })
        
        return data
    
    def create(self, validated_data):
        organization_id = validated_data.pop('organization_id', None)
        project_id = validated_data.pop('project_id', None)
        
        if project_id:
            project = Project.objects.get(id=project_id)
            validated_data['project'] = project
            validated_data['organization'] = project.organization
        elif organization_id:
            validated_data['organization'] = Organization.objects.get(id=organization_id)
        
        return Tool.objects.create(**validated_data)


class AgentToolLinkSerializer(serializers.Serializer):
    """
    Serializer for linking/unlinking tools to agents.
    """
    tool_id = serializers.UUIDField(required=True)
    
    def validate_tool_id(self, value):
        if not Tool.objects.filter(id=value).exists():
            raise serializers.ValidationError(f"Tool with id {value} does not exist")
        return value


class AgentSerializer(serializers.ModelSerializer):
    """
    Agent representation for control plane APIs.
    
    Includes: configuration, activation state
    Excludes: materialized_spec (use dedicated endpoint)
    """
    project_id = serializers.UUIDField(source='project.id', read_only=True)
    project_name = serializers.CharField(source='project.name', read_only=True)
    tools = serializers.SerializerMethodField()
    
    class Meta:
        model = Agent
        fields = [
            'id',
            'project_id',
            'project_name',
            'name',
            'description',
            'planner_model',
            'max_steps',
            'is_active',
            'tools',
            'materialized_at',
            'created_at',
            'updated_at'
        ]
        read_only_fields = [
            'id',
            'is_active',
            'materialized_at',
            'created_at',
            'updated_at',
            'tools'
        ]
    
    def get_tools(self, obj):
        """Get tools linked via AgentTool"""
        from tools.models import Tool
        tools = Tool.objects.filter(agenttool__agent=obj)
        return ToolSerializer(tools, many=True).data


class AgentCreateSerializer(serializers.ModelSerializer):
    """
    Serializer for creating agents.
    
    Requires: project_id, name, planner_model
    """
    project_id = serializers.UUIDField(write_only=True)
    
    class Meta:
        model = Agent
        fields = [
            'project_id',
            'name',
            'description',
            'planner_model',
            'max_steps'
        ]
    
    def create(self, validated_data):
        from projects.models import Project
        
        project_id = validated_data.pop('project_id')
        project = Project.objects.get(id=project_id)
        
        return Agent.objects.create(
            project=project,
            **validated_data
        )


class StateTransitionSerializer(serializers.ModelSerializer):
    """
    State transition for observability.
    """
    class Meta:
        model = StateTransition
        fields = [
            'id',
            'from_state',
            'to_state',
            'transitioned_at',
            'metadata'
        ]
        read_only_fields = fields


class ToolExecutionSerializer(serializers.ModelSerializer):
    """
    Tool execution state for observability.
    
    Excludes: executor_metadata (internal implementation details)
    """
    tool_name = serializers.CharField(source='tool.name', read_only=True)
    tool_version = serializers.CharField(source='tool.version', read_only=True)
    
    class Meta:
        model = ToolExecution
        fields = [
            'id',
            'tool_name',
            'tool_version',
            'step_number',
            'state',
            'input_args',
            'output_result',
            'error_message',
            'created_at',
            'started_at',
            'finished_at'
        ]
        read_only_fields = fields


class AgentRunSerializer(serializers.ModelSerializer):
    """
    Agent run representation for APIs.
    
    Includes: input, state, final result, error details
    Excludes: internal metadata
    """
    agent_id = serializers.UUIDField(source='agent.id', read_only=True)
    agent_name = serializers.CharField(source='agent.name', read_only=True)
    state_transitions = StateTransitionSerializer(many=True, read_only=True)
    tool_executions = ToolExecutionSerializer(many=True, read_only=True)
    
    class Meta:
        model = AgentRun
        fields = [
            'id',
            'agent_id',
            'agent_name',
            'input_data',
            'final_result',
            'state',
            'error_message',
            'error_details',
            'current_step',
            'max_steps',
            'created_at',
            'started_at',
            'finished_at',
            'last_heartbeat_at',
            'state_transitions',
            'tool_executions'
        ]
        read_only_fields = fields


class AgentRunCreateSerializer(serializers.Serializer):
    """
    Serializer for triggering agent runs.
    
    This is the control plane API - it only creates the run.
    Execution happens asynchronously via agent runner.
    """
    agent_id = serializers.UUIDField()
    input_data = serializers.JSONField()
    metadata = serializers.JSONField(required=False, default=dict)
    
    def validate_agent_id(self, value):
        """Ensure agent exists and is active."""
        try:
            agent = Agent.objects.get(id=value)
            if not agent.is_active:
                raise serializers.ValidationError(
                    f"Agent {agent.name} is not active. Activate it first."
                )
            return value
        except Agent.DoesNotExist:
            raise serializers.ValidationError(f"Agent {value} not found")
    
    def create(self, validated_data):
        """
        Create agent run using service layer.
        
        NOTE: This only creates the run in 'submitted' state.
        The agent runner must poll for submitted runs and execute them.
        """
        from executions.services import AgentRunService
        
        agent_id = validated_data['agent_id']
        agent = Agent.objects.get(id=agent_id)
        
        return AgentRunService.create_agent_run(
            agent=agent,
            input_data=validated_data['input_data'],
            metadata=validated_data.get('metadata')
        )


class AgentRuntimeSpecSerializer(serializers.Serializer):
    """
    Immutable runtime spec for agent runner bootstrap.
    
    This is fetched ONCE by the agent runner at startup.
    It contains everything the runner needs to execute the agent.
    
    IMMUTABILITY: Once materialized, this spec does not change
    even if the agent configuration is updated. This ensures
    deterministic execution.
    """
    agent_id = serializers.UUIDField()
    agent_name = serializers.CharField()
    planner = serializers.JSONField()
    tools = serializers.JSONField()
    materialized_at = serializers.DateTimeField()
    
    # NOTE: We do NOT include tool entrypoints or executor details.
    # The runner will look those up separately from the tool specs.
