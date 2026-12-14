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

## Scope and important limitations

FinGuard 0.2.0 keeps budget, velocity, and idempotency state in process memory. It does not provide distributed atomicity, durable audit storage, identity verification, payment-provider authorization, or transaction settlement. These limitations are documented and should be considered when assessing an integration.

Do not use FinGuard as the sole security control for real-money operations. Retain provider-side controls, independent authorization, reconciliation, and human approval where appropriate.
