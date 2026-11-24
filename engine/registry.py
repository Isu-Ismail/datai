"""
datai In-Memory Tool Registry.

Provides a unified, strictly typed tool dispatcher allowing UI components
and pipeline scripts to invoke engine functions with arguments and defaults
without external API servers or network overhead.
"""

from dataclasses import dataclass, field
from inspect import signature, Parameter
from typing import Any, Callable, Dict, List, Optional


class RegistryError(Exception):
    """Base exception for all tool registry operations."""
    pass


class ToolNotFoundError(RegistryError):
    """Raised when a requested tool is not registered."""
    pass


class ToolExecutionError(RegistryError):
    """Raised when a tool encounters an unhandled runtime error during execution."""
    pass


@dataclass(frozen=True)
class ToolDefinition:
    """Represents a registered engine tool."""
    name: str
    func: Callable[..., Any]
    description: str = ""
    parameters: Dict[str, Any] = field(default_factory=dict)
    defaults: Dict[str, Any] = field(default_factory=dict)


class ToolRegistry:
    """In-memory dispatcher and registry for engine capabilities."""

    def __init__(self) -> None:
        self._tools: Dict[str, ToolDefinition] = {}

    def register(
        self,
        name: Optional[str] = None,
        description: Optional[str] = None,
    ) -> Callable[[Callable[..., Any]], Callable[..., Any]]:
        """Decorator to register a callable as a named engine tool."""
        def decorator(func: Callable[..., Any]) -> Callable[..., Any]:
            tool_name = name or func.__name__
            tool_desc = description or (func.__doc__ or "").strip()
            self.add_tool(tool_name, func, description=tool_desc)
            return func
        return decorator

    def add_tool(
        self,
        name: str,
        func: Callable[..., Any],
        description: str = "",
    ) -> ToolDefinition:
        """Directly register a function into the registry."""
        if not callable(func):
            raise TypeError(f"Tool target '{name}' must be a callable.")

        # Inspect parameters and default values
        sig = signature(func)
        params: Dict[str, str] = {}
        defaults: Dict[str, Any] = {}

        for param_name, param in sig.parameters.items():
            params[param_name] = str(param.annotation) if param.annotation != Parameter.empty else "Any"
            if param.default != Parameter.empty:
                defaults[param_name] = param.default

        tool_def = ToolDefinition(
            name=name,
            func=func,
            description=description,
            parameters=params,
            defaults=defaults,
        )
        self._tools[name] = tool_def
        return tool_def

    def get_tool(self, name: str) -> ToolDefinition:
        """Retrieve the definition of a registered tool."""
        if name not in self._tools:
            raise ToolNotFoundError(
                f"Tool '{name}' is not registered. Available tools: {list(self._tools.keys())}"
            )
        return self._tools[name]

    def has_tool(self, name: str) -> bool:
        """Check if a tool exists in the registry."""
        return name in self._tools

    def execute(self, name: str, *args: Any, **kwargs: Any) -> Any:
        """Execute a tool by name with arguments and default fallback."""
        tool = self.get_tool(name)
        try:
            return tool.func(*args, **kwargs)
        except Exception as exc:
            raise ToolExecutionError(
                f"Failed to execute tool '{name}': {str(exc)}"
            ) from exc

    def list_tools(self) -> List[Dict[str, Any]]:
        """List metadata for all currently registered tools."""
        return [
            {
                "name": tool.name,
                "description": tool.description,
                "parameters": tool.parameters,
                "defaults": tool.defaults,
            }
            for tool in self._tools.values()
        ]

    def clear(self) -> None:
        """Remove all tools from the registry (primarily for testing)."""
        self._tools.clear()


# Global Singleton Registry Instance
registry = ToolRegistry()
