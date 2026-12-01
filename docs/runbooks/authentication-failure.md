# Runbook: authentication failures

## Symptoms
- Many 401 responses across many clients; logs show "signature verification failed", "invalid token".

## Diagnosis
1. Many clients failing at once points to a key/configuration problem (key rotation not rolled out).
2. One client failing many times points to an attack (see the security anomaly runbook).

## Remediation
- Roll out the current signing key to every service (or revert the rotation).

## Validation
- 401 rate back to baseline.
