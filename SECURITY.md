# Security

- Report a vulnerability privately to the repository owner; do not open a public issue.
- Defaults: read-only tools, human approval for risky actions, no unrestricted shell, fault injection limited to
  the local simulated environment.
- Secrets come from the environment or a secret manager; never from code, logs or the dashboard.
