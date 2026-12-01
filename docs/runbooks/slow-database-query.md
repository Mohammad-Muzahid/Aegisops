# Runbook: slow database queries / high API latency

## Symptoms
- p95 latency above 1 s with a normal error rate; traces show most time in database spans.
- Logs: "slow query", "statement timeout", "canceling statement due to statement timeout".

## Likely causes
- A missing index after a schema or query change; a sequential scan on a growing table.
- Lock contention from a long transaction.

## Diagnosis
1. Find the slowest spans in traces; confirm the database span dominates.
2. List active queries running longer than 1 s and lock waits.

## Remediation
- Add the missing index (or revert the query change). Changing schema in production needs approval.
- Kill a blocking session only with approval and only after identifying it.

## Validation
- p95 below 500 ms and no queries above 1 s for 10 minutes.
