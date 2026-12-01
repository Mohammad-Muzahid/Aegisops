# Runbook: dependency timeout

## Symptoms
- Gateway errors "upstream … timeout"; traces show most time in one downstream service.

## Remediation
- Restore the slow dependency; meanwhile shorten timeouts and degrade gracefully (send receipts later).

## Validation
- No upstream timeouts; p95 back to baseline.
