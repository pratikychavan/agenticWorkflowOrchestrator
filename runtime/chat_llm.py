"""
ChatLLM implementation for the enterprise platform.

This module provides the LLM interface that replaces the prototype's ChatLLM.
It is used ONLY in the agent runner (data plane), never in Django services.

The LLM client is instantiated with credentials from environment variables
and configured using parameters from the materialized agent spec.
"""

import os
from typing import List, Dict, Any, Optional
from abc import ABC, abstractmethod


class ChatLLMError(Exception):
    """Raised when LLM interaction fails"""
    pass


class ChatLLM(ABC):
    """
    Abstract base class for chat-based LLMs.
    
    This interface abstracts away the specific LLM provider.
    Implementations should handle:
    - API authentication
    - Request/response formatting
    - Error handling and retries
    - Rate limiting
    """
    
    @abstractmethod
    def chat(
        self,
        messages: List[Dict[str, str]],
        temperature: float = 0.0,
        max_tokens: Optional[int] = None
    ) -> str:
        """
        Send messages to the LLM and get a response.
        
        Args:
            messages: List of message dicts with "role" and "content"
            temperature: Sampling temperature (0.0 = deterministic)
            max_tokens: Maximum tokens in response
            
        Returns:
            Response text from the LLM
            
        Raises:
            ChatLLMError: If the LLM call fails
        """
        pass


class OpenAIChatLLM(ChatLLM):
    """
    OpenAI implementation of ChatLLM.
    
    Uses OpenAI's chat completion API for GPT models.
    API key must be provided via environment variable or constructor.
    """
    
    def __init__(self, api_key: Optional[str] = None, model: str = "gpt-4"):
        """
        Initialize OpenAI chat LLM.
        
        Args:
            api_key: OpenAI API key (if None, reads from OPENAI_API_KEY env var)
            model: Model identifier (e.g., "gpt-4", "gpt-3.5-turbo")
        """
        self.api_key = api_key or os.environ.get("OPENAI_API_KEY")
        if not self.api_key:
            raise ChatLLMError(
                "OpenAI API key not provided. "
                "Set OPENAI_API_KEY environment variable or pass api_key parameter."
            )
        
        self.model = model
        
        # Initialize OpenAI client
        try:
            import openai
            self.client = openai.OpenAI(api_key=self.api_key)
        except ImportError:
            raise ChatLLMError(
                "openai package not installed. "
                "Install with: pip install openai"
            )
    
    def chat(
        self,
        messages: List[Dict[str, str]],
        temperature: float = 0.0,
        max_tokens: Optional[int] = None
    ) -> str:
        """
        Call OpenAI chat completion API.
        
        Args:
            messages: List of message dicts with "role" and "content"
            temperature: Sampling temperature
            max_tokens: Maximum tokens in response
            
        Returns:
            Response text from GPT
            
        Raises:
            ChatLLMError: If the API call fails
        """
        try:
            kwargs = {
                "model": self.model,
                "messages": messages,
                "temperature": temperature,
            }
            
            if max_tokens is not None:
                kwargs["max_tokens"] = max_tokens
            
            response = self.client.chat.completions.create(**kwargs)
            return response.choices[0].message.content
            
        except Exception as e:
            raise ChatLLMError(f"OpenAI API call failed: {e}")


class MockChatLLM(ChatLLM):
    """
    Mock LLM for testing without API calls.
    
    Returns predefined responses based on simple pattern matching.
    Useful for testing the platform without API costs.
    """
    
    def __init__(self):
        """Initialize mock LLM with predefined responses."""
        self.call_count = 0
    
    def chat(
        self,
        messages: List[Dict[str, str]],
        temperature: float = 0.0,
        max_tokens: Optional[int] = None
    ) -> str:
        """
        Return mock response based on input patterns.
        
        For testing purposes, this recognizes common patterns
        and returns appropriate tool calls or final answers.
        Extracts tool IDs from the system message.
        """
        self.call_count += 1
        
        # Extract available tools from system message using text parsing
        tools_by_name = {}
        for msg in messages:
            if msg.get("role") == "system":
                content = msg.get("content", "")
                
                # Parse tool definitions from text format
                # Format: "Tool: name (version x.x)\nID: uuid\n..."
                import re
                tool_blocks = re.split(r'Tool: ', content)
                for block in tool_blocks[1:]:  # Skip first empty split
                    lines = block.split('\n')
                    if len(lines) >= 2:
                        # First line has name and version
                        name_match = re.match(r'(\w+)\s+\(version', lines[0])
                        if name_match:
                            tool_name = name_match.group(1)
                            # Second line should have ID
                            id_match = re.match(r'ID:\s+([a-f0-9-]+)', lines[1])
                            if id_match:
                                tool_id = id_match.group(1)
                                tools_by_name[tool_name] = tool_id
                break
        
        # Get last user message
        user_message = ""
        for msg in reversed(messages):
            if msg.get("role") == "user":
                user_message = msg.get("content", "").lower()
                break
        
        # Pattern matching for tool calls
        if "7 * 6" in user_message or "7*6" in user_message:
            tool_id = tools_by_name.get("multiply", "UNKNOWN_TOOL_ID")
            return f'''
{{
  "action": "tool",
  "tool_id": "{tool_id}",
  "tool_name": "multiply",
  "arguments": {{
    "a": 7,
    "b": 6
  }}
}}
'''
        
        # Check if this is a tool result
        if "tool result" in user_message or "result" in user_message:
            # Try to extract the numeric result
            import re
            result_match = re.search(r'"result":\s*(\d+)', user_message)
            if result_match:
                result = result_match.group(1)
                return f'''
{{
  "action": "final",
  "final_answer": "The result of 7 * 6 is {result}."
}}
'''
        
        # Pattern for addition
        if "+" in user_message:
            tool_id = tools_by_name.get("add", "UNKNOWN_TOOL_ID")
            return f'''
{{
  "action": "tool",
  "tool_id": "{tool_id}",
  "tool_name": "add",
  "arguments": {{
    "a": 5,
    "b": 3
  }}
}}
'''
        
        # Pattern for explanations
        if "explain" in user_message or "what is" in user_message:
            if "agent" in user_message:
                return '''
{
  "action": "final",
  "final_answer": "An agent is an autonomous system that perceives its environment and takes actions to achieve specific goals."
}
'''
        
        # Default: ask for clarification
        return '''
{
  "action": "final",
  "final_answer": "I don't understand the question. Please rephrase."
}
'''


def create_chat_llm(
    model: str,
    api_key: Optional[str] = None,
    use_mock: bool = False
) -> ChatLLM:
    """
    Factory function to create appropriate ChatLLM instance.
    
    Args:
        model: Model identifier (e.g., "gpt-4")
        api_key: Optional API key (if None, reads from environment)
        use_mock: If True, returns MockChatLLM for testing
        
    Returns:
        ChatLLM instance
    """
    if use_mock:
        return MockChatLLM()
    
    # Determine provider from model name
    if model.startswith("gpt-"):
        return OpenAIChatLLM(api_key=api_key, model=model)
    else:
        # TODO: Add support for other providers (Claude, etc.)
        raise ChatLLMError(f"Unsupported model: {model}")
