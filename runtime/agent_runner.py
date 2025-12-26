"""
Agent Runtime

This is the execution layer that runs agent logic.

Key characteristics:
- Stateless: loads immutable agent spec from database
- Does NOT use Django ORM during execution loop
- Polls execution state from database
- Emits heartbeats
- Exits cleanly on completion/failure/cancellation

The runtime:
1. Loads agent spec and run state
2. Invokes planner LLM
3. Submits tool executions (async)
4. Polls tool execution state
5. Updates agent run state
6. Repeats until final answer or max steps
"""

import os
import sys
import time
import json
import signal
from typing import Dict, Any, List, Optional
from dataclasses import dataclass

# We import Django for database access, but only via REST API in production
# For now, direct model access is acceptable
import django
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'agenticworkflows.settings')
django.setup()

from executions.models import AgentRun, ToolExecution
from executions.services import AgentRunService, ToolExecutionService
from agents.services import AgentSpecService
from runtime.planner import Planner, PlannerClient, ChatLLMPlannerClient, ActionType, PlannerError, ToolAction, FinalAction
from runtime.executors import get_executor_registry, ExecutorError
from runtime.chat_llm import create_chat_llm, ChatLLMError


class AgentRuntimeError(Exception):
    """Raised when agent runtime encounters an error"""
    pass


@dataclass
class AgentContext:
    """Context for a running agent"""
    agent_run_id: str
    agent_spec: Dict[str, Any]
    conversation_history: List[Dict[str, str]]
    tool_call_counts: Dict[str, int]  # tool_id -> count


class AgentRunner:
    """
    Stateless agent runner.
    
    This class does not maintain long-lived state.
    All state is in the database.
    """
    
    def __init__(
        self,
        planner: Planner,
        poll_interval: float = 2.0,
        heartbeat_interval: float = 10.0
    ):
        """
        Initialize agent runner.
        
        Args:
            planner: Planner instance for LLM calls
            poll_interval: Seconds between execution polls
            heartbeat_interval: Seconds between heartbeats
        """
        self.planner = planner
        self.poll_interval = poll_interval
        self.heartbeat_interval = heartbeat_interval
        self.executor_registry = get_executor_registry()
        
        # Track last heartbeat time
        self._last_heartbeat = 0.0
        
        # Cancellation flag (set by signal handler)
        self._cancelled = False
    
    def run(self, agent_run_id: str) -> None:
        """
        Run an agent execution.
        
        This is the main entry point. It:
        1. Loads agent run and spec
        2. Marks run as running
        3. Executes agent loop
        4. Marks run as completed/failed
        5. Exits
        
        Args:
            agent_run_id: UUID of the agent run to execute
        """
        # Set up signal handlers for graceful shutdown
        signal.signal(signal.SIGTERM, self._handle_sigterm)
        signal.signal(signal.SIGINT, self._handle_sigterm)
        
        try:
            # Load agent run
            agent_run = AgentRun.objects.get(id=agent_run_id)
            
            # Verify state
            if agent_run.state != AgentRun.STATE_SUBMITTED:
                raise AgentRuntimeError(
                    f"Agent run {agent_run_id} is in state {agent_run.state}, "
                    f"expected {AgentRun.STATE_SUBMITTED}"
                )
            
            # Load agent spec
            agent_spec = AgentSpecService.get_active_agent_spec(
                str(agent_run.agent_id)
            )
            if not agent_spec:
                raise AgentRuntimeError(
                    f"Agent {agent_run.agent_id} has no active spec"
                )
            
            # Mark as running
            AgentRunService.mark_running(agent_run)
            self._emit_heartbeat(agent_run)
            
            # Initialize context
            context = AgentContext(
                agent_run_id=agent_run_id,
                agent_spec=agent_spec,
                conversation_history=[],
                tool_call_counts={}
            )
            
            # Execute agent loop
            self._execute_agent_loop(agent_run, context)
            
        except AgentRuntimeError as e:
            # Mark as failed
            agent_run = AgentRun.objects.get(id=agent_run_id)
            AgentRunService.mark_failed(
                agent_run,
                error_message=str(e),
                error_details={"type": "AgentRuntimeError"}
            )
            raise
        
        except Exception as e:
            # Unexpected error
            agent_run = AgentRun.objects.get(id=agent_run_id)
            AgentRunService.mark_failed(
                agent_run,
                error_message=f"Unexpected error: {e}",
                error_details={
                    "type": type(e).__name__,
                    "message": str(e)
                }
            )
            raise
    
    def _execute_agent_loop(
        self,
        agent_run: AgentRun,
        context: AgentContext
    ) -> None:
        """
        Main agent execution loop.
        
        Loop:
        1. Check if max steps reached
        2. Check for cancellation
        3. Call planner
        4. If tool action: submit execution and wait
        5. If final action: save result and exit
        6. Emit heartbeat
        7. Increment step
        """
        max_steps = context.agent_spec["planner"]["max_steps"]
        user_input = json.dumps(agent_run.input_data)
        
        for step in range(max_steps):
            # Check cancellation
            if self._cancelled:
                agent_run = AgentRun.objects.get(id=context.agent_run_id)
                AgentRunService.mark_cancelled(agent_run, reason="Cancelled by signal")
                return
            
            # Emit heartbeat
            self._emit_heartbeat(agent_run)
            
            # Increment step counter
            agent_run = AgentRun.objects.get(id=context.agent_run_id)
            AgentRunService.increment_step(agent_run)
            
            # Call planner
            try:
                action = self.planner.plan_next_action(
                    model=context.agent_spec["planner"]["model"],
                    tools=context.agent_spec["tools"],
                    conversation_history=context.conversation_history,
                    user_input=user_input if step == 0 else ""
                )
            except PlannerError as e:
                raise AgentRuntimeError(f"Planner error: {e}")
            
            # Handle action based on type
            if hasattr(action, 'tool_id'):
                # ToolAction - has tool_id attribute
                tool_result = self._execute_tool_action(
                    agent_run=agent_run,
                    action=action,
                    context=context,
                    step_number=step + 1
                )
                
                # Add to conversation history
                context.conversation_history.append({
                    "role": "assistant",
                    "content": json.dumps(action.to_dict())
                })
                context.conversation_history.append({
                    "role": "user",
                    "content": f"Tool result: {json.dumps(tool_result)}"
                })
                
            else:
                # FinalAction - check if it's actually a FinalAction instance
                if hasattr(action, 'final_answer'):
                    agent_run = AgentRun.objects.get(id=context.agent_run_id)
                    AgentRunService.mark_completed(
                        agent_run,
                        final_result={"answer": action.final_answer}
                    )
                    return
                else:
                    # Shouldn't happen, but handle gracefully
                    agent_run = AgentRun.objects.get(id=context.agent_run_id)
                    AgentRunService.mark_completed(
                        agent_run,
                        final_result={"answer": str(action)}
                    )
                    return
        
        # Max steps reached without final answer
        agent_run = AgentRun.objects.get(id=context.agent_run_id)
        AgentRunService.mark_failed(
            agent_run,
            error_message=f"Max steps ({max_steps}) reached without final answer",
            error_details={"type": "MaxStepsExceeded"}
        )
    
    def _execute_tool_action(
        self,
        agent_run: AgentRun,
        action: Any,  # ToolAction
        context: AgentContext,
        step_number: int
    ) -> Dict[str, Any]:
        """
        Execute a tool action and wait for completion.
        
        This:
        1. Validates tool call constraints
        2. Creates ToolExecution record
        3. Submits to executor
        4. Polls until completion
        5. Returns result
        """
        tool_id = action.tool_id
        
        # Find tool spec
        tool_spec = None
        for t in context.agent_spec["tools"]:
            if t["tool_id"] == tool_id:
                tool_spec = t
                break
        
        if not tool_spec:
            raise AgentRuntimeError(f"Tool {tool_id} not found in agent spec")
        
        # Check max_calls constraint
        if tool_spec.get("max_calls"):
            current_count = context.tool_call_counts.get(tool_id, 0)
            if current_count >= tool_spec["max_calls"]:
                raise AgentRuntimeError(
                    f"Tool {tool_spec['name']} has reached max calls limit "
                    f"({tool_spec['max_calls']})"
                )
        
        # Create execution record
        tool_execution = ToolExecutionService.create_tool_execution(
            agent_run=agent_run,
            tool_id=tool_id,
            step_number=step_number,
            input_args=action.arguments
        )
        
        # Get executor
        executor_type = tool_spec["executor"]
        try:
            executor = self.executor_registry.get_executor(executor_type)
        except ExecutorError as e:
            ToolExecutionService.mark_failed(
                tool_execution,
                error_message=str(e)
            )
            raise AgentRuntimeError(f"Executor error: {e}")
        
        # Submit execution
        try:
            executor_metadata = executor.submit(
                tool_spec=tool_spec,
                input_args=action.arguments,
                execution_id=str(tool_execution.id)
            )
            
            ToolExecutionService.mark_running(
                tool_execution,
                executor_metadata=executor_metadata
            )
        except ExecutorError as e:
            ToolExecutionService.mark_failed(
                tool_execution,
                error_message=str(e)
            )
            raise AgentRuntimeError(f"Failed to submit tool execution: {e}")
        
        # Poll until completion
        result = self._poll_tool_execution(tool_execution, executor, executor_metadata)
        
        # Update call count
        context.tool_call_counts[tool_id] = context.tool_call_counts.get(tool_id, 0) + 1
        
        return result
    
    def _poll_tool_execution(
        self,
        tool_execution: ToolExecution,
        executor: Any,
        executor_metadata: Dict[str, Any]
    ) -> Dict[str, Any]:
        """
        Poll tool execution until completion.
        
        Returns result or raises error.
        """
        while True:
            # Check cancellation
            if self._cancelled:
                executor.cancel(str(tool_execution.id), executor_metadata)
                ToolExecutionService.mark_cancelled(
                    tool_execution,
                    reason="Agent run cancelled"
                )
                raise AgentRuntimeError("Execution cancelled")
            
            # Poll executor
            status = executor.poll(str(tool_execution.id), executor_metadata)
            
            if status["state"] == "completed":
                result = status.get("result", {})
                tool_execution = ToolExecution.objects.get(id=tool_execution.id)
                ToolExecutionService.mark_completed(tool_execution, output_result=result)
                return result
            
            elif status["state"] == "failed":
                error = status.get("error", "Tool execution failed")
                tool_execution = ToolExecution.objects.get(id=tool_execution.id)
                ToolExecutionService.mark_failed(tool_execution, error_message=error)
                raise AgentRuntimeError(f"Tool execution failed: {error}")
            
            # Still running, emit heartbeat and sleep
            tool_execution = ToolExecution.objects.get(id=tool_execution.id)
            ToolExecutionService.record_heartbeat(tool_execution)
            
            time.sleep(self.poll_interval)
    
    def _emit_heartbeat(self, agent_run: AgentRun) -> None:
        """Emit heartbeat if interval elapsed"""
        now = time.time()
        if now - self._last_heartbeat >= self.heartbeat_interval:
            agent_run = AgentRun.objects.get(id=agent_run.id)
            AgentRunService.record_heartbeat(agent_run)
            self._last_heartbeat = now
    
    def _handle_sigterm(self, signum, frame):
        """Handle termination signal"""
        self._cancelled = True


def main():
    """
    CLI entry point for agent runner.
    
    Usage:
        python -m runtime.agent_runner <agent_run_id> [--mock]
    """
    import argparse
    
    parser = argparse.ArgumentParser(description='Run an agent execution')
    parser.add_argument('agent_run_id', type=str, help='UUID of the agent run')
    parser.add_argument('--mock', action='store_true', help='Use mock LLM for testing')
    args = parser.parse_args()
    
    agent_run_id = args.agent_run_id
    use_mock = args.mock
    
    # Check if we should use mock or real LLM
    if not use_mock and not os.environ.get("OPENAI_API_KEY"):
        print("ERROR: OPENAI_API_KEY not set and --mock not specified", file=sys.stderr)
        print("\nOptions:", file=sys.stderr)
        print("  1. Set environment variable: export OPENAI_API_KEY='your-key'", file=sys.stderr)
        print("  2. Use mock LLM for testing: python -m runtime.agent_runner <id> --mock", file=sys.stderr)
        sys.exit(1)
    
    try:
        # Get agent run to determine model
        agent_run = AgentRun.objects.get(id=agent_run_id)
        agent_spec = AgentSpecService.get_active_agent_spec(str(agent_run.agent_id))
        
        if not agent_spec:
            print(f"ERROR: Agent {agent_run.agent_id} has no active spec", file=sys.stderr)
            sys.exit(1)
        
        model = agent_spec["planner"]["model"]
        
        # Create ChatLLM instance
        chat_llm = create_chat_llm(
            model=model,
            api_key=os.environ.get("OPENAI_API_KEY"),
            use_mock=use_mock
        )
        
        # Create planner client adapter
        planner_client = ChatLLMPlannerClient(chat_llm)
        planner = Planner(client=planner_client)
        
        # Create and run agent runner
        runner = AgentRunner(planner=planner)
        
        print(f"Starting agent run: {agent_run_id}")
        if use_mock:
            print("Using MOCK LLM (no API calls)")
        else:
            print(f"Using LLM: {model}")
        
        runner.run(agent_run_id)
        
        print(f"Agent run completed: {agent_run_id}")
        
    except ChatLLMError as e:
        print(f"ERROR: ChatLLM error: {e}", file=sys.stderr)
        sys.exit(1)
    except AgentRuntimeError as e:
        print(f"ERROR: Agent runtime error: {e}", file=sys.stderr)
        sys.exit(1)
    except Exception as e:
        print(f"ERROR: Unexpected error: {e}", file=sys.stderr)
        import traceback
        traceback.print_exc()
        sys.exit(1)


if __name__ == "__main__":
    main()
