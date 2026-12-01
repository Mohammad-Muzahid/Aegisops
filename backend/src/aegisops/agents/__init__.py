"""Agents.

Purpose:
    One sub-package per agent. Each agent reads IncidentState, calls tools through the tool
    gateway and returns structured findings.

Must not contain:
    Provider-specific LLM calls (use aegisops.llm), HTTP handlers, direct database access.

Built in: Phase 6. See docs/development.md for how to change it.
"""
