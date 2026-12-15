"""Optional integrations for third-party agent frameworks."""

from .langchain import protect_langchain_tool, protect_langchain_tools
from .mcp import protect_mcp_tool

__all__ = [
    "protect_langchain_tool",
    "protect_langchain_tools",
    "protect_mcp_tool",
]
