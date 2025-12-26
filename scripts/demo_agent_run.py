#!/usr/bin/env python
"""
Demo script showing end-to-end agent execution.

This demonstrates the prototype integration:
1. Create organization, project, and tools
2. Create an agent with calculator tools
3. Activate the agent
4. Create an agent run with user input
5. Execute the agent runner
6. Show the observable results

Usage:
    # With OpenAI API:
    export OPENAI_API_KEY='your-key'
    python scripts/demo_agent_run.py
    
    # With mock LLM (for testing):
    python scripts/demo_agent_run.py --mock
"""

import os
import sys
import django
import argparse
from pathlib import Path

# Add project root to path
project_root = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(project_root))

# Setup Django
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'agenticworkflows.settings')
django.setup()

from organizations.models import Organization
from projects.models import Project
from tools.models import Tool, ProjectTool
from agents.models import Agent
from executions.models import AgentRun
from agents.services import AgentActivationService
from executions.services import AgentRunService
from runtime.agent_runner import AgentRunner
from runtime.planner import Planner, ChatLLMPlannerClient
from runtime.chat_llm import create_chat_llm


def setup_test_data():
    """Create organization, project, and tools."""
    print("\n=== Setting up test data ===")
    
    # Create organization
    org, created = Organization.objects.get_or_create(
        name="Demo Corp"
    )
    if created:
        print(f"✓ Created organization: {org.name}")
    else:
        print(f"✓ Using existing organization: {org.name}")
    
    # Create project
    project, created = Project.objects.get_or_create(
        organization=org,
        name="Calculator Agent"
    )
    if created:
        print(f"✓ Created project: {project.name}")
    else:
        print(f"✓ Using existing project: {project.name}")
    
    # Create multiply tool
    multiply_tool, created = Tool.objects.get_or_create(
        organization=org,
        name="multiply",
        version="1.0",
        defaults={
            "scope": "org",
            "executor": "python",
            "entrypoint": "runtime.sample_tools:multiply",
            "schema": {
                "type": "object",
                "properties": {
                    "a": {"type": "number", "description": "First number"},
                    "b": {"type": "number", "description": "Second number"}
                },
                "required": ["a", "b"]
            }
        }
    )
    if created:
        print(f"✓ Created tool: multiply@1.0")
    else:
        print(f"✓ Using existing tool: multiply@1.0")
    
    # Create add tool
    add_tool, created = Tool.objects.get_or_create(
        organization=org,
        name="add",
        version="1.0",
        defaults={
            "scope": "org",
            "executor": "python",
            "entrypoint": "runtime.sample_tools:add",
            "schema": {
                "type": "object",
                "properties": {
                    "a": {"type": "number", "description": "First number"},
                    "b": {"type": "number", "description": "Second number"}
                },
                "required": ["a", "b"]
            }
        }
    )
    if created:
        print(f"✓ Created tool: add@1.0")
    else:
        print(f"✓ Using existing tool: add@1.0")
    
    # Link tools to project
    ProjectTool.objects.get_or_create(
        project=project,
        tool=multiply_tool
    )
    ProjectTool.objects.get_or_create(
        project=project,
        tool=add_tool
    )
    print(f"✓ Linked tools to project")
    
    return org, project, [multiply_tool, add_tool]


def create_calculator_agent(project, tools):
    """Create a calculator agent."""
    print("\n=== Creating calculator agent ===")
    
    agent, created = Agent.objects.get_or_create(
        project=project,
        name="Calculator",
        defaults={
            "description": "An agent that can perform basic arithmetic operations",
            "planner_model": "gpt-4",
            "max_steps": 10
        }
    )
    
    if created:
        print(f"✓ Created agent: {agent.name}")
    else:
        print(f"✓ Using existing agent: {agent.name}")
    
    # Link tools to agent
    from agents.models import AgentTool
    for tool in tools:
        AgentTool.objects.get_or_create(
            agent=agent,
            tool=tool
        )
    print(f"✓ Linked {len(tools)} tools to agent")
    
    return agent


def activate_agent(agent):
    """Activate the agent."""
    print("\n=== Activating agent ===")
    
    if agent.is_active:
        print(f"✓ Agent already active")
        return True
    
    activation_service = AgentActivationService()
    try:
        activation_service.activate_agent(agent)
        print(f"✓ Agent activated successfully")
        return True
    except Exception as e:
        print(f"✗ Agent activation failed: {e}")
        return False


def create_and_submit_agent_run(agent, user_input):
    """Create and submit an agent run."""
    print("\n=== Creating agent run ===")
    
    run_service = AgentRunService()
    agent_run = run_service.create_agent_run(
        agent=agent,
        input_data={"user_input": user_input}
    )
    print(f"✓ Created agent run: {agent_run.id}")
    print(f"  Input: {user_input}")
    print(f"  State: {agent_run.state}")
    
    return agent_run


def execute_agent_run(agent_run_id, use_mock=False):
    """Execute the agent run."""
    print("\n=== Executing agent run ===")
    
    from executions.models import AgentRun
    from agents.services import AgentSpecService
    
    # Load agent run
    agent_run = AgentRun.objects.get(id=agent_run_id)
    agent_spec = AgentSpecService.get_active_agent_spec(str(agent_run.agent_id))
    
    if not agent_spec:
        print(f"✗ Agent has no active spec")
        return False
    
    model = agent_spec["planner"]["model"]
    
    # Create ChatLLM
    chat_llm = create_chat_llm(
        model=model,
        api_key=os.environ.get("OPENAI_API_KEY"),
        use_mock=use_mock
    )
    
    if use_mock:
        print(f"✓ Using MOCK LLM (no API calls)")
    else:
        print(f"✓ Using LLM: {model}")
    
    # Create planner
    planner_client = ChatLLMPlannerClient(chat_llm)
    planner = Planner(client=planner_client)
    
    # Create and run agent runner
    runner = AgentRunner(planner=planner)
    
    print(f"✓ Starting agent runner...")
    try:
        runner.run(str(agent_run_id))
        print(f"✓ Agent run completed")
        return True
    except Exception as e:
        print(f"✗ Agent run failed: {e}")
        import traceback
        traceback.print_exc()
        return False


def show_results(agent_run_id):
    """Show the observable results."""
    print("\n=== Results ===")
    
    from executions.models import AgentRun, ToolExecution, StateTransition
    
    # Load agent run
    agent_run = AgentRun.objects.get(id=agent_run_id)
    
    print(f"Agent Run ID: {agent_run.id}")
    print(f"State: {agent_run.state}")
    print(f"Input: {agent_run.input_data}")
    print(f"Final Result: {agent_run.final_result}")
    print(f"Error: {agent_run.error_message}")
    print(f"Current Step: {agent_run.current_step} / {agent_run.max_steps}")
    
    # Count tool executions
    tool_exec_count = ToolExecution.objects.filter(agent_run=agent_run).count()
    print(f"Tool Executions: {tool_exec_count}")
    
    # Show state transitions
    transitions = StateTransition.objects.filter(
        agent_run=agent_run
    ).order_by('transitioned_at')
    
    print(f"\nState Transitions ({transitions.count()}):")
    for t in transitions:
        print(f"  {t.transitioned_at.strftime('%H:%M:%S')} | {t.from_state} → {t.to_state}")
        if t.metadata:
            print(f"    Metadata: {t.metadata}")
    
    # Show tool executions
    tool_executions = ToolExecution.objects.filter(
        agent_run=agent_run
    ).order_by('created_at')
    
    print(f"\nTool Executions ({tool_executions.count()}):")
    for te in tool_executions:
        print(f"  {te.tool.name}@{te.tool.version}")
        print(f"    State: {te.state}")
        print(f"    Input: {te.input_args}")
        print(f"    Output: {te.output_result}")
        if te.error_message:
            print(f"    Error: {te.error_message}")


def main():
    """Main entry point."""
    parser = argparse.ArgumentParser(description='Demo agent execution')
    parser.add_argument('--mock', action='store_true', help='Use mock LLM for testing')
    parser.add_argument('--input', type=str, default="What is 7 * 6?", help='User input')
    args = parser.parse_args()
    
    print("=" * 60)
    print("  AGENT EXECUTION DEMO")
    print("=" * 60)
    
    # Check API key if not using mock
    if not args.mock and not os.environ.get("OPENAI_API_KEY"):
        print("\n✗ ERROR: OPENAI_API_KEY not set and --mock not specified")
        print("\nOptions:")
        print("  1. Set environment variable: export OPENAI_API_KEY='your-key'")
        print("  2. Use mock LLM for testing: python scripts/demo_agent_run.py --mock")
        sys.exit(1)
    
    # Setup test data
    org, project, tools = setup_test_data()
    
    # Create agent
    agent = create_calculator_agent(project, tools)
    
    # Activate agent
    if not activate_agent(agent):
        sys.exit(1)
    
    # Create agent run
    agent_run = create_and_submit_agent_run(agent, args.input)
    
    # Execute agent run
    if not execute_agent_run(agent_run.id, use_mock=args.mock):
        sys.exit(1)
    
    # Show results
    show_results(agent_run.id)
    
    print("\n" + "=" * 60)
    print("  DEMO COMPLETED")
    print("=" * 60)


if __name__ == "__main__":
    main()
