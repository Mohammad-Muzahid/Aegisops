# Runbook: security anomaly (brute force / suspicious traffic)

## Symptoms
- Many failed logins from one address; one client sending a large share of traffic.

## Diagnosis
1. Rank addresses by failed authentications; check whether any login from that address succeeded.

## Remediation
- Block the address at the edge (requires approval), reset credentials of targeted accounts if any login succeeded.
- Never disable authentication or logging to stop the noise.

## Validation
- Failed logins from the address drop to zero; no successful logins from it.
