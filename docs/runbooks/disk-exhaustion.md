# Runbook: disk exhaustion

## Symptoms
- "No space left on device"; volume usage at 100 %; writes fail.

## Remediation
- Free space (remove spool/temporary files, rotate logs), then fix the cause (spooling without cleanup); restarting the service clears its temporary files.

## Validation
- Volume usage below 70 % and writes succeeding.
