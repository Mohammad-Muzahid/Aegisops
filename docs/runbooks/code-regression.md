# Runbook: code regression

## Symptoms
- A new release raises errors for some requests; logs show exceptions such as "ValueError" or "TypeError"; tests touching the changed code fail.

## Diagnosis
1. Identify the release and the commits it contains; run the tests affected by the changed files.
2. Use impact analysis on the changed functions to find affected endpoints.

## Remediation
- Roll back the release; fix forward with a test that reproduces the failure.

## Validation
- Affected tests pass; error rate back to baseline.
