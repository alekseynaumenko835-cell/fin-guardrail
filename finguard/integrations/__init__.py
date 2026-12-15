"""Optional integrations for third-party agent frameworks."""

from .langchain import protect_langchain_tool, protect_langchain_tools

__all__ = ["protect_langchain_tool", "protect_langchain_tools"]
