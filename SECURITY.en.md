# Security Policy

[简体中文](./SECURITY.md) · **English**

The **Verdor Plugin Marketplace (`VerdorPlugins`)** adheres to **Default-Deny**, **zero-trust sandboxing**, and **least-privilege permission declaration** baselines, preventing malicious plugins from stealing `~/.verdor/daemon/auth.json` or model API keys, or abusing the host for SSRF attacks.

## Marketplace Security Baseline

1. **Reserved Prefix Isolation**: `verdor-*`, `core-*`, `builtin-*`, and `system-*` are reserved exclusively for official built-in catalog entries (`channel: "builtin"`). No community plugin or third-party listing may claim these prefixes.
2. **No Native `.so` & No Privileged Host Escalation**: Go `.so` plugins, client-distributed `.wasm` payloads, bypassing `manifest.json` permission allowlists, and third-party declarations of internal host shared browser (CDP) capabilities are strictly forbidden.
3. **Controlled Credential & Network Proxying**: Plugins requiring network or secret access must explicitly declare `host.http@v1` + `network:<host>` or `host.secret@v1` + `secret:<key>`, verified and proxied centrally by `VerdorDaemon`.
4. **Verifiable Supply Chain**: Registered external community plugins must provide a public source repository, version, and SHA-256 checksum; obfuscated binaries or closed-source black boxes without public source are rejected from `community/`.
5. **UI Theme & Sandbox Boundaries**: `ui.iframe@v1` static views execute inside `<iframe sandbox="allow-scripts">` and must not load external tracking scripts or forcefully override host global themes.

## Responsible Disclosure of Vulnerabilities or Malicious Plugins

If you discover malicious code, permission bypasses, SSRF, path traversal, XSS, or supply-chain poisoning risks in any plugin listed in this repository, **please do not disclose exploit details in a public Issue**.

Please contact us privately through either channel:

1. **GitHub Security Advisories (Recommended)**: Open a private report at the [VerdorPlugins Security Advisories page](https://github.com/VerdorAI/VerdorPlugins/security/advisories/new);
2. **Security Response Email**: Send details to <gm@x-lf.cn> (preferably with `[VerdorPlugins Security]` in the subject line).

We will acknowledge receipt within **72 hours**; once verified, high-risk plugins will be delisted or marked `yanked` alongside a synchronized security advisory.
