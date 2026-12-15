# Security

## Defaults

| Area | Default |
|---|---|
| Tools | read-only unless classed otherwise; every tool has a permission class (read_only, analysis, modification, destructive) |
| Changing actions | need an approved approval naming the exact tools; approvals expire (60 min); requester cannot approve; never retried; each approved step runs once, with the arguments shown |
| Planted instructions | outside text that reads like an instruction is withheld from the model, the rest is fenced; strong measurements decide the cause, the model cannot overrule them; the incident carries a warning. A word filter can miss clever wording, so the approval is the last line of defence |
| Dashboard | can call read-only tools only; changing tools refused (403) |
| Access | no sign-in: the API listens on 127.0.0.1 and refuses other host names (DNS rebinding) and requests from other websites. Any program running on the same computer can still call it, including approve: the `X-AegisOps-User` header names who acts, it does not prove it |
| Roles | viewer (read), operator (create, investigate), approver (decide), admin (everything); every role can read, operator and approver are separate (an operator cannot approve) |
| Rate limits | 300 requests/min per caller (Redis) |
| Headers | `Content-Security-Policy: default-src 'none'`, `X-Frame-Options: DENY`, `nosniff`, `no-referrer`, `no-store` |
| Audit | append-only table (database trigger refuses UPDATE/DELETE); tool calls, approvals, executions |
| Secrets | from the environment or a secret manager; masked in logs and audit details; never shown by the dashboard |
| MCP server | projects get tools that only read and analyse; nothing in it can change a system or approve; a project's `.env` cannot widen its access; path sandbox (allowed roots, no traversal, no symlinks, secret files never read), Git refs cannot become options, no shell |
| Simulation | fault injection and remediation tools refuse any controller that is not local |
| Checkpoints | serializer revives AegisOps state types only |

## Production checklist

1. Put a proxy with a login and TLS in front of it: AegisOps has no sign-in of its own. Keep the API on localhost or a
   private network, and set `AEGISOPS_ALLOWED_HOSTS`.
2. Redis configured (rate limits and the job queue).
3. Replace the simulation tools with adapters for your real platform, each with its permission class.

## Reporting

Report a vulnerability privately to the repository owner (see SECURITY.md in the repository root).
