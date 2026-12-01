# Runbook: failed deployment / bad configuration

## Symptoms
- Errors start right after a deployment; logs show "configuration error", "invalid configuration", "missing setting".

## Diagnosis
1. List deployments in the last two hours with their configuration changes.
2. Compare the error start time with the deployment time.

## Remediation
- Roll back to the previous version and configuration (fastest safe action), then fix the configuration in review.

## Validation
- Error rate back to the pre-deployment baseline within 5 minutes.
