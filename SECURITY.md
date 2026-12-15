# Security Policy

FinGuard is security-related software. Please report suspected vulnerabilities responsibly.

## Supported versions

Security fixes are generally targeted at the latest published version. Users should upgrade to the latest release and review the documented limitations.

## Reporting a vulnerability

**Please do not disclose exploitable vulnerabilities in a public GitHub issue.**

Use GitHub's private vulnerability reporting feature for this repository (the **Report a vulnerability** option on the Security tab), if available. Include:

- A clear description of the issue and its potential impact.
- A minimal reproduction or proof of concept that does not access real funds or third-party systems.
- The affected FinGuard version, Python version, and relevant configuration.
- Any suggested mitigation, if known.

Please allow maintainers reasonable time to investigate and prepare a fix before public disclosure.

## Security boundary and threat model

FinGuard enforces configured checks when an operation is invoked through a function or tool that has been wrapped by the library. It is an application-level guardrail, **not** a sandbox, reference monitor, or isolation boundary.

In particular:

- A wrapped function does not protect another reference to the original function.
- The LangChain adapter returns a protected copy of a `StructuredTool`; it intentionally does not mutate or revoke the original tool.
- Giving an agent both the protected copy and the original tool leaves an unguarded path.
- A second tool, callback, plugin, direct provider client, or application route that can perform the same financial action may bypass the wrapped path.
- Code with permission to modify the process, replace the guard, or write directly to its SQLite database is outside the protection boundary.
- A local SQLite ledger coordinates processes using the same database file on one host; it is not a multi-host distributed authorization service.

### Integration checklist

Before exposing tools to an agent:

1. Build the complete tool collection that the agent will receive.
2. Replace every financial-action tool with its protected copy.
3. Do not expose original tool objects, original function references, provider clients, or alternate unguarded routes to the agent.
4. Review callbacks and error handlers for side effects that can perform financial actions outside the protected call.
5. Keep provider-side authorization, provider idempotency, transaction limits, and independent reconciliation enabled.
6. Test both the protected invocation path and the application's actual agent dispatch configuration. A unit test of the wrapper alone does not prove that every production route uses it.

The repository includes a regression test that deliberately invokes the original LangChain tool to demonstrate this limitation. That test is intentional: it documents a bypass that the adapter cannot prevent by itself.

## Operational limitations

FinGuard does not independently verify identity, provider authorization, payment settlement, or whether an external operation succeeded. Exceptions and timeouts can leave reservations uncertain; process crashes can leave them pending. Review provider-side transaction records before reconciling such reservations.

Do not use FinGuard as the sole security control for real-money operations. Retain provider-side controls, independent authorization, reconciliation, and human approval where appropriate.
