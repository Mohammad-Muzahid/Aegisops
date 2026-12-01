# Runbook: memory leak

## Symptoms
- Resident memory grows steadily per request without levelling off; eventually "MemoryError" / OOM kills.

## Diagnosis
1. Check the memory trend over 10–30 minutes, not a single value.
2. Correlate the start of growth with deployments or configuration changes.

## Remediation
- Immediate relief: restart the service (memory returns to baseline; the leak continues).
- Fix: release retained buffers/caches (code fix) or roll back the release that introduced it.

## Validation
- Memory flat (trend near zero) for 30 minutes after the fix.
