# Runbook: database connection pool exhaustion

## Symptoms
- HTTP 500/503 from services that use the database; p95 latency rises to the pool acquire timeout.
- Logs: "connection pool exhausted", "QueuePool limit … reached", "too many connections", "remaining connection slots are reserved".
- Application pool gauge at its maximum; requests waiting for a connection.
- Database shows many sessions "idle in transaction".

## Likely causes
- Code that opens a transaction and does slow work (network calls, sleeps) before committing.
- A pool that is too small for the traffic after a traffic increase.
- Connection leak: connections not returned on an error path.

## Diagnosis
1. Compare pool in use with pool size per service.
2. Count database sessions by state; "idle in transaction" sessions point to held transactions.
3. Check recent deployments for changes to transaction handling.

## Remediation
- Immediate: restart the affected service to release held connections (risk: brief error spike).
- Fix: release transactions promptly (the root cause); only then consider raising the pool size.
- Do not raise database max_connections as a first step: it hides the leak and loads the database.

## Validation
- Error rate below 1 % and pool usage below 80 % for 10 minutes.
