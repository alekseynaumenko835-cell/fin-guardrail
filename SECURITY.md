# Security Policy

FinGuardrail is security-related software. Please report suspected vulnerabilities responsibly.

## Supported versions

Security fixes are generally targeted at the latest published version. Users should upgrade to the latest release and review the documented limitations.

## Reporting a vulnerability

**Please do not disclose exploitable vulnerabilities in a public GitHub issue.**

Use GitHub's private vulnerability reporting feature for this repository (the **Report a vulnerability** option on the Security tab), if available. Include:

- A clear description of the issue and its potential impact.
- A minimal reproduction or proof of concept that does not access real funds or third-party systems.
- The affected FinGuardrail version, Python version, and relevant configuration.
- Any suggested mitigation, if known.

Please allow maintainers reasonable time to investigate and prepare a fix before public disclosure.

## Security boundary and threat model

FinGuardrail enforces configured checks when an operation is invoked through a function or tool that has been wrapped by the library. It is an application-level guardrail, **not** a sandbox, reference monitor, or isolation boundary.

In particular:

- A wrapped function does not protect another reference to the original function.
- The LangChain adapter returns a protected copy of a `StructuredTool`; it intentionally does not mutate or revoke the original tool.
- The MCP adapter registers a protected callable with the official MCP SDK v2 `MCPServer` tool registry. It protects calls routed through that registered tool, but it does not intercept other routes or revoke references to the original function.
- Giving an agent both the protected copy and the original tool leaves an unguarded path.
- A second tool, callback, plugin, direct provider client, or application route that can perform the same financial action may bypass the wrapped path.
- Code with permission to modify the process, replace the guard, or write directly to its SQLite database is outside the protection boundary.
- A local SQLite ledger coordinates processes using the same database file on one host; it is not a multi-host distributed authorization service.

### Integration checklist

Before exposing tools to an agent:

1. Identify every financial-action tool and every route that can reach the provider.
2. For LangChain, give the agent only the protected copies returned by the adapter.
3. For MCP, register financial functions with `protect_mcp_tool` on the server that handles the agent's `tools/call` requests.
4. Do not expose original function references, provider clients, or alternate unguarded routes to the agent.
5. Review callbacks and error handlers for side effects that can perform financial actions outside the protected call.
6. Keep provider-side authorization, provider idempotency, transaction limits, and independent reconciliation enabled.
7. Test both the protected invocation path and the application's actual agent dispatch configuration. A unit test of the wrapper alone does not prove that every production route uses it.

The repository includes a regression test that deliberately invokes the original LangChain tool to demonstrate this limitation. That test is intentional: it documents a bypass that the adapter cannot prevent by itself. The MCP integration tests call the registered tool through the SDK server's `call_tool` dispatch method; they do not claim to intercept arbitrary handlers or alternate routes.

## Operational limitations

FinGuardrail does not independently verify identity, provider authorization, payment settlement, or whether an external operation succeeded. Exceptions and timeouts can leave reservations uncertain; process crashes can leave them pending. Review provider-side transaction records before reconciling such reservations.

A protected function must await the provider operation and return only after that operation has reached the outcome the application intends to record. Do not launch a payment in a detached/background task and then return from the protected function: FinGuardrail commits the reservation when the wrapper returns and cannot track side effects that continue afterward. If background execution is needed, use a separate durable job workflow with its own reservation, provider idempotency key, and reconciliation process.

Do not use FinGuardrail as the sole security control for real-money operations. Retain provider-side controls, independent authorization, reconciliation, and human approval where appropriate.
