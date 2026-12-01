# Security

## Defaults

| Area | Default |
|---|---|
| Tools | read-only unless classed otherwise; every tool has a permission class (read_only, analysis, modification, destructive) |
| Changing actions | need an approved approval naming the exact tools; approvals expire (60 min); requester cannot approve; never retried |
| Dashboard | can call read-only tools only; changing tools refused (403) |
| Identity | signed bearer tokens (JWT HS256, 8 h); development identity headers refused in production |
| Passwords | Argon2id hashes, 12+ characters, same answer for unknown user and wrong password |
| Roles | viewer (read), operator (create, investigate), approver (decide), admin (everything, users); every role can read, operator and approver are separate (an operator cannot approve) |
| Rate limits | 300 requests/min per caller, 10 sign-ins/min per address (Redis) |
| Headers | `Content-Security-Policy: default-src 'none'`, `X-Frame-Options: DENY`, `nosniff`, `no-referrer`, `no-store` |
| Audit | append-only table (database trigger refuses UPDATE/DELETE); sign-ins, tool calls, approvals, executions |
| Secrets | from the environment or a secret manager; masked in logs and audit details; never shown by the dashboard |
| MCP server | path sandbox (allowed roots, no traversal, no symlinks, secret files never read), Git refs cannot become options, no shell |
| Simulation | fault injection and remediation tools refuse any controller that is not local |
| Checkpoints | serializer revives AegisOps state types only |

## Production checklist

1. `AEGISOPS_ENVIRONMENT=production` (the app refuses to start without a 32+ character `AEGISOPS_AUTH_SECRET`).
2. `AEGISOPS_ALLOW_DEV_IDENTITY=false`.
3. Redis configured (rate limits and the job queue).
4. TLS terminated by a reverse proxy; API bound to localhost or a private network.
5. Accounts created with `make seed`; change generated passwords.
6. Replace the simulation tools with adapters for your real platform, each with its permission class.

## Reporting

Report a vulnerability privately to the repository owner (see SECURITY.md in the repository root).
