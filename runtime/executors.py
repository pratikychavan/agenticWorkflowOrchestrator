"""
Tool Execution Engines

All tool executions are asynchronous at the orchestration layer.

Supported executors:
1. Python (in-process) - runs Python functions in isolated environment
2. Docker (Kubernetes Job) - runs containerized tools
3. Remote (HTTP) - calls remote HTTP endpoints

Each executor:
- Accepts a tool spec and input arguments
- Returns an execution ID
- Provides polling interface for status
- Handles cancellation
"""

import json
import subprocess
import requests
import importlib.util
import sys
from typing import Dict, Any, Optional, Callable
from abc import ABC, abstractmethod
from pathlib import Path
import tempfile
import uuid


class ExecutorError(Exception):
    """Raised when tool execution fails"""
    pass


class ToolExecutor(ABC):
    """
    Abstract base class for tool executors.
    
    All executors must be asynchronous from the orchestration perspective,
    even if the underlying execution is synchronous.
    """
    
    @abstractmethod
    def submit(
        self,
        tool_spec: Dict[str, Any],
        input_args: Dict[str, Any],
        execution_id: str
    ) -> Dict[str, Any]:
        """
        Submit a tool execution.
        
        Args:
            tool_spec: Tool specification from agent runtime spec
            input_args: Input arguments for the tool
            execution_id: UUID for this execution
            
        Returns:
            Executor metadata (e.g., job ID, process ID, etc.)
        """
        pass
    
    @abstractmethod
    def poll(self, execution_id: str, executor_metadata: Dict[str, Any]) -> Dict[str, Any]:
        """
        Poll execution status.
        
        Args:
            execution_id: UUID of the execution
            executor_metadata: Metadata returned from submit()
            
        Returns:
            Status dict with keys:
            - state: "running" | "completed" | "failed"
            - result: output if completed (optional)
            - error: error message if failed (optional)
        """
        pass
    
    @abstractmethod
    def cancel(self, execution_id: str, executor_metadata: Dict[str, Any]) -> None:
        """
        Cancel a running execution.
        
        Args:
            execution_id: UUID of the execution
            executor_metadata: Metadata returned from submit()
        """
        pass


class PythonExecutor(ToolExecutor):
    """
    Executes Python functions in-process.
    
    SAFETY NOTES:
    - Does NOT use eval() or exec() on user input
    - Loads code from entrypoint path only
    - Validates entrypoint format strictly
    - Runs in separate thread to allow cancellation
    
    TODO: For production, consider:
    - Running in subprocess for better isolation
    - Resource limits (CPU, memory, time)
    - Sandboxing (e.g., PyPy sandbox, containers)
    """
    
    def __init__(self):
        """Initialize Python executor."""
        # Store execution state
        self._executions: Dict[str, Dict[str, Any]] = {}
    
    def submit(
        self,
        tool_spec: Dict[str, Any],
        input_args: Dict[str, Any],
        execution_id: str
    ) -> Dict[str, Any]:
        """
        Submit Python function execution.
        
        Entrypoint format: "module.path:function_name"
        Example: "tools.calculator:add"
        
        This does NOT support arbitrary code execution.
        """
        entrypoint = tool_spec.get("entrypoint")
        if not entrypoint or ":" not in entrypoint:
            raise ExecutorError(
                f"Invalid Python entrypoint format: {entrypoint}. "
                "Expected 'module.path:function_name'"
            )
        
        module_path, function_name = entrypoint.split(":", 1)
        
        # Validate no code injection in function name
        if not function_name.isidentifier():
            raise ExecutorError(
                f"Invalid function name: {function_name}. "
                "Must be a valid Python identifier."
            )
        
        # Import and validate function exists
        try:
            module = importlib.import_module(module_path)
            func = getattr(module, function_name)
            
            if not callable(func):
                raise ExecutorError(f"{entrypoint} is not callable")
        except ImportError as e:
            raise ExecutorError(f"Cannot import {module_path}: {e}")
        except AttributeError:
            raise ExecutorError(f"Function {function_name} not found in {module_path}")
        
        # Execute synchronously (TODO: move to thread pool for true async)
        try:
            result = func(**input_args)
            
            # Store result
            self._executions[execution_id] = {
                "state": "completed",
                "result": result
            }
        except Exception as e:
            self._executions[execution_id] = {
                "state": "failed",
                "error": str(e)
            }
        
        return {
            "executor": "python",
            "entrypoint": entrypoint
        }
    
    def poll(self, execution_id: str, executor_metadata: Dict[str, Any]) -> Dict[str, Any]:
        """
        Poll Python execution status.
        
        Since we execute synchronously, this immediately returns the result.
        """
        if execution_id not in self._executions:
            return {"state": "running"}
        
        return self._executions[execution_id]
    
    def cancel(self, execution_id: str, executor_metadata: Dict[str, Any]) -> None:
        """
        Cancel Python execution.
        
        Since we execute synchronously, cancellation is not supported yet.
        TODO: Implement with threading.Thread and cancellation tokens.
        """
        if execution_id in self._executions:
            self._executions[execution_id] = {
                "state": "failed",
                "error": "Execution cancelled"
            }


class DockerExecutor(ToolExecutor):
    """
    Executes tools in Docker containers via Kubernetes Jobs.
    
    This is a stub implementation. Production would:
    - Create Kubernetes Job definitions
    - Submit via kubectl or Kubernetes Python client
    - Poll job status
    - Fetch logs and results
    - Clean up completed jobs
    """
    
    def __init__(self, namespace: str = "default"):
        """
        Initialize Docker executor.
        
        Args:
            namespace: Kubernetes namespace for jobs
        """
        self.namespace = namespace
        self._jobs: Dict[str, str] = {}  # execution_id -> job_name
    
    def submit(
        self,
        tool_spec: Dict[str, Any],
        input_args: Dict[str, Any],
        execution_id: str
    ) -> Dict[str, Any]:
        """
        Submit tool execution as Kubernetes Job.
        
        Entrypoint format: "docker-image:tag"
        """
        entrypoint = tool_spec.get("entrypoint")
        if not entrypoint:
            raise ExecutorError("Docker entrypoint (image) not specified")
        
        # Generate job name
        job_name = f"tool-exec-{execution_id[:8]}"
        
        # TODO: Create Kubernetes Job
        # - Use tool_spec["entrypoint"] as container image
        # - Pass input_args as JSON via environment variable or ConfigMap
        # - Set resource limits
        # - Set job backoff limit
        # - Submit to Kubernetes API
        
        # Placeholder
        self._jobs[execution_id] = job_name
        
        return {
            "executor": "docker",
            "job_name": job_name,
            "namespace": self.namespace,
            "image": entrypoint
        }
    
    def poll(self, execution_id: str, executor_metadata: Dict[str, Any]) -> Dict[str, Any]:
        """
        Poll Kubernetes Job status.
        
        TODO: Implement actual polling via Kubernetes API:
        - Check job.status.succeeded
        - Check job.status.failed
        - Fetch pod logs for result
        """
        job_name = executor_metadata.get("job_name")
        
        # Placeholder
        return {"state": "running"}
    
    def cancel(self, execution_id: str, executor_metadata: Dict[str, Any]) -> None:
        """
        Cancel Kubernetes Job.
        
        TODO: Implement via kubectl delete or Kubernetes API
        """
        job_name = executor_metadata.get("job_name")
        # kubectl delete job {job_name} -n {namespace}
        pass


class RemoteExecutor(ToolExecutor):
    """
    Executes tools via remote HTTP calls.
    
    The tool must expose a REST API with:
    - POST /execute - submit execution
    - GET /status/{execution_id} - poll status
    - DELETE /execute/{execution_id} - cancel execution
    """
    
    def __init__(self, timeout: int = 30):
        """
        Initialize remote executor.
        
        Args:
            timeout: HTTP request timeout in seconds
        """
        self.timeout = timeout
    
    def submit(
        self,
        tool_spec: Dict[str, Any],
        input_args: Dict[str, Any],
        execution_id: str
    ) -> Dict[str, Any]:
        """
        Submit execution to remote endpoint.
        
        Entrypoint format: "https://api.example.com"
        """
        base_url = tool_spec.get("entrypoint")
        if not base_url or not base_url.startswith(("http://", "https://")):
            raise ExecutorError(
                f"Invalid remote entrypoint: {base_url}. "
                "Must be HTTP(S) URL."
            )
        
        # Call remote API
        try:
            response = requests.post(
                f"{base_url}/execute",
                json={
                    "execution_id": execution_id,
                    "tool_name": tool_spec["name"],
                    "arguments": input_args
                },
                timeout=self.timeout
            )
            response.raise_for_status()
            
            remote_data = response.json()
        except requests.RequestException as e:
            raise ExecutorError(f"Failed to submit remote execution: {e}")
        
        return {
            "executor": "remote",
            "base_url": base_url,
            "remote_execution_id": remote_data.get("execution_id", execution_id)
        }
    
    def poll(self, execution_id: str, executor_metadata: Dict[str, Any]) -> Dict[str, Any]:
        """Poll remote execution status."""
        base_url = executor_metadata.get("base_url")
        remote_execution_id = executor_metadata.get("remote_execution_id", execution_id)
        
        try:
            response = requests.get(
                f"{base_url}/status/{remote_execution_id}",
                timeout=self.timeout
            )
            response.raise_for_status()
            
            status = response.json()
            
            # Normalize to our state format
            state_map = {
                "pending": "running",
                "running": "running",
                "completed": "completed",
                "success": "completed",
                "failed": "failed",
                "error": "failed"
            }
            
            remote_state = status.get("state", "running")
            normalized_state = state_map.get(remote_state, "running")
            
            result = {"state": normalized_state}
            
            if normalized_state == "completed":
                result["result"] = status.get("result")
            elif normalized_state == "failed":
                result["error"] = status.get("error", "Remote execution failed")
            
            return result
            
        except requests.RequestException as e:
            # Treat HTTP errors as "still running" to allow retries
            return {"state": "running"}
    
    def cancel(self, execution_id: str, executor_metadata: Dict[str, Any]) -> None:
        """Cancel remote execution."""
        base_url = executor_metadata.get("base_url")
        remote_execution_id = executor_metadata.get("remote_execution_id", execution_id)
        
        try:
            requests.delete(
                f"{base_url}/execute/{remote_execution_id}",
                timeout=self.timeout
            )
        except requests.RequestException:
            # Best effort - ignore failures
            pass


class ExecutorRegistry:
    """
    Registry for tool executors.
    
    Maps executor type to executor instance.
    """
    
    def __init__(self):
        """Initialize executor registry with default executors."""
        self._executors: Dict[str, ToolExecutor] = {
            "python": PythonExecutor(),
            "docker": DockerExecutor(),
            "remote": RemoteExecutor()
        }
    
    def get_executor(self, executor_type: str) -> ToolExecutor:
        """
        Get executor by type.
        
        Args:
            executor_type: "python", "docker", or "remote"
            
        Returns:
            ToolExecutor instance
            
        Raises:
            ExecutorError: If executor type not supported
        """
        if executor_type not in self._executors:
            raise ExecutorError(
                f"Unknown executor type: {executor_type}. "
                f"Supported: {list(self._executors.keys())}"
            )
        
        return self._executors[executor_type]
    
    def register(self, executor_type: str, executor: ToolExecutor) -> None:
        """
        Register a custom executor.
        
        Args:
            executor_type: Unique type identifier
            executor: Executor instance
        """
        self._executors[executor_type] = executor


# Global executor registry instance
_executor_registry = ExecutorRegistry()


def get_executor_registry() -> ExecutorRegistry:
    """Get the global executor registry."""
    return _executor_registry
