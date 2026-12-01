"""Workers.

Purpose:
    Background processing: a Redis Streams queue for investigations so several can run at once, survive an API
    restart and be retried. Built in Phase 4 (queue) and Phase 9 (investigation worker).
Must not contain:
    Agent reasoning (orchestration/ and agents/ do that).
"""
