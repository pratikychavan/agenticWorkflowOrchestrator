#!/usr/bin/env python
"""
Complete end-to-end test with OpenAI.

This script:
1. Creates org, project, tool, agent
2. Links tool to agent
3. Activates agent
4. Triggers a run
5. Executes with real OpenAI API
6. Shows the result

Usage:
    export OPENAI_API_KEY='your-key'
    python scripts/run_with_openai.py
"""

import os
import sys

# Add parent directory to path so we can import Django apps
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import django

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'agenticworkflows.settings')
django.setup()

from organizations.models import Organization
from projects.models import Project
from tools.models import Tool
from agents.models import Agent, AgentTool
from executions.models import AgentRun
from agents.services import AgentValidationService, AgentActivationService
from runtime.agent_runner import AgentRunner
from runtime.planner import Planner, ChatLLMPlannerClient
from runtime.chat_llm import create_chat_llm


def main():
    # Check for API key
    if not os.environ.get("OPENAI_API_KEY"):
        print("ERROR: OPENAI_API_KEY environment variable not set")
        print("\nUsage:")
        print("  export OPENAI_API_KEY='your-key'")
        print("  python scripts/run_with_openai.py")
        sys.exit(1)
    
    print("=" * 60)
    print("AGENT EXECUTION WITH OPENAI")
    print("=" * 60)
    
    # 1. Create organization
    print("\n1. Creating organization...")
    org = Organization.objects.create(name="Test Org")
    print(f"   ✓ Organization: {org.name} ({org.id})")
    
    # 2. Create project
    print("\n2. Creating project...")
    project = Project.objects.create(
        organization=org,
        name="Math Project"
    )
    print(f"   ✓ Project: {project.name} ({project.id})")
    
    # 3. Create multiply tool
    print("\n3. Creating tool...")
    tool = Tool.objects.create(
        organization=org,
        name="multiply",
        version="1.0.0",
        scope="project",
        project=project,
        executor="python",
        entrypoint="runtime.sample_tools:multiply",
        schema={
            "parameters": {
                "type": "object",
                "properties": {
                    "a": {"type": "number", "description": "First number"},
                    "b": {"type": "number", "description": "Second number"}
                },
                "required": ["a", "b"]
            },
            "returns": {
                "type": "number",
                "description": "The product of a and b"
            }
        }
    )
    print(f"   ✓ Tool: {tool.name}:{tool.version} ({tool.id})")
    
    # 4. Create agent
    print("\n4. Creating agent...")
    agent = Agent.objects.create(
        project=project,
        name="Calculator Agent",
        description="An agent that can multiply numbers",
        planner_model="gpt-4o",  # Using gpt-4o for better reasoning
        max_steps=5
    )
    print(f"   ✓ Agent: {agent.name} ({agent.id})")
    
    # 5. Link tool to agent
    print("\n5. Linking tool to agent...")
    AgentTool.objects.create(agent=agent, tool=tool)
    print(f"   ✓ Linked {tool.name} to {agent.name}")
    
    # 6. Validate agent
    print("\n6. Validating agent...")
    validation_errors = AgentValidationService.validate_agent(agent)
    if validation_errors:
        print(f"   ✗ Validation failed:")
        for error in validation_errors:
            print(f"     - {error}")
        sys.exit(1)
    print(f"   ✓ Agent validated successfully")
    
    # 7. Activate agent
    print("\n7. Activating agent...")
    AgentActivationService.activate_agent(agent)
    print(f"   ✓ Agent activated with materialized spec")
    
    # 8. Trigger run
    print("\n8. Triggering agent run...")
    agent_run = AgentRun.objects.create(
        agent=agent,
        input_data={
            "user_input": "What is 7 multiplied by 6? Use the multiply tool."
        },
        max_steps=agent.max_steps,
        metadata={
            "source": "run_with_openai.py",
            "model": agent.planner_model
        }
    )
    print(f"   ✓ Run created: {agent_run.id}")
    print(f"   ✓ State: {agent_run.state}")
    print(f"   ✓ Input: {agent_run.input_data['user_input']}")
    
    # 9. Execute with OpenAI
    print("\n9. Executing with OpenAI...")
    print(f"   Model: {agent.planner_model}")
    print(f"   Max steps: {agent.max_steps}")
    print()
    
    try:
        # Create LLM client
        chat_llm = create_chat_llm(
            model=agent.planner_model,
            api_key=os.environ.get("OPENAI_API_KEY"),
            use_mock=False
        )
        
        # Create planner
        planner_client = ChatLLMPlannerClient(chat_llm)
        planner = Planner(client=planner_client)
        
        # Create and run agent runner
        runner = AgentRunner(planner=planner)
        runner.run(str(agent_run.id))
        
        print("\n" + "=" * 60)
        
    except Exception as e:
        print(f"\n   ✗ Execution failed: {e}")
        import traceback
        traceback.print_exc()
        sys.exit(1)
    
    # 10. Show results
    print("\n10. Results:")
    agent_run.refresh_from_db()
    
    print(f"   State: {agent_run.state}")
    print(f"   Steps: {agent_run.current_step}")
    
    if agent_run.final_result:
        print(f"\n   Final Answer:")
        print(f"   {agent_run.final_result.get('answer', 'N/A')}")
    
    if agent_run.error_message:
        print(f"\n   Error: {agent_run.error_message}")
    
    # Show tool executions
    tool_executions = agent_run.tool_executions.all()
    if tool_executions:
        print(f"\n   Tool Executions ({tool_executions.count()}):")
        for te in tool_executions:
            print(f"     • {te.tool.name}")
            print(f"       Input: {te.input_args}")
            print(f"       Output: {te.output_result}")
            print(f"       State: {te.state}")
    
    print("\n" + "=" * 60)
    print("EXECUTION COMPLETE")
    print("=" * 60)
    
    # Cleanup option
    print("\nTo cleanup:")
    print(f"  python -c \"import django; django.setup(); from organizations.models import Organization; Organization.objects.filter(id='{org.id}').delete()\"")


if __name__ == "__main__":
    main()
