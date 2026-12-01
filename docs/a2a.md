# Agent-to-agent messages

`a2a/messages.py`. Each message: `sender`, `recipient`, `task_id`, `message_type` (task, finding,
request_info, result, error, cancel), `payload`, `evidence` (ids), `timestamp`, `confidence`.

```text
Supervisor ──task──► IT Ops / Database / Software / Security
Specialist ──finding──► Supervisor
RCA ──result──► Supervisor
```

The bus refuses unknown agents, caps messages per investigation (200), stops ping-pong loops (the same
sender → recipient → type more than 6 times) and refuses everything after a cancel. Messages are stored in
`agent_messages` with the investigation.

Workflow limits (`orchestration/guardrails.py`): rounds (default 2), tool calls (60), wall-clock time
(600 s), per-agent timeout (180 s), confidence threshold (0.7). A failed or slow agent is recorded as an
observation and the investigation continues with the others. Changing actions are never retried.
