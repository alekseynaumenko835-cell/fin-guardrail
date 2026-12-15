"""Optional LangChain adapters for FinGuard."""

from typing import Optional

from pydantic import BaseModel, create_model

from .. import FinGuard


def protect_langchain_tool(guard: FinGuard, tool):
    """Return a protected copy of a LangChain StructuredTool.

    The tool must expose named recipient and amount arguments. The returned
    tool also accepts an optional idempotency_key, consumed by FinGuard before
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

    if not isinstance(guard, FinGuard):
        raise TypeError("guard must be a FinGuard instance")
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
        "%sWithFinGuardIdempotencyKey" % schema.__name__,
        __base__=schema,
        idempotency_key=(Optional[str], None),
    )

    original_func = getattr(tool, "func", None)
    original_coroutine = getattr(tool, "coroutine", None)
    if original_func is None and original_coroutine is None:
        raise TypeError("tool must define a synchronous func or async coroutine")

    protected_func = guard.protect(original_func) if original_func else None
    protected_coroutine = (
        guard.protect(original_coroutine) if original_coroutine else None
    )

    return StructuredTool.from_function(
        func=protected_func,
        coroutine=protected_coroutine,
        name=tool.name,
        description=tool.description,
        return_direct=tool.return_direct,
        args_schema=protected_schema,
        infer_schema=False,
        response_format=getattr(tool, "response_format", "content"),
        metadata=getattr(tool, "metadata", None),
        tags=getattr(tool, "tags", None),
    )


__all__ = ["protect_langchain_tool"]
