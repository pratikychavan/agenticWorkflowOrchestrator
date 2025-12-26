#!/usr/bin/env python
"""
Script to create an agent run for testing.

Usage:
    python scripts/create_agent_run.py <agent_id> [input_json]

Example:
    python scripts/create_agent_run.py abc-123 '{"question": "What is 2+2?"}'
"""

import os
import sys
import json
import django

# Setup Django
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'agenticworkflows.settings')
django.setup()

from agents.models import Agent
from executions.services import AgentRunService


def create_agent_run(agent_id: str, input_data: dict):
    """Create an agent run."""
    
    try:
        agent = Agent.objects.get(id=agent_id)
    except Agent.DoesNotExist:
        print(f"Error: Agent {agent_id} does not exist")
        sys.exit(1)
    
    if not agent.is_active:
        print(f"Error: Agent {agent.name} is not active")
        print(f"Activate it with: python manage.py activate_agent {agent_id}")
        sys.exit(1)
    
    print(f"Creating agent run for: {agent.name}")
    print(f"Input data: {json.dumps(input_data, indent=2)}")
    
    try:
        agent_run = AgentRunService.create_agent_run(
            agent=agent,
            input_data=input_data,
            metadata={"created_via": "script"}
        )
        
        print(f"\n✓ Agent run created successfully!")
        print(f"Agent Run ID: {agent_run.id}")
        print(f"State: {agent_run.state}")
        print(f"\nTo run the agent (requires OpenAI API key):")
        print(f"  export OPENAI_API_KEY='your-key'")
        print(f"  python -m runtime.agent_runner {agent_run.id}")
        print(f"\nTo check status:")
        print(f"  python manage.py show_execution_status {agent_run.id}")
        
    except Exception as e:
        print(f"Error creating agent run: {e}")
        sys.exit(1)


if __name__ == "__main__":
    if len(sys.argv) < 2:
        print("Usage: python scripts/create_agent_run.py <agent_id> [input_json]")
        print("\nExample:")
        print('  python scripts/create_agent_run.py abc-123 \'{"question": "What is 2+2?"}\'')
        sys.exit(1)
    
    agent_id = sys.argv[1]
    
    # Parse input data
    if len(sys.argv) >= 3:
        try:
            input_data = json.loads(sys.argv[2])
        except json.JSONDecodeError:
            print(f"Error: Invalid JSON: {sys.argv[2]}")
            sys.exit(1)
    else:
        # Default input
        input_data = {
            "question": "What is 2 + 2?"
        }
    
    create_agent_run(agent_id, input_data)
