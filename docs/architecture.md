# Architecture

## Layers

```text
User ─► Next.js dashboard ─► FastAPI ─► LangGraph orchestration ─► Supervisor agent
                                                                     ├─ IT Operations
                                                                     ├─ Software Engineering
                                                                     ├─ Security
                                                                     ├─ Database
                                                                     ├─ RCA
                                                                     ├─ Remediation
                                                                     ├─ Validation
                                                                     └─ Reporting
                                                     agents ─► tool gateway ─► AegisOps MCP server
                                                                                ├─ code and repository intelligence
                                                                                ├─ Git / GitHub
                                                                                ├─ security, testing
                                                                                └─ metrics, logs, traces, infrastructure
                                                                     MCP ─► simulated (or real) environment
```

## Rules that keep the layers clean

| Layer | Owns | Never contains |
|---|---|---|
| `api/` | HTTP routes, request and response schemas | business logic, SQL, prompts |
| `services/` | use cases called by the API | FastAPI objects, LLM calls |
| `orchestration/` | LangGraph graph, `IncidentState`, routing, checkpoints | prompts, tool code |
| `agents/<name>/` | one agent: prompt, structured output model, node function | provider-specific API calls, SQL |
| `llm/` | provider abstraction, model routing, token and cost accounting | business rules |
| `tools/` | tool gateway: permissions, approval check, MCP client | tool implementations |
| `mcp/` (separate package) | deterministic capabilities | agent reasoning |
| `database/` | models, migrations, repositories | HTTP or agent logic |

## Deterministic first

Parsing, file discovery, metrics maths, timestamps, severity, dependency extraction and test results are plain
code. The LLM is used for interpreting evidence, root-cause reasoning, planning and natural language. This keeps
results reproducible, fast and cheap.

## State and messages

- `IncidentState` (Pydantic, Phase 5) is the single typed state passed through the graph.
- Agents exchange `AgentMessage` records (sender, recipient, task_id, message_type, payload, evidence, timestamp,
  confidence). Limits: maximum iterations, maximum tool calls, timeouts, cancellation, retry policy.
- PostgreSQL is the system of record; Redis holds caches, queues and rate limits only.

## Ports (local)

| Service | Port |
|---|---|
| API | 8100 |
| Dashboard | 3100 |
| PostgreSQL | 5442 |
| Redis | 6391 |

Ports differ from the defaults so AegisOps runs beside other local projects.

## Phases

1 repository and architecture · 2 FastAPI backend · 3 MCP · 4 database and Redis · 5 LangGraph · 6 specialist
agents · 7 simulated environment · 8 observability · 9 investigation and RCA · 10 dashboard · 11 evaluation ·
12 security and approval · 13 performance · 14 CI/CD and documentation.
