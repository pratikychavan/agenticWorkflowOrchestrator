"""
Sample tools for testing the platform.

These are simple Python functions that can be called by agents.
"""


def add(a: float, b: float) -> dict:
    """
    Add two numbers.
    
    Args:
        a: First number
        b: Second number
        
    Returns:
        Dictionary with result
    """
    return {
        "operation": "add",
        "result": a + b,
        "inputs": {"a": a, "b": b}
    }


def multiply(a: float, b: float) -> dict:
    """
    Multiply two numbers.
    
    Args:
        a: First number
        b: Second number
        
    Returns:
        Dictionary with result
    """
    return {
        "operation": "multiply",
        "result": a * b,
        "inputs": {"a": a, "b": b}
    }


def echo(message: str) -> dict:
    """
    Echo a message back.
    
    Args:
        message: Message to echo
        
    Returns:
        Dictionary with echoed message
    """
    return {
        "operation": "echo",
        "message": message,
        "length": len(message)
    }


def greet(name: str) -> dict:
    """
    Greet someone.
    
    Args:
        name: Name to greet
        
    Returns:
        Dictionary with greeting
    """
    return {
        "operation": "greet",
        "greeting": f"Hello, {name}!"
    }
