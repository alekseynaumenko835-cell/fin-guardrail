"""Optional LangChain adapters for FinGuardrail."""

from typing import Optional

from pydantic import BaseModel, create_model

from .. import FinGuardrail


def protect_langchain_tool(guard: FinGuardrail, tool):
    """Return a protected copy of a LangChain StructuredTool.

    The tool must expose named recipient and amount arguments. The returned
    tool also accepts an optional idempotency_key, consumed by FinGuardrail before
    the original function is called.

    Install with: pip install "fin-guardrail[langchain]"
    """
    try:
        from langchain_core.tools import StructuredTool
    except ImportError as exc:
        raise ImportError(
            "LangChain integration requires langchain-core; install "
            "fin-guardrail[langchain]"
        ) from exc

    if not isinstance(guard, FinGuardrail):
        raise TypeError("guard must be a FinGuardrail instance")
    if not isinstance(tool, StructuredTool):
        raise TypeError(
            "tool must be a langchain_core.tools.StructuredTool; "
            "convert function tools with StructuredTool.from_function first"
        )

    schema = tool.args_schema
    if not isinstance(schema, type) or not issubclass(schema, BaseModel):
        raise TypeError("tool.args_schema must be a Pydantic BaseModel class")

    fields = getattr(schema, "model_fields", {})
    missing_fields = {"recipient", "amount"} - set(fields)
    if missing_fields:
        raise TypeError(
            "tool.args_schema must define named recipient and amount fields; "
            "missing: %s" % ", ".join(sorted(missing_fields))
        )

    if "idempotency_key" in fields:
        raise ValueError(
            "The tool schema already defines reserved field 'idempotency_key'; "
            "remove it from the original function schema"
        )

    protected_schema = create_model(
        "%sWithFinGuardrailIdempotencyKey" % schema.__name__,
        __base__=schema,
        idempotency_key=(Optional[str], None),
    )

    original_func = getattr(tool, "func", None)
    original_coroutine = getattr(tool, "coroutine", None)
    if original_func is None and original_coroutine is None:
        raise TypeError("tool must define a synchronous func or async coroutine")

    protected_func = (
        guard.protect(original_func) if original_func is not None else None
    )
    protected_coroutine = (
        guard.protect(original_coroutine)
        if original_coroutine is not None
        else None
    )

    # Copy the existing tool rather than reconstructing it. This preserves
    # LangChain configuration such as callbacks, error handlers, tags,
    # metadata, response format, and future model fields.
    return tool.model_copy(update={
        "func": protected_func,
        "coroutine": protected_coroutine,
        "args_schema": protected_schema,
    })




def protect_langchain_tools(guard: FinGuardrail, tools):
    """Return protected copies of a collection of LangChain StructuredTools.

    Pass the returned collection to the agent, not the original collection.
    This convenience helper does not revoke other references to original tools.
    """
    try:
        original_tools = list(tools)
    except TypeError as exc:
        raise TypeError(
            "tools must be an iterable of StructuredTool instances"
        ) from exc

    if not isinstance(guard, FinGuardrail):
        raise TypeError("guard must be a FinGuardrail instance")

    names = [getattr(tool, "name", None) for tool in original_tools]
    if any(not isinstance(name, str) or not name for name in names):
        raise TypeError("every tool must have a non-empty name")
    if len(set(names)) != len(names):
        raise ValueError("tool names must be unique")

    return [protect_langchain_tool(guard, tool) for tool in original_tools]


__all__ = ["protect_langchain_tool", "protect_langchain_tools"]
