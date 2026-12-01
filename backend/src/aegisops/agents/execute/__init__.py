"""Execution Agent.

Purpose:
    Runs the approved remediation steps through the tool gateway, which re-checks the approval for every
    changing tool. Stops at the first failure and never retries a changing action automatically.
Must not contain:
    Any step that was not in the approved plan.
"""
