"""
Safety and Validation Layer

This module enforces security constraints:
1. No dynamic code execution from user input
2. No planner access to tools outside agent_tools
3. No runtime DB schema mutation
4. Input validation and sanitization
5. Resource limits and quotas

These constraints ensure the system is enterprise-safe.
"""

import re
import json
from typing import Dict, Any, Optional, List
from jsonschema import validate, ValidationError as JSONSchemaValidationError


class SafetyViolation(Exception):
    """Raised when a safety constraint is violated"""
    pass


class InputValidator:
    """
    Validates and sanitizes user inputs.
    
    Prevents:
    - Code injection
    - SQL injection
    - Path traversal
    - Excessively large inputs
    """
    
    # Maximum sizes to prevent DoS
    MAX_INPUT_SIZE = 1024 * 1024  # 1 MB
    MAX_STRING_LENGTH = 10000
    MAX_ARRAY_LENGTH = 1000
    MAX_OBJECT_KEYS = 100
    MAX_NESTING_DEPTH = 10
    
    @staticmethod
    def validate_json_size(data: Any) -> None:
        """
        Validate JSON data size and complexity.
        
        Args:
            data: JSON-serializable data
            
        Raises:
            SafetyViolation: If data exceeds limits
        """
        # Check serialized size
        serialized = json.dumps(data)
        if len(serialized) > InputValidator.MAX_INPUT_SIZE:
            raise SafetyViolation(
                f"Input too large: {len(serialized)} bytes "
                f"(max {InputValidator.MAX_INPUT_SIZE})"
            )
        
        # Check structure complexity
        InputValidator._check_complexity(data, depth=0)
    
    @staticmethod
    def _check_complexity(data: Any, depth: int) -> None:
        """Recursively check data structure complexity"""
        if depth > InputValidator.MAX_NESTING_DEPTH:
            raise SafetyViolation(
                f"Input nested too deeply: {depth} levels "
                f"(max {InputValidator.MAX_NESTING_DEPTH})"
            )
        
        if isinstance(data, str):
            if len(data) > InputValidator.MAX_STRING_LENGTH:
                raise SafetyViolation(
                    f"String too long: {len(data)} chars "
                    f"(max {InputValidator.MAX_STRING_LENGTH})"
                )
        
        elif isinstance(data, list):
            if len(data) > InputValidator.MAX_ARRAY_LENGTH:
                raise SafetyViolation(
                    f"Array too long: {len(data)} items "
                    f"(max {InputValidator.MAX_ARRAY_LENGTH})"
                )
            for item in data:
                InputValidator._check_complexity(item, depth + 1)
        
        elif isinstance(data, dict):
            if len(data) > InputValidator.MAX_OBJECT_KEYS:
                raise SafetyViolation(
                    f"Object has too many keys: {len(data)} "
                    f"(max {InputValidator.MAX_OBJECT_KEYS})"
                )
            for value in data.values():
                InputValidator._check_complexity(value, depth + 1)
    
    @staticmethod
    def validate_identifier(identifier: str, name: str = "identifier", allow_dots: bool = False) -> None:
        """
        Validate that a string is a safe identifier.
        
        Safe identifiers:
        - Contain only alphanumeric, underscore, hyphen (and optionally dots)
        - Start with letter or underscore (or digit if dots allowed, for versions like "1.0")
        - Are not excessively long
        
        Args:
            identifier: String to validate
            name: Name of the field (for error messages)
            allow_dots: Whether to allow dots (for version numbers)
            
        Raises:
            SafetyViolation: If identifier is unsafe
        """
        if not identifier:
            raise SafetyViolation(f"{name} cannot be empty")
        
        if len(identifier) > 255:
            raise SafetyViolation(f"{name} too long: {len(identifier)} chars (max 255)")
        
        if allow_dots:
            # For versions like "1.0" or "v1.2.3"
            pattern = r'^[a-zA-Z0-9_][a-zA-Z0-9_.-]*$'
        else:
            # For names
            pattern = r'^[a-zA-Z_][a-zA-Z0-9_-]*$'
        
        if not re.match(pattern, identifier):
            raise SafetyViolation(
                f"{name} contains invalid characters: {identifier}. "
                "Must start with letter/underscore and contain only alphanumeric, underscore, hyphen."
            )
    
    @staticmethod
    def validate_entrypoint(entrypoint: str, executor_type: str) -> None:
        """
        Validate tool entrypoint for safety.
        
        Args:
            entrypoint: Entrypoint string
            executor_type: "python", "docker", or "remote"
            
        Raises:
            SafetyViolation: If entrypoint is unsafe
        """
        if not entrypoint:
            raise SafetyViolation("Entrypoint cannot be empty")
        
        if executor_type == "python":
            # Format: "module.path:function_name"
            if ":" not in entrypoint:
                raise SafetyViolation(
                    "Python entrypoint must be in format 'module.path:function_name'"
                )
            
            module_path, function_name = entrypoint.split(":", 1)
            
            # Validate module path
            if not re.match(r'^[a-zA-Z_][a-zA-Z0-9_.]*$', module_path):
                raise SafetyViolation(
                    f"Invalid module path: {module_path}. "
                    "Must contain only alphanumeric, underscore, dot."
                )
            
            # Validate function name is valid Python identifier
            if not function_name.isidentifier():
                raise SafetyViolation(
                    f"Invalid function name: {function_name}. "
                    "Must be a valid Python identifier."
                )
            
            # Prevent dangerous module imports
            dangerous_modules = [
                "os.system", "subprocess", "eval", "exec",
                "__import__", "importlib.import_module"
            ]
            if any(dangerous in module_path for dangerous in dangerous_modules):
                raise SafetyViolation(
                    f"Dangerous module path: {module_path}"
                )
        
        elif executor_type == "docker":
            # Format: "image:tag" or "registry/image:tag"
            # Basic validation - no shell metacharacters
            if re.search(r'[;&|`$(){}\[\]]', entrypoint):
                raise SafetyViolation(
                    f"Docker entrypoint contains shell metacharacters: {entrypoint}"
                )
        
        elif executor_type == "remote":
            # Format: URL
            if not entrypoint.startswith(("http://", "https://")):
                raise SafetyViolation(
                    f"Remote entrypoint must be HTTP(S) URL: {entrypoint}"
                )
            
            # Prevent localhost/private IP access (basic check)
            if re.search(r'(localhost|127\.0\.0\.1|0\.0\.0\.0)', entrypoint, re.IGNORECASE):
                raise SafetyViolation(
                    "Remote entrypoint cannot target localhost"
                )


class ToolAccessValidator:
    """
    Validates that tools are only accessed according to policy.
    
    Ensures:
    - Planner only sees allowed tools
    - Tools match agent_tools configuration
    - Tool call counts don't exceed limits
    """
    
    @staticmethod
    def validate_tool_access(
        tool_id: str,
        agent_spec: Dict[str, Any],
        call_counts: Dict[str, int]
    ) -> None:
        """
        Validate that a tool can be called.
        
        Args:
            tool_id: UUID of tool to call
            agent_spec: Materialized agent spec
            call_counts: Current call counts per tool
            
        Raises:
            SafetyViolation: If tool access violates policy
        """
        # Find tool in agent spec
        tool_spec = None
        for t in agent_spec.get("tools", []):
            if t["tool_id"] == tool_id:
                tool_spec = t
                break
        
        if not tool_spec:
            raise SafetyViolation(
                f"Tool {tool_id} is not allowed for this agent. "
                f"Allowed tools: {[t['tool_id'] for t in agent_spec.get('tools', [])]}"
            )
        
        # Check max_calls limit
        max_calls = tool_spec.get("max_calls")
        if max_calls is not None:
            current_calls = call_counts.get(tool_id, 0)
            if current_calls >= max_calls:
                raise SafetyViolation(
                    f"Tool {tool_spec['name']} has reached max calls limit: "
                    f"{current_calls}/{max_calls}"
                )


class SchemaValidator:
    """
    Validates data against JSON schemas.
    
    Used for:
    - Tool input validation
    - Tool output validation
    - Agent input validation
    """
    
    @staticmethod
    def validate_against_schema(
        data: Any,
        schema: Dict[str, Any],
        data_name: str = "data"
    ) -> None:
        """
        Validate data against JSON schema.
        
        Args:
            data: Data to validate
            schema: JSON schema
            data_name: Name of data (for error messages)
            
        Raises:
            SafetyViolation: If validation fails
        """
        try:
            validate(instance=data, schema=schema)
        except JSONSchemaValidationError as e:
            raise SafetyViolation(
                f"{data_name} failed schema validation: {e.message}"
            )


class ResourceLimits:
    """
    Enforces resource limits and quotas.
    
    Prevents:
    - Excessive agent runs
    - Resource exhaustion
    - Runaway executions
    """
    
    # Global limits (should be configurable in production)
    MAX_CONCURRENT_AGENT_RUNS = 100
    MAX_CONCURRENT_TOOL_EXECUTIONS = 500
    MAX_AGENT_RUN_DURATION_SECONDS = 3600  # 1 hour
    MAX_TOOL_EXECUTION_DURATION_SECONDS = 1800  # 30 minutes
    
    @staticmethod
    def check_concurrent_runs_limit() -> None:
        """
        Check if concurrent agent runs limit is exceeded.
        
        Raises:
            SafetyViolation: If limit exceeded
        """
        from executions.models import AgentRun
        
        running_count = AgentRun.objects.filter(
            state=AgentRun.STATE_RUNNING
        ).count()
        
        if running_count >= ResourceLimits.MAX_CONCURRENT_AGENT_RUNS:
            raise SafetyViolation(
                f"Concurrent agent runs limit exceeded: {running_count}/"
                f"{ResourceLimits.MAX_CONCURRENT_AGENT_RUNS}"
            )
    
    @staticmethod
    def check_concurrent_tool_executions_limit() -> None:
        """
        Check if concurrent tool executions limit is exceeded.
        
        Raises:
            SafetyViolation: If limit exceeded
        """
        from executions.models import ToolExecution
        
        running_count = ToolExecution.objects.filter(
            state=ToolExecution.STATE_RUNNING
        ).count()
        
        if running_count >= ResourceLimits.MAX_CONCURRENT_TOOL_EXECUTIONS:
            raise SafetyViolation(
                f"Concurrent tool executions limit exceeded: {running_count}/"
                f"{ResourceLimits.MAX_CONCURRENT_TOOL_EXECUTIONS}"
            )


class ImmutabilityGuard:
    """
    Guards against runtime schema mutations.
    
    Once an agent is active, its configuration should not change.
    This ensures reproducibility and debuggability.
    """
    
    @staticmethod
    def check_agent_not_active(agent) -> None:
        """
        Check that agent is not active before modification.
        
        Args:
            agent: Agent instance
            
        Raises:
            SafetyViolation: If agent is active
        """
        if agent.is_active:
            raise SafetyViolation(
                f"Cannot modify active agent {agent.name}. "
                "Deactivate it first."
            )
    
    @staticmethod
    def check_tool_not_in_use(tool) -> None:
        """
        Check that tool is not currently being used.
        
        Args:
            tool: Tool instance
            
        Raises:
            SafetyViolation: If tool is in use
        """
        from executions.models import ToolExecution
        
        active_executions = ToolExecution.objects.filter(
            tool=tool,
            state__in=[
                ToolExecution.STATE_SUBMITTED,
                ToolExecution.STATE_RUNNING
            ]
        ).exists()
        
        if active_executions:
            raise SafetyViolation(
                f"Cannot modify tool {tool.name}:{tool.version}. "
                "It has active executions."
            )


def validate_tool_creation(
    name: str,
    version: str,
    executor: str,
    entrypoint: str,
    schema: Dict[str, Any]
) -> None:
    """
    Validate tool creation parameters.
    
    This is a convenience function that applies all relevant validations.
    
    Args:
        name: Tool name
        version: Tool version
        executor: Executor type
        entrypoint: Tool entrypoint
        schema: Tool schema
        
    Raises:
        SafetyViolation: If validation fails
    """
    # Validate identifiers
    InputValidator.validate_identifier(name, "Tool name")
    InputValidator.validate_identifier(version, "Tool version", allow_dots=True)
    
    # Validate executor
    if executor not in ["python", "docker", "remote"]:
        raise SafetyViolation(
            f"Invalid executor: {executor}. "
            "Must be one of: python, docker, remote"
        )
    
    # Validate entrypoint
    InputValidator.validate_entrypoint(entrypoint, executor)
    
    # Validate schema structure
    if not isinstance(schema, dict):
        raise SafetyViolation("Tool schema must be a JSON object")
    
    # Schema should follow JSON Schema spec
    # Basic check - it should have "type" field
    if "type" not in schema:
        raise SafetyViolation(
            "Tool schema must have 'type' field (JSON Schema format)"
        )


def validate_agent_run_creation(
    agent,
    input_data: Dict[str, Any]
) -> None:
    """
    Validate agent run creation.
    
    Args:
        agent: Agent instance
        input_data: Input data for the run
        
    Raises:
        SafetyViolation: If validation fails
    """
    # Check agent is active
    if not agent.is_active:
        raise SafetyViolation(f"Agent {agent.name} is not active")
    
    # Check agent has materialized spec
    if not agent.materialized_spec:
        raise SafetyViolation(f"Agent {agent.name} has no materialized spec")
    
    # Validate input data size/complexity
    InputValidator.validate_json_size(input_data)
    
    # Check resource limits
    ResourceLimits.check_concurrent_runs_limit()
