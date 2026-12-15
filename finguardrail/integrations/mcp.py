"""Optional integration with the official MCP Python SDK (v2)."""

import inspect
from functools import wraps
from typing import Optional

from .. import FinGuardrail


def protect_mcp_tool(
    guard: FinGuardrail,
    server,
    *,
    name=None,
    title=None,
    description=None,
    annotations=None,
    icons=None,
    meta=None,
    structured_output=None,
):
    """Register a FinGuardrail-protected function as a tool on an MCPServer.

    The returned decorator registers the protected callable with the official
    MCP Python SDK v2 server. The generated MCP input schema includes an
    optional `idempotency_key`, which FinGuardrail consumes before invoking the
    original function.

    Install with: pip install "fin-guardrail[mcp]"

    This protects calls routed through this registered MCP tool. It does not
    protect other references to the original function or alternate routes.
    """
    if not isinstance(guard, FinGuardrail):
        raise TypeError("guard must be a FinGuardrail instance")

    try:
        from mcp.server import MCPServer
    except ImportError as exc:
        raise ImportError(
            "MCP integration requires the MCP Python SDK v2; install "
            "fin-guardrail[mcp] on Python 3.11 or newer"
        ) from exc

    if not isinstance(server, MCPServer):
        raise TypeError("server must be an mcp.server.MCPServer instance")

    def decorator(func):
        if not callable(func):
            raise TypeError("the decorated MCP tool must be callable")

        callable_impl = getattr(func, "__call__", None)
        if (
            inspect.isgeneratorfunction(func)
            or inspect.isasyncgenfunction(func)
            or inspect.isgeneratorfunction(callable_impl)
            or inspect.isasyncgenfunction(callable_impl)
        ):
            raise TypeError("MCP tools must not be generator functions")

        signature = inspect.signature(func)
        parameters = signature.parameters
        missing = {"recipient", "amount"} - set(parameters)
        if missing:
            raise TypeError(
                "MCP financial tools must define named recipient and amount "
                "parameters; missing: %s" % ", ".join(sorted(missing))
            )
        if any(
            parameters[field].kind is inspect.Parameter.POSITIONAL_ONLY
            for field in ("recipient", "amount")
        ):
            raise TypeError(
                "MCP tool recipient and amount parameters must accept keywords"
            )
        if "idempotency_key" in parameters:
            raise ValueError(
                "The tool signature already defines reserved field "
                "'idempotency_key'; remove it from the original function"
            )

        # MCP invokes tools with keyword arguments. Add the key to the public
        # schema, then let FinGuardrail consume it before this bridge calls func.
        key_parameter = inspect.Parameter(
            "idempotency_key",
            kind=inspect.Parameter.KEYWORD_ONLY,
            default=None,
            annotation=Optional[str],
        )
        updated_parameters = list(parameters.values())
        var_keyword_index = next(
            (
                index for index, parameter in enumerate(updated_parameters)
                if parameter.kind is inspect.Parameter.VAR_KEYWORD
            ),
            len(updated_parameters),
        )
        updated_parameters.insert(var_keyword_index, key_parameter)
        mcp_signature = signature.replace(parameters=updated_parameters)

        is_async_callable = (
            inspect.iscoroutinefunction(func)
            or inspect.iscoroutinefunction(callable_impl)
        )
        if is_async_callable:
            @wraps(func)
            async def bridge(*args, **kwargs):
                kwargs.pop("idempotency_key", None)
                return await func(*args, **kwargs)
        else:
            @wraps(func)
            def bridge(*args, **kwargs):
                kwargs.pop("idempotency_key", None)
                return func(*args, **kwargs)

        bridge.__signature__ = mcp_signature
        bridge.__finguardrail_mcp_bridge__ = True
        protected = guard.protect(bridge)

        return server.tool(
            name=name,
            title=title,
            description=description,
            annotations=annotations,
            icons=icons,
            meta=meta,
            structured_output=structured_output,
        )(protected)

    return decorator


__all__ = ["protect_mcp_tool"]
