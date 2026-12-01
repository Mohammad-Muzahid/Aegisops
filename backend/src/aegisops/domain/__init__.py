"""Domain.

Purpose:
    The typed vocabulary of AegisOps: incidents, events, approvals, audit entries, actors and their enums.
    Every layer speaks these models; the API exposes them, services change them, storage saves them.
Must not contain:
    I/O, FastAPI, SQL or LLM code.
How to modify:
    Add a field with a default so stored records stay valid; update the matching database model in Phase 4.
"""
