# App Management Agentic AI

**Autonomous incident resolution powered by AutoGen, GPT-4o/GPT-5, and a human-in-the-loop approval layer.**

---

## The Problem

Modern application environments generate a constant stream of operational incidents — misconfigured services, degraded health metrics, failed deployments, error spikes, stale dependency checks. The teams responsible for resolving these incidents face three compounding challenges:

**Volume.** Incidents arrive faster than teams can triage them. P1s get attention. P2s and P3s sit in queues, quietly becoming P1s.

**Context switching.** Investigating an incident means jumping between dashboards, log viewers, config management tools, deployment pipelines, and ticketing systems. By the time an engineer has gathered enough context to understand the root cause, significant time has already been lost.

**Inconsistency.** Different engineers apply different runbooks with different levels of thoroughness. The same error spike gets resolved six different ways depending on who picks it up. Institutional knowledge lives in people's heads, not in systems.

**Audit gaps.** Configuration changes made under pressure during incidents are often undocumented. Who changed what, when, and why becomes a forensics exercise after the fact rather than a guaranteed record.

The result is slow mean-time-to-resolution, alert fatigue, and a growing gap between the rate at which incidents occur and the rate at which they can be addressed.

---

## What This System Solves

This system replaces the manual triage-investigate-resolve-document cycle with an autonomous agentic pipeline. When an incident is raised, a team of AI agents investigates the affected application's health data, identifies the root cause, proposes or executes a resolution, and closes the ticket — all without requiring an engineer to open a single dashboard.

For changes that carry risk (config updates, deployment rollbacks, status changes), the pipeline pauses and presents the proposed change to a human operator for explicit approval before anything is written to the database. Every approved change is logged to an immutable audit trail with the operator's name attached.

The system does not replace engineers. It removes the low-value, repetitive investigation work so engineers can focus on the incidents that genuinely require human judgment.

---

## Core Design Principles

**Agentic reasoning, not hardcoded logic.**
The agents decide what to investigate and what action to take based on the live incident context and a resolution playbook loaded at runtime. There are no if-else chains, no fixed decision trees. Adding a new incident type means adding a new playbook entry — no code changes.

**Human-in-the-loop for all writes that matter.**
Any operation that changes application configuration, deployment state, or service status is gated behind an explicit human approval step. The operator sees the current value, the proposed value, the reason, and the exact SQL that will execute. Nothing writes silently.

**Full auditability by default.**
Every approved change produces an audit log entry with old value, new value, who performed the action, and who approved it. This is not optional — it is built into the execution path.

**No PII, no financial data, no sensitive exposure.**
The database contains only application operational data — configs, metrics, error patterns, deployment records, dependency maps. Nothing that creates compliance risk or raises data governance questions.

---

## How It Works

### The Data Layer

A SQLite database with eight tables mimicking a real operations environment:

| Table | What It Holds |
|---|---|
| `incidents` | ServiceNow-style tickets — the source of every pipeline run |
| `applications` | App registry / CMDB — every service the system manages |
| `app_configs` | Key-value configuration per application |
| `app_metrics` | Health and performance snapshots (CPU, memory, error rate, response time) |
| `error_logs` | Error patterns — codes, messages, occurrence counts (no stack traces, no PII) |
| `deployments` | Release history — version, status, rollback availability |
| `service_dependencies` | Dependency map between services, typed as hard or soft |
| `audit_logs` | Immutable record of every change — old value, new value, performed by, approved by |

### The Intelligence Layer

A metadata file holding 14 resolution playbooks — one per incident type. Each playbook defines:
- What tables to query during investigation
- What to look for and how to interpret it
- What resolution action to take
- Whether human approval is required
- Safe default values for configuration keys
- How to escalate if the resolution path is unclear

The relevant playbook is loaded at the start of each pipeline run and injected into the Orchestrator agent's context. The LLM reads the playbook and the live incident and reasons about which tools to call — this is what makes the system agentic rather than scripted.

### The Agent Layer

Four AutoGen agents collaborate in a managed group chat:

**Orchestrator** — reads the incident and playbook, delegates investigation to the SQL Agent, delegates resolution to the Resolver, monitors progress, and signals completion when the ticket is closed. Does not call tools itself.

**SQL Agent** — runs all database investigation queries. Read-only — it cannot write anything. Returns plain-English summaries of findings after each query so the rest of the group can reason about them without parsing raw JSON.

**Resolver Agent** — interprets findings and executes resolution. For auto-safe operations it acts directly. For write operations it generates a structured proposal and signals for human approval. After approval it executes the change and writes the audit log.

**VMOne Agent** — closes the ticket. Writes resolution notes documenting the root cause, actions taken, and approval status. Updates the incident to resolved or escalated.

A fifth participant, **ToolExecutor** (a UserProxyAgent), handles all actual tool execution. Agents request tools by name with arguments; the proxy executes the function against SQLite and returns the result. This separation ensures agents reason while the proxy acts.

### The Human-in-the-Loop Layer

When the Resolver generates a proposal for an operation requiring approval, it outputs a structured signal that the pipeline intercepts. The approval handler displays the proposal on the console:

```

  HUMAN APPROVAL REQUIRED

  Action:       Update Configuration
  App ID:       1
  Config Key:   retry_limit
  Current:      0
  Proposed:     3
  Reason:       retry_limit=0 means the app will not retry on
                transient failures. Safe default is 3.

  SQL to execute:
    UPDATE app_configs SET config_value='3' WHERE config_id=3

  ➤ Approve this change? (yes/no):
```

If approved, the operator enters their name, the change executes, and an audit log entry is written with their identity attached. If rejected, the incident is marked escalated with the rejection reason documented.

---

## Incident Types Covered

| Category | Incident Type | Auto or Human |
|---|---|---|
| Metrics | High resource usage (CPU, memory, error rate) | Auto — investigation only |
| Metrics | Metric threshold breach | Auto |
| Config | Config value wrong or zero | Human approval |
| Config | Risky config change (e.g. circuit breaker disabled) | Human approval |
| Config | Config drift between environments | Human approval |
| Availability | Service down after failed deployment | Human approval (rollback) |
| Availability | Service degraded | Auto — root cause documentation |
| Deployment | Deployment stuck in progress | Human approval |
| Deployment | Deployment failed | Human approval (rollback) |
| Dependency | Hard or soft dependency degraded | Auto |
| Dependency | Stale dependency health check | Auto |
| Error Logs | Error code spiking in frequency | Auto |
| Error Logs | Previously resolved error recurring | Human approval |
| Audit | Config change with no audit trail entry | Auto |

---

## Project Structure

```
app_management_agent/
│
├── database/
│   └── setup_db.py  # Creates all 8 tables and seeds realistic data
│
├── metadata/
│   └── incident_metadata.py  # 14 resolution playbooks — one per incident type
│
├── tools/
│   └── sql_tools.py  # 18 tool functions:
│                     # 11 read (SELECT only, no approval)
│                     # 3 proposal (builds change proposal, no DB write)
│                     # 4 execution (writes DB post-approval)
│
├── agents/
│   └── agents.py  # All 4 AutoGen agents + IncidentPipeline class
│                  # Includes AWAITING_HUMAN_APPROVAL interception
│
├── human_loop/
│   └── approval_handler.py      # CLI approval prompt with operator name capture
│
├── main.py                      # Entry point — CLI flags and interactive menu
└── requirements.txt
```

---

## Setup

### Prerequisites

- Python 3.10 or higher
- An OpenAI API key with access to GPT-4o (or GPT-5 when available)

### Install

```bash
pip install -r requirements.txt
```

### Configure

```bash
export OPENAI_API_KEY=your-openai-api-key-here
```

To use GPT-5 when it becomes available on your key, open `agents/agents.py` and change the model string in `get_llm_config()` from `"gpt-4o"` to `"gpt-5"`. No other changes are required — the agents, tools, and pipeline are model-agnostic.

### Initialise the Database

```bash
python main.py --setup
```

This creates the SQLite database at `database/app_management.db` and seeds it with:
- 8 applications across prod, staging, and dev environments
- 12 app config key-value pairs (several intentionally misconfigured to trigger incidents)
- 13 metric snapshots (several in warning or critical state)
- 6 error log entries (several actively spiking)
- 8 deployment records (one failed, one stuck in progress)
- 6 service dependency records (several degraded)
- 8 open incidents covering every major incident category

---

## Running

### Interactive menu

```bash
python main.py
```

Presents a numbered menu: list incidents, run a specific incident, run all P1s, run all open incidents, or reset the database.

### List open incidents

```bash
python main.py --list
```

Prints a table of all open incidents with ID, priority, type, and title.

### Run a specific incident

```bash
python main.py --inc INC0001
```

Runs the full agent pipeline for the specified incident ID.

### Run all P1 incidents

```bash
python main.py --priority P1
```

Processes all open P1 incidents in order, with a continue prompt between each.

### Run all open incidents

```bash
python main.py --all
```

Processes all open incidents in priority order.

### Reset the database

```bash
python main.py --setup
```

Drops and recreates the database with fresh seeded data. Use this to reset after a full run.

---

## Observing the Output

### Console (real-time)

The console shows the live agent group chat as it unfolds. Every agent message is prefixed by agent name. Every tool call shows the function name and arguments. Every tool result shows the JSON response. The approval prompt appears inline when a write operation requires authorisation. The final pipeline summary prints the incident status, resolved timestamp, and full resolution notes.

### Database (post-run)

After a pipeline run, query the database directly to inspect what the agents did:

```sql
-- All resolved incidents with resolution notes
SELECT inc_id, status, resolution_notes, resolved_at
FROM incidents
WHERE status != 'open';

-- Full audit trail for a specific incident
SELECT *
FROM audit_logs
WHERE inc_id = 'INC0002'
ORDER BY performed_at;

-- All config changes made by agents
SELECT al.inc_id, al.old_value, al.new_value, al.approved_by, al.performed_at,
       ac.config_key, a.app_name
FROM audit_logs al
JOIN app_configs ac ON al.record_id = ac.config_id
JOIN applications a ON ac.app_id = a.app_id
WHERE al.action_type = 'config_update';

-- Current application health status
SELECT app_name, environment, status, health_score, version
FROM applications
ORDER BY health_score ASC;
```

---

## Technology Choices

**AutoGen** was chosen over other agent frameworks because the incidents in this system require genuine multi-agent conversation, not just sequential handoffs. The Orchestrator needs to react to what the SQL Agent found before deciding what to instruct the Resolver. Unexpected findings require follow-up queries. AutoGen's GroupChat model with dynamic speaker selection handles this naturally — agents converse until the problem is resolved rather than following a fixed execution graph.

**SQLite** was chosen as the database layer because it requires zero infrastructure, runs entirely in-process, and is fully transparent — every table and every change is inspectable with a standard SQL client. In a production deployment this layer would be replaced by the organisation's existing database and API infrastructure (ServiceNow API, configuration management DB, observability platform) without changing any agent or tool logic.

**Resolution playbooks in metadata** rather than in agent prompts keeps the intelligence layer separate from the execution layer. Playbooks can be updated, versioned, and reviewed independently of the agent code. A new incident type can be added by a non-engineer who understands the operational domain but does not need to understand the LLM or AutoGen internals.

**Human-in-the-loop as a first-class pattern** rather than an afterthought means the approval gate is part of the architecture, not a safety patch applied later. The proposal tools are structurally incapable of writing to the database — the only path to a write is through `execute_approved_proposal`, which requires an `approved_by` value to be present in the audit log. This cannot be bypassed by an agent.

---

## Extending the System

### Adding a new incident type

Add a new entry to the `INCIDENT_PLAYBOOKS` dictionary in `metadata/incident_metadata.py` with the incident type key, investigation steps, resolution steps, approval requirement, and any config mappings. The next time an incident with that type arrives, the Orchestrator will load the new playbook automatically. No code changes required.

### Adding a new tool

Add a new Python function to `tools/sql_tools.py`. Register it in the `TOOL_MAP` dictionary in `agents/agents.py`. The agents will have it available on the next pipeline run. Update the relevant agent's system message to describe the new tool if it should be actively used.

### Connecting to a real ticketing system

Replace the `get_open_incidents()` call in `main.py` with an API call to your ServiceNow, Jira, or PagerDuty instance. Replace `update_incident_status()` in `tools/sql_tools.py` with the equivalent API write. The agent layer does not need to change — it only calls tool names.

### Adding Slack or email notifications

Add a `send_notification(channel, message)` tool function, register it in the tool map, and add a notification step to the relevant playbooks. The Notifier pattern can be implemented as a fifth agent or as a tool available to VMOne.

---

## Limitations and Scope

This system is a self-contained demonstration environment intentionally scoped to show the agentic pattern clearly without requiring external service connections.

In a production deployment, the following would need to be addressed:

- **Authentication and authorisation** — the approval step captures a name string; production would integrate with SSO or a role-based access system to verify operator identity
- **Concurrent incident handling** — the current pipeline is sequential; production would run incident pipelines in parallel workers
- **LLM cost management** — each incident run makes multiple LLM calls; production would implement token budgeting and caching for repeated investigation patterns
- **Rollback safety** — rollback proposals are generated by the agent; production would validate rollback availability against the deployment system before presenting to the operator
- **Real observability data** — the metrics in this system are seeded snapshots; production would integrate with Prometheus, Datadog, or equivalent for live metric queries

---

## License

Internal use only. Not for distribution outside the organisation.
