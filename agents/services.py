"""
Control Plane Services for Agent Management

These services define state and policy but do NOT execute work.
They operate on the database as the single source of truth.
"""

import json
from typing import Dict, Any, List, Optional
from django.db import transaction
from django.utils import timezone
from django.core.exceptions import ValidationError

from agents.models import Agent, AgentTool
from tools.models import Tool, ProjectTool


class AgentValidationError(Exception):
    """Raised when agent configuration is invalid"""
    pass


class AgentValidationService:
    """
    Validates agent configuration before materialization.
    
    Checks:
    - Agent has at least one allowed tool
    - All referenced tools are accessible in the project scope
    - Planner model is specified
    - max_steps is positive
    - No circular dependencies or invalid configurations
    """
    
    @staticmethod
    def validate_agent(agent: Agent) -> List[str]:
        """
        Validate agent configuration.
        
        Returns:
            List of validation errors (empty if valid)
        """
        errors = []
        
        # Basic field validation
        if not agent.planner_model:
            errors.append("Agent must have a planner_model specified")
            
        if agent.max_steps < 1:
            errors.append(f"max_steps must be positive, got {agent.max_steps}")
        
        # Tool validation
        agent_tools = AgentTool.objects.filter(agent=agent, allowed=True)
        
        if not agent_tools.exists():
            errors.append("Agent must have at least one allowed tool")
        
        # Verify all tools are accessible
        project = agent.project
        organization = project.organization
        
        for agent_tool in agent_tools:
            tool = agent_tool.tool
            
            # Check tool scope accessibility
            if tool.scope == "org":
                # Org-scoped tools must belong to the same org
                if tool.organization_id != organization.id:
                    errors.append(
                        f"Tool {tool.name}:{tool.version} belongs to a different organization"
                    )
            elif tool.scope == "project":
                # Project-scoped tools must be in the same project
                if tool.project_id != project.id:
                    errors.append(
                        f"Tool {tool.name}:{tool.version} belongs to a different project"
                    )
        
        return errors
    
    @staticmethod
    def validate_or_raise(agent: Agent) -> None:
        """
        Validate agent and raise AgentValidationError if invalid.
        """
        errors = AgentValidationService.validate_agent(agent)
        if errors:
            raise AgentValidationError(
                f"Agent validation failed:\n" + "\n".join(f"  - {e}" for e in errors)
            )


class AgentMaterializationService:
    """
    Materializes agent configuration into an immutable runtime spec.
    
    The materialized spec is a self-contained JSON document that includes:
    - Agent metadata
    - Planner configuration
    - Complete tool definitions (name, schema, executor)
    - Constraints (max_steps, max_calls per tool)
    
    This spec is what the agent runtime loads. It is immutable once created.
    """
    
    @staticmethod
    def materialize_agent(agent: Agent) -> Dict[str, Any]:
        """
        Create materialized runtime spec for an agent.
        
        This spec contains everything the agent runtime needs to execute,
        without requiring database access during execution.
        
        Returns:
            Immutable runtime spec as a dictionary
        """
        # First validate
        AgentValidationService.validate_or_raise(agent)
        
        # Fetch all allowed tools with their relationships
        agent_tools = AgentTool.objects.filter(
            agent=agent, 
            allowed=True
        ).select_related('tool').order_by('priority', 'tool__name')
        
        # Build tool specs
        tools_spec = []
        for agent_tool in agent_tools:
            tool = agent_tool.tool
            
            tool_spec = {
                "tool_id": str(tool.id),
                "name": tool.name,
                "version": tool.version,
                "schema": tool.schema,
                "executor": tool.executor,
                "entrypoint": tool.entrypoint,
                "max_calls": agent_tool.max_calls,
                "priority": agent_tool.priority,
            }
            tools_spec.append(tool_spec)
        
        # Build complete runtime spec
        runtime_spec = {
            "agent_id": str(agent.id),
            "agent_name": agent.name,
            "description": agent.description,
            "version": "1.0",  # Spec version for future compatibility
            
            "planner": {
                "model": agent.planner_model,
                "max_steps": agent.max_steps,
            },
            
            "tools": tools_spec,
            
            "materialized_at": timezone.now().isoformat(),
        }
        
        return runtime_spec
    
    @staticmethod
    @transaction.atomic
    def materialize_and_save(agent: Agent) -> Dict[str, Any]:
        """
        Materialize agent spec and save it to the database.
        
        Returns:
            The materialized spec
        """
        spec = AgentMaterializationService.materialize_agent(agent)
        
        agent.materialized_spec = spec
        agent.materialized_at = timezone.now()
        agent.save(update_fields=['materialized_spec', 'materialized_at'])
        
        return spec


class AgentActivationService:
    """
    Handles agent activation and deactivation.
    
    Activation workflow:
    1. Validate agent configuration
    2. Materialize runtime spec
    3. Set is_active=True
    
    Once active, the agent definition should not be modified.
    To update an active agent, it must first be deactivated.
    """
    
    @staticmethod
    @transaction.atomic
    def activate_agent(agent: Agent) -> None:
        """
        Activate an agent for execution.
        
        This validates, materializes, and marks the agent as active.
        Active agents are immutable.
        """
        if agent.is_active:
            raise AgentValidationError(f"Agent {agent.name} is already active")
        
        # Validate and materialize
        spec = AgentMaterializationService.materialize_and_save(agent)
        
        # Activate
        agent.is_active = True
        agent.save(update_fields=['is_active'])
    
    @staticmethod
    @transaction.atomic
    def deactivate_agent(agent: Agent) -> None:
        """
        Deactivate an agent.
        
        This allows the agent configuration to be modified.
        Running agent runs are not affected (they use the materialized spec).
        """
        if not agent.is_active:
            raise AgentValidationError(f"Agent {agent.name} is not active")
        
        agent.is_active = False
        agent.save(update_fields=['is_active'])
    
    @staticmethod
    @transaction.atomic
    def rematerialize_inactive_agent(agent: Agent) -> Dict[str, Any]:
        """
        Rematerialize an inactive agent's spec.
        
        This is useful for updating the spec after configuration changes,
        without activating the agent.
        """
        if agent.is_active:
            raise AgentValidationError(
                f"Cannot rematerialize active agent {agent.name}. "
                "Deactivate it first."
            )
        
        return AgentMaterializationService.materialize_and_save(agent)


class AgentSpecService:
    """
    Read-only service for retrieving agent specifications.
    
    Used by the agent runtime to load immutable specs.
    """
    
    @staticmethod
    def get_agent_spec(agent_id: str) -> Optional[Dict[str, Any]]:
        """
        Retrieve the materialized spec for an agent.
        
        Returns:
            Materialized spec or None if agent not found/not materialized
        """
        try:
            agent = Agent.objects.get(id=agent_id)
            return agent.materialized_spec
        except Agent.DoesNotExist:
            return None
    
    @staticmethod
    def get_active_agent_spec(agent_id: str) -> Optional[Dict[str, Any]]:
        """
        Retrieve spec only if agent is active.
        
        Returns:
            Materialized spec or None if agent not active/not found
        """
        try:
            agent = Agent.objects.get(id=agent_id, is_active=True)
            return agent.materialized_spec
        except Agent.DoesNotExist:
            return None
