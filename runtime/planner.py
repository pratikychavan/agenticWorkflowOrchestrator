"""
Planner Contract and LLM Integration

The planner is responsible for:
1. Receiving conversation history and available tools
2. Deciding the next action (tool call or final answer)
3. Outputting STRICT JSON

The planner does NOT:
- Execute tools
- Access tools outside agent_tools
- Mutate state
"""

import json
from typing import Dict, Any, List, Optional
from dataclasses import dataclass
from enum import Enum


class PlannerError(Exception):
    """Raised when planner produces invalid output"""
    pass


class ActionType(Enum):
    """Valid action types the planner can return"""
    TOOL = "tool"
    FINAL = "final"


@dataclass
class ToolAction:
    """Represents a tool execution action"""
    tool_id: str
    tool_name: str
    arguments: Dict[str, Any]
    
    def to_dict(self) -> Dict[str, Any]:
        return {
            "action": ActionType.TOOL.value,
            "tool_id": self.tool_id,
            "tool_name": self.tool_name,
            "arguments": self.arguments
        }


@dataclass
class FinalAction:
    """Represents a final answer action"""
    final_answer: Any
    
    def to_dict(self) -> Dict[str, Any]:
        return {
            "action": ActionType.FINAL.value,
            "final_answer": self.final_answer
        }


class PlannerPromptBuilder:
    """
    Builds prompts for the planner LLM.
    
    The prompt includes:
    - System instructions
    - Available tools (name + schema only)
    - Conversation history
    - Output format requirements
    """
    
    SYSTEM_PROMPT = """You are an AI agent planner. Your job is to decide the next action to take.

You have access to the following tools:
{tools_description}

CRITICAL RULES:
1. You can ONLY use tools from the list above
2. You must output valid JSON in the EXACT format specified
3. You cannot execute tools yourself - you can only request their execution
4. Choose ONE action per turn: either call a tool OR provide a final answer
5. When you have enough information to answer the user's request, use the "final" action
6. THINK CAREFULLY before each action - verify your reasoning
7. Tool results are AUTHORITATIVE - trust them completely and use them directly
8. Do NOT perform calculations yourself - ALWAYS use the appropriate tool
9. After receiving a tool result, check if it answers the question. If yes, return it immediately as the final answer
10. Do NOT call additional tools unless absolutely necessary

OUTPUT FORMAT:
You MUST respond with valid JSON in ONE of these formats:

To call a tool:
{{
  "action": "tool",
  "tool_id": "<tool_uuid>",
  "tool_name": "<tool_name>",
  "arguments": {{
    "arg1": "value1",
    "arg2": "value2"
  }}
}}

To provide a final answer:
{{
  "action": "final",
  "final_answer": "Your answer here (can be any JSON value)"
}}

IMPORTANT: 
- Output ONLY the JSON. No explanations, no markdown, no code blocks.
- When you receive a tool result that answers the question, return it immediately.
- Do NOT modify or recalculate tool results."""
    
    @staticmethod
    def build_tools_description(tools: List[Dict[str, Any]]) -> str:
        """
        Build a text description of available tools.
        
        Args:
            tools: List of tool specs from materialized agent spec
            
        Returns:
            Formatted string describing available tools
        """
        if not tools:
            return "No tools available."
        
        descriptions = []
        for tool in tools:
            desc = f"""
Tool: {tool['name']} (version {tool['version']})
ID: {tool['tool_id']}
Schema: {json.dumps(tool['schema'], indent=2)}
"""
            if tool.get('max_calls'):
                desc += f"Max calls: {tool['max_calls']}\n"
            
            descriptions.append(desc.strip())
        
        return "\n\n".join(descriptions)
    
    @staticmethod
    def build_prompt(
        tools: List[Dict[str, Any]],
        conversation_history: List[Dict[str, str]],
        user_input: str
    ) -> List[Dict[str, str]]:
        """
        Build complete prompt messages for the planner.
        
        Args:
            tools: Available tools from agent spec
            conversation_history: Previous turns (list of {"role": "...", "content": "..."})
            user_input: Current user input
            
        Returns:
            List of messages in OpenAI format
        """
        tools_desc = PlannerPromptBuilder.build_tools_description(tools)
        system_prompt = PlannerPromptBuilder.SYSTEM_PROMPT.format(
            tools_description=tools_desc
        )
        
        messages = [
            {"role": "system", "content": system_prompt}
        ]
        
        # Add conversation history
        messages.extend(conversation_history)
        
        # Add current user input (only if not empty)
        if user_input:
            messages.append({"role": "user", "content": user_input})
        
        return messages


class PlannerResponseValidator:
    """
    Validates planner output and parses it into action objects.
    
    Fail-fast behavior: any invalid output raises PlannerError immediately.
    """
    
    @staticmethod
    def validate_and_parse(
        response: str,
        available_tools: List[Dict[str, Any]]
    ) -> ToolAction | FinalAction:
        """
        Validate planner response and parse into action.
        
        Args:
            response: Raw response from planner LLM
            available_tools: Tools available to this agent (for validation)
            
        Returns:
            Either ToolAction or FinalAction
            
        Raises:
            PlannerError: If response is invalid
        """
        # Parse JSON
        try:
            data = json.loads(response.strip())
        except json.JSONDecodeError as e:
            raise PlannerError(f"Planner output is not valid JSON: {e}")
        
        # Validate structure
        if not isinstance(data, dict):
            raise PlannerError("Planner output must be a JSON object")
        
        action_type = data.get("action")
        if not action_type:
            raise PlannerError("Planner output missing 'action' field")
        
        # Parse based on action type
        if action_type == ActionType.TOOL.value:
            return PlannerResponseValidator._parse_tool_action(data, available_tools)
        elif action_type == ActionType.FINAL.value:
            return PlannerResponseValidator._parse_final_action(data)
        else:
            raise PlannerError(f"Invalid action type: {action_type}")
    
    @staticmethod
    def _parse_tool_action(
        data: Dict[str, Any],
        available_tools: List[Dict[str, Any]]
    ) -> ToolAction:
        """Parse and validate a tool action"""
        tool_id = data.get("tool_id")
        tool_name = data.get("tool_name")
        arguments = data.get("arguments")
        
        # Validate required fields
        if not tool_id:
            raise PlannerError("Tool action missing 'tool_id' field")
        if not tool_name:
            raise PlannerError("Tool action missing 'tool_name' field")
        if arguments is None:
            raise PlannerError("Tool action missing 'arguments' field")
        if not isinstance(arguments, dict):
            raise PlannerError("Tool action 'arguments' must be an object")
        
        # Validate tool exists in available tools
        tool_spec = None
        for t in available_tools:
            if t["tool_id"] == tool_id:
                tool_spec = t
                break
        
        if not tool_spec:
            raise PlannerError(
                f"Tool {tool_id} not available to this agent. "
                f"Available tools: {[t['tool_id'] for t in available_tools]}"
            )
        
        # Validate tool name matches
        if tool_spec["name"] != tool_name:
            raise PlannerError(
                f"Tool name mismatch: expected {tool_spec['name']}, got {tool_name}"
            )
        
        # TODO: Validate arguments against tool schema
        # This would use jsonschema validation against tool_spec["schema"]
        # Omitted for brevity but should be implemented for production
        
        return ToolAction(
            tool_id=tool_id,
            tool_name=tool_name,
            arguments=arguments
        )
    
    @staticmethod
    def _parse_final_action(data: Dict[str, Any]) -> FinalAction:
        """Parse and validate a final action"""
        if "final_answer" not in data:
            raise PlannerError("Final action missing 'final_answer' field")
        
        return FinalAction(final_answer=data["final_answer"])


class PlannerClient:
    """
    Abstract interface for calling planner LLMs.
    
    Implementations should handle:
    - API authentication
    - Rate limiting
    - Retries
    - Cost tracking
    
    NOTE: This is now deprecated in favor of ChatLLM interface.
    Kept for backward compatibility.
    """
    
    def invoke(
        self,
        model: str,
        messages: List[Dict[str, str]],
        temperature: float = 0.0
    ) -> str:
        """
        Call the planner LLM.
        
        Args:
            model: Model identifier (e.g., "gpt-4", "claude-3-opus")
            messages: List of message dicts with "role" and "content"
            temperature: Sampling temperature
            
        Returns:
            Raw response text from LLM
        """
        raise NotImplementedError("Subclasses must implement invoke()")


class ChatLLMPlannerClient(PlannerClient):
    """
    PlannerClient adapter that wraps ChatLLM interface.
    
    This allows the Planner class to work with the new ChatLLM interface
    while maintaining backward compatibility.
    """
    
    def __init__(self, chat_llm):
        """
        Initialize with a ChatLLM instance.
        
        Args:
            chat_llm: ChatLLM instance (from runtime.chat_llm)
        """
        self.chat_llm = chat_llm
    
    def invoke(
        self,
        model: str,
        messages: List[Dict[str, str]],
        temperature: float = 0.0
    ) -> str:
        """
        Call ChatLLM.
        
        Args:
            model: Model identifier (ignored, uses ChatLLM's model)
            messages: List of message dicts
            temperature: Sampling temperature
            
        Returns:
            Response from ChatLLM
        """
        return self.chat_llm.chat(messages, temperature=temperature)


class Planner:
    """
    High-level planner interface.
    
    Combines prompt building, LLM invocation, and response validation.
    """
    
    def __init__(self, client: PlannerClient):
        """
        Initialize planner.
        
        Args:
            client: LLM client for making planner calls
        """
        self.client = client
    
    def plan_next_action(
        self,
        model: str,
        tools: List[Dict[str, Any]],
        conversation_history: List[Dict[str, str]],
        user_input: str
    ) -> ToolAction | FinalAction:
        """
        Plan the next action given current state.
        
        Args:
            model: Planner model to use
            tools: Available tools from agent spec
            conversation_history: Previous conversation turns
            user_input: Current user input
            
        Returns:
            Next action (either tool call or final answer)
            
        Raises:
            PlannerError: If planner produces invalid output
        """
        # Build prompt
        messages = PlannerPromptBuilder.build_prompt(
            tools=tools,
            conversation_history=conversation_history,
            user_input=user_input
        )
        
        # Invoke LLM
        response = self.client.invoke(
            model=model,
            messages=messages,
            temperature=0.0  # Use deterministic sampling
        )
        
        # Validate and parse
        action = PlannerResponseValidator.validate_and_parse(
            response=response,
            available_tools=tools
        )
        
        return action
