#!/usr/bin/env python
"""
Quick start script to create sample data for testing the platform.

Run this after migrations:
    python manage.py migrate
    python scripts/create_sample_data.py
"""

import os
import sys
import django

# Setup Django
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'agenticworkflows.settings')
django.setup()

from organizations.models import Organization
from projects.models import Project
from tools.models import Tool, ProjectTool
from agents.models import Agent, AgentTool
from agents.services import AgentActivationService


def create_sample_data():
    """Create sample organization, project, tools, and agent."""
    
    print("Creating sample data...")
    
    # Create organization
    org, created = Organization.objects.get_or_create(
        name="Sample Organization"
    )
    if created:
        print(f"✓ Created organization: {org.name}")
    else:
        print(f"  Organization already exists: {org.name}")
    
    # Create project
    project, created = Project.objects.get_or_create(
        organization=org,
        name="Sample Project"
    )
    if created:
        print(f"✓ Created project: {project.name}")
    else:
        print(f"  Project already exists: {project.name}")
    
    # Create calculator tool
    calculator, created = Tool.objects.get_or_create(
        organization=org,
        name="calculator",
        version="1.0",
        defaults={
            "scope": "org",
            "executor": "python",
            "entrypoint": "runtime.sample_tools:add",
            "schema": {
                "type": "object",
                "properties": {
                    "a": {
                        "type": "number",
                        "description": "First number"
                    },
                    "b": {
                        "type": "number",
                        "description": "Second number"
                    }
                },
                "required": ["a", "b"]
            }
        }
    )
    if created:
        print(f"✓ Created tool: {calculator.name}:{calculator.version}")
    else:
        print(f"  Tool already exists: {calculator.name}:{calculator.version}")
    
    # Create echo tool (simple tool for testing)
    echo, created = Tool.objects.get_or_create(
        organization=org,
        name="echo",
        version="1.0",
        defaults={
            "scope": "org",
            "executor": "python",
            "entrypoint": "runtime.sample_tools:echo",
            "schema": {
                "type": "object",
                "properties": {
                    "message": {
                        "type": "string",
                        "description": "Message to echo"
                    }
                },
                "required": ["message"]
            }
        }
    )
    if created:
        print(f"✓ Created tool: {echo.name}:{echo.version}")
    else:
        print(f"  Tool already exists: {echo.name}:{echo.version}")
    
    # Expose tools in project
    ProjectTool.objects.get_or_create(
        project=project,
        tool=calculator,
        defaults={"exposed": True}
    )
    ProjectTool.objects.get_or_create(
        project=project,
        tool=echo,
        defaults={"exposed": True}
    )
    
    # Create agent
    agent, created = Agent.objects.get_or_create(
        project=project,
        name="Sample Agent",
        defaults={
            "description": "A sample agent for testing",
            "planner_model": "gpt-4",
            "max_steps": 5
        }
    )
    if created:
        print(f"✓ Created agent: {agent.name}")
    else:
        print(f"  Agent already exists: {agent.name}")
    
    # Attach tools to agent
    AgentTool.objects.get_or_create(
        agent=agent,
        tool=calculator,
        defaults={
            "allowed": True,
            "max_calls": 10
        }
    )
    AgentTool.objects.get_or_create(
        agent=agent,
        tool=echo,
        defaults={
            "allowed": True,
            "max_calls": 5
        }
    )
    
    # Activate agent if not already active
    if not agent.is_active:
        print(f"\nActivating agent: {agent.name}")
        try:
            AgentActivationService.activate_agent(agent)
            print(f"✓ Agent activated successfully")
        except Exception as e:
            print(f"✗ Failed to activate agent: {e}")
    else:
        print(f"\n  Agent already active: {agent.name}")
    
    print("\n" + "="*60)
    print("Sample data created successfully!")
    print("="*60)
    print(f"\nOrganization ID: {org.id}")
    print(f"Project ID: {project.id}")
    print(f"Agent ID: {agent.id}")
    print(f"\nTo create an agent run:")
    print(f"  python scripts/create_agent_run.py {agent.id}")
    print(f"\nTo view agent status:")
    print(f"  python manage.py show_execution_status <agent_run_id>")


if __name__ == "__main__":
    create_sample_data()
