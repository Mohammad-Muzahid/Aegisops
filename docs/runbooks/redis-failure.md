# Runbook: Redis / cache failure

## Symptoms
- Services that keep sessions in Redis return 503; logs show "redis connection error", "Connection refused", "Name or service not known".
- Redis-up gauge is 0 for the affected service.

## Diagnosis
1. Confirm whether Redis itself is down or only unreachable from the service (DNS, network, credentials).
2. Check recent configuration changes to the Redis address.

## Remediation
- Restore connectivity (correct address, restart Redis if it is down), then restart dependent services.

## Validation
- Redis reachable, session endpoints 200, error rate below 1 %.
