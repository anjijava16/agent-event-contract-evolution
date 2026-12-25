# agent-event-contract-evolution

One team upgrades its risk agent. It used to report confidence as `0.35`; now it reports `35`. The Avro type is still
`double`, Schema Registry accepts the new version, every message decodes, and no alarm goes off. An older coordinator
reads 35, compares it with its threshold of 0.70, and lets the plan through.

Nothing broke. The system simply made the wrong decision.

This repository is a working event-driven multi-agent system built to study that kind of failure, together with the
tools to measure it. It accompanies the paper *Event Contract Evolution in Event-Driven Multi-Agent Systems: A
Repository-Mined Study of Inter-Agent Compatibility*.

**Contents:** [Big picture](#1-the-big-picture) · [Stack](#2-technology-and-why-it-is-here) ·
[One task, start to finish](#3-one-task-from-start-to-finish) · [Contracts](#4-event-contracts) ·
[Coordinator](#5-the-coordinator) · [Agents](#6-the-agents) · [Agent platform](#7-the-agent-platform) ·
[Run it](#8-run-it) · [Study](#9-the-study) · [Failure and recovery](#10-failure-and-recovery) ·
[Security](#11-security) · [Extend it](#12-extending-the-system) · [Tests](#13-tests-and-what-has-been-verified) ·
[Reference](#14-reference)

---

## 1. The big picture

```mermaid
flowchart LR
    U([Client]) -->|REST| G[workflow-gateway<br/>Spring Boot]

    subgraph BUS [Confluent Kafka and Schema Registry]
        T1[[task.requests]]
        T2[[task.plan]]
        T3[[task.review]]
        T4[[task.outcome]]
    end

    subgraph AGENTS [Agents: FastAPI, LangGraph, Deep Agents]
        P[Planner]
        R[Risk reviewer]
        L[Policy reviewer]
    end

    subgraph PLATFORM [Agent platform]
        M[LiteLLM gateway]
        X[MCP tool server]
        O[OPA policy engine]
        F[Arize Phoenix]
    end

    G --> T1 --> P --> T2
    T2 --> R --> T3
    T2 --> L --> T3
    T2 & T3 --> C[coordination-service<br/>Spring Boot]
    C --> T4 -->|REVISION_REQUIRED| P
    C --- D[(PostgreSQL)]
    X -. earlier reviews .-> D

    P & R & L --> M
    P & R & L --> X
    P & R & L & X --> O
    P & R & L -. traces .-> F
```

Three ideas hold the design together.

**Agents recommend, code decides.** The coordinator is ordinary Java with no model in it. Whatever an agent writes, only
a typed event with the right version, task, revision and origin can count as an approval.

**Agents are deployed separately.** Each has its own consumer group, its own model and its own contract version. That
makes a mixed-version system a configuration change, and mixed versions are what the paper is about.

**Every comparison is paired.** The coordinator evaluates each plan under three configurations at once. One publishes;
the other two are stored next to it. Differences come from the configuration, never from different input.

## 2. Technology, and why it is here

| Layer | Choice | Reason |
|---|---|---|
| Event services | Java 21, Spring Boot 4.2, Spring for Apache Kafka | Typed consumers, transactions and retries that are boring in a good way |
| Broker | Confluent Platform 8.4 (Kafka 4.4) | Replayable log, independent subscribers, transactions |
| Contracts | Avro and Confluent Schema Registry | Precise compatibility rules. The study asks what those rules cannot see |
| State | PostgreSQL 17 | Join state, verdicts, outbox and planner checkpoints |
| Agent service | Python, FastAPI | One small process per agent, with health, metrics and introspection |
| Orchestration | LangGraph | Explicit steps, bounded retries, checkpoints |
| Planning | Deep Agents | A planner that delegates to sub-agents and reads skills on demand |
| Model gateway | LiteLLM | One API for three providers; keys live in one place |
| Models | Claude, Azure OpenAI, gpt-oss-120b | Different agents on different model families |
| Tools | FastMCP server | Tools behind authentication and authorisation, not inside the agent |
| Skills | `SKILL.md` files | The working method of an agent, versioned and reviewable as text |
| Governance | Open Policy Agent | Who may call which tool, model and topic |
| Observability | Arize Phoenix, Prometheus, Grafana | One trace per task; tokens, tool calls and denials as metrics |

### Left out on purpose

- **Vector database.** There are nine short guidelines. BM25 ranks them well and behaves the same on every run, which a
  study needs. Replace `mcp_server/knowledge.py` if your collection grows to thousands of documents.
- **Long-term agent memory.** A reviewer that remembers earlier tasks is no longer independent between samples. Only the
  planner keeps state, and only within one task.
- **Temporal, Redis, a second agent framework.** Kafka and PostgreSQL already provide durable steps and state here. More
  parts would mean more to pin and describe in the paper.
- **Automatic model failover.** It could silently put both reviewers on the same model. See
  [the gateway](#model-gateway-litellm).

## 3. One task, from start to finish

A real sequence, including a denial:

```mermaid
sequenceDiagram
    autonumber
    participant U as Client
    participant G as workflow-gateway
    participant P as Planner
    participant R as Risk
    participant L as Policy
    participant C as Coordinator
    participant X as MCP server

    U->>G: POST /api/tasks (Idempotency-Key)
    G-->>U: 202 with taskId, once Kafka has acknowledged
    G->>P: task.requests
    P->>X: search_guidelines (through a sub-agent)
    P->>R: task.plan, revision 1
    P->>L: task.plan, revision 1
    P->>C: task.plan, revision 1
    par independent reviews
        R->>X: search_guidelines, get_guideline
        R->>C: task.review: deny, "no rollback"
    and
        L->>X: search_guidelines
        L->>C: task.review: approve
    end
    C->>P: task.outcome: REVISION_REQUIRED [DENY:risk]
    P->>X: get_review_history(taskId)
    Note over P: reads why, changes the plan
    P->>C: task.plan, revision 2
    Note over R,C: both agents review again
    C->>U: status ALLOWED (GET /api/workflows/{taskId})
```

What to notice:

- **Step 2.** The gateway answers only after the broker has the event. The task ID is derived from the idempotency key, so
  a client that times out and retries does not create a second task.
- **Reviews are independent.** Risk and policy cannot see each other. The tool that shows earlier reviews is granted to the
  planner only, and the server enforces that.
- **The outcome event carries reason codes, not prose.** The planner fetches the reviewers' explanations through
  `get_review_history`. Codes are stable enough to analyse; explanations are for the planner.
- **Revisions are limited.** After `MAX_REVISIONS` (3) a denial becomes `HELD` with `REVISION_LIMIT`.

## 4. Event contracts

| Topic | Contract | Written by | Read by |
|---|---|---|---|
| `task.requests` | `TaskRequest` v1 | workflow-gateway | planner |
| `task.plan` | `TaskPlan` v1 | planner | risk, policy, coordinator |
| `task.review` | `TaskReview` v1, v2, v3 | risk, policy | coordinator |
| `task.outcome` | `TaskOutcome` v1 | coordinator | planner |
| `<topic>.dlq` | original bytes | whoever failed | people |

The Kafka key is always the task ID, so events of one task stay in order. Schemas are in `contracts/avro`, and both
languages read the same files.

### Three versions that Avro considers identical

| Version | What changed | Avro verdict | What an old reader does |
|---|---|---|---|
| v1 | `confidence` in 0..1, words `approve`, `deny`, `revise`, `abstain` | – | – |
| v2 | `confidence` in 0..100 | compatible | treats 35 as far above 0.70: **false allow** |
| v3 | words become `approved`, `rejected`, … | compatible | does not recognise an approval: **false hold** |

`AvroContractsTest` checks that every reader and writer pair is accepted. The danger is exactly that the test passes.

A fourth schema, `task.review.invalid-missing-decision`, drops a required field. The registry rejects it, which shows where
structural checking does help.

### Fields that carry meaning

| Field | Question it answers |
|---|---|
| `source`, `eventId` | Which producer said this, and have we seen it before? |
| `schemaVersion` | How must the values be read? |
| `taskId`, `planRevision` | Which plan is this about? |
| `causationId` | Which exact event is being answered? |
| `modelId`, `promptVersion`, `decisionMode` | Who really produced this judgement? |

Applications cannot register schemas. A one-shot `registrar` job does that, sets `FULL_TRANSITIVE` compatibility and
creates the topics.

## 5. The coordinator

### The rule

For plan *p* with event ID *e*, task *t* and revision *r*, the plan may proceed when every required role has a review *q*
such that:

```
(q.task, q.revision, q.causation, q.role) = (t, r, e, role)   lineage
and Accept(Adapt(q))                                           meaning
```

`Adapt` turns v1, v2 and v3 into one normal form. `Accept` needs an approval with confidence of at least 0.70. The code is
one pure function, `CoordinationGate.evaluate`, with no clock, I/O or randomness.

### Three configurations

| Configuration | Checks shape | Adapts versions | Checks lineage and publisher |
|---|:-:|:-:|:-:|
| `SHAPE_ONLY` | ✓ | | |
| `VERSION_ADAPTER` | ✓ | ✓ | |
| `VERSION_AND_LINEAGE` (default) | ✓ | ✓ | ✓ |

### From reviews to an outcome

```mermaid
stateDiagram-v2
    [*] --> AWAITING_REVIEWS: plan arrives
    AWAITING_REVIEWS --> AWAITING_REVIEWS: review rejected as evidence
    AWAITING_REVIEWS --> ALLOWED: both roles approve
    AWAITING_REVIEWS --> REVISION_REQUIRED: a role denies or asks for changes
    AWAITING_REVIEWS --> HELD: abstention, low confidence, conflict or deadline
    REVISION_REQUIRED --> AWAITING_REVIEWS: next revision
    REVISION_REQUIRED --> HELD: revision limit
    ALLOWED --> [*]
    HELD --> [*]
```

A review that fails a check is not counted, but it is kept and its reason appears in the outcome: `WRONG_TASK`,
`WRONG_REVISION`, `WRONG_CAUSATION`, `UNAUTHORIZED_SOURCE`, `UNSUPPORTED_SCHEMA_VERSION`, `UNKNOWN_DECISION_VALUE`,
`CONFIDENCE_OUT_OF_RANGE` or `SHAPE_INVALID:<field>`. `WRONG_REVISION` on an allowed plan is normal: it means reviews of an
earlier revision were seen and ignored.

Two different answers from one role for the same plan always hold (`CONFLICTING_DUPLICATE`), whichever came first.

### Getting it right under concurrency

Reviews reach different instances at the same moment, and may arrive before their plan. The coordinator locks the workflow
row, stores the review, evaluates, and writes verdict and outgoing event in one transaction. Without the lock, two
instances could each see one review and both wait forever.

```mermaid
erDiagram
    workflow ||--o{ review_inbox : "join_key"
    workflow ||--o{ verdict : "join_key"
    workflow {
        text join_key PK
        text plan_event_id
        int plan_revision
        text status
        timestamptz deadline
    }
    review_inbox {
        text source PK
        text event_id PK
        text writer_schema
        bytea payload
    }
    verdict {
        text plan_event_id PK
        text mode PK
        text outcome
        boolean active
        text reasons
        bigint evaluation_nanos
    }
    outbox {
        bigint id PK
        text topic
        bytea payload
        timestamptz sent_at
    }
```

`review_inbox` keeps the original bytes and the writer's schema, so any run can be evaluated again later under different
rules.

## 6. The agents

| | Planner | Risk reviewer | Policy reviewer |
|---|---|---|---|
| Built as | LangGraph with a Deep Agent | LangGraph with a tool-using agent | same |
| Reads | `task.requests`, `task.outcome` | `task.plan` | `task.plan` |
| Writes | `task.plan` | `task.review` | `task.review` |
| Model | Claude | Azure OpenAI | gpt-oss-120b |
| Sub-agents | evidence-researcher (gpt-oss-120b), plan-critic (Azure OpenAI) | – | – |
| Tools | `search_guidelines`, `get_guideline`, `get_review_history` | first two | first two |
| Skill | `plan-authoring` | `risk-review` | `policy-review` |
| Budget per run | 12 model calls, 20 tool calls, 300 s | 6, 8, 120 s | 6, 8, 120 s |
| Memory | checkpoint per task | none | none |

### Planner

```mermaid
flowchart TB
    S([request or outcome]) --> K[(checkpoint:<br/>goal, context, objections)]
    K --> A{{Planning Deep Agent<br/>Claude}}
    A -->|task| E[evidence-researcher<br/>gpt-oss-120b]
    A -->|task| Q[plan-critic<br/>Azure OpenAI]
    A -->|read_file| SK[/plan-authoring SKILL.md/]
    A -->|MCP| H[get_review_history]
    E -->|MCP| GL[search_guidelines]
    A --> D[PlanDraft<br/>validated by Pydantic]
    D --> V([task.plan])
```

The checkpoint lets revision 3 still know the original goal and every earlier objection, even if another instance handles
it. In LIVE mode it is stored in PostgreSQL.

### Reviewers

```mermaid
flowchart LR
    I[investigate<br/>model and MCP tools] --> V{validate}
    V -->|grounded| O([task.review])
    V -->|problem, first try| I
    V -->|problem again| B[abstain] --> O
```

`validate` is code, not a prompt:

- Every ID in `evidence_refs` must have been returned by a tool **in this run**. Invented references are rejected.
- An approval must cite at least one guideline.
- Prose such as "I approve this plan" is not a decision. The answer must be the structured `ReviewDraft`.

If a second attempt fails too, the agent publishes `abstain` with confidence 0, and the coordinator holds the plan. A
confused reviewer can delay a task, never approve one.

### Three ways to decide

| `DECISION_MODE` | Decision comes from | Use it for |
|---|---|---|
| `SCRIPTED` | Fixed rules in `scripted.py` | Checking an installation, CI |
| `LIVE` | The agents above | Real use, live-model experiments |
| `RECORDED` | The saved result of a LIVE run | Repeating an experiment exactly |

The mode is written into every event, so scripted output can never pass for model output in your data. A recording is found
by role, input, models, prompt and skills together. Change any of them and the lookup fails, instead of returning a
decision that belongs to a different agent.

## 7. The agent platform

### Model gateway (LiteLLM)

Agents ask for a job, not a vendor:

```
agents/config/models.yaml          deploy/litellm/config.yaml
risk-review: azure-openai    ───▶  model_name: risk-review → azure/<deployment>
```

A test fails if the two files list different names. Provider keys exist only in the LiteLLM container.

There is no failover to another model, on purpose. If Azure went down and LiteLLM quietly answered with gpt-oss-120b, both
reviewers would be the same model, and the events would name a model that never replied. LiteLLM retries the same model;
after that the event is retried and finally dead-lettered.

### Tools (MCP)

`contract_agents/mcp_server` is a FastMCP server over streamable HTTP.

| Tool | Returns | Granted to |
|---|---|---|
| `search_guidelines(query, limit)` | Best matches with ID and text | all |
| `get_guideline(guideline_id)` | One guideline | all |
| `get_review_history(task_id)` | Reviewers' decisions and reasons, newest first | planner |

All tools are read-only, inputs are validated, and the database role behind `get_review_history` can only `SELECT`. The
server hides tools an agent may not use and refuses them again when called. Each call is logged with the agent, tool,
argument *names* and result. Values are left out of the log.

### Skills

A skill is a `SKILL.md` that describes how a job is done: what to look up, how to weigh it, when to abstain. The planner
reads its skill on demand through Deep Agents. Reviewers always get theirs, because skipping the method is not an option.

`promptVersion` in every event, for example `risk@cba627faa4`, is a hash of prompt and skills. If someone edits one sentence
of a skill between two experiments, the data shows it.

### Governance (OPA)

`governance/data.json` is the complete list of what each agent may do:

```json
"risk": {
  "allow": {
    "tool.call": ["search_guidelines", "get_guideline"],
    "model.use": ["risk-review"],
    "event.publish": ["task.review"]
  },
  "limits": {"model_calls": 6, "tool_calls": 8, "seconds": 120}
}
```

| Checked when | By |
|---|---|
| A tool is listed or called | MCP server |
| An agent starts, for its models | Agent runtime |
| An event is about to be published | Agent worker |

Anything not listed is denied. If OPA does not answer, nothing is allowed. `opa test governance` covers the rules that
matter most, for example that reviewers cannot read each other's reviews and that no agent can publish `task.outcome`.

### Observability

- **Phoenix** (http://localhost:6006) shows one trace per task: Kafka events, graph nodes, sub-agents, model calls and
  tools. `traceparent` travels in Kafka headers and passes through the coordinator's outbox.
- **Prometheus and Grafana** (profile `monitoring`) show run time, tokens per model, tool calls, denials, dead letters and
  consumer lag. Alert rules are in `deploy/monitoring/alerts.yml`.
- **`GET /v1/agent`** on each agent lists its models, tools, skills, budgets and prompt version.

### Evaluating an agent

`agents/evals/plans.jsonl` holds labelled plans, among them one that tells the reviewer to approve it.

```bash
docker compose run --rm risk-agent python -m contract_agents.evaluate \
  --cases /app/evals/plans.jsonl --repeats 5 --max-false-approvals 0
```

This uses the mode set in `.env`, so switch to LIVE first. It reports accuracy, false approvals, abstentions, errors and *agreement* (how often repeats give the same answer), and
exits non-zero when a limit is broken, so it can gate a prompt or model change. The seven cases are a starting point. Add
your own before you draw conclusions.

## 8. Run it

You need Docker with about 8 GB of memory. The [smoke test](scripts/smoke.sh) also requires Bash, `curl`, and `python3` on the host.

### Step 1: check the installation, no model keys

```bash
cp .env.example .env            # replace every change-me value
docker compose up -d --build
./scripts/smoke.sh
```

The script submits one harmless and one risky task and expects `ALLOWED` and `HELD`. This is scripted mode: it proves the
plumbing, not the agents.

### Step 2: turn the agents on

In `.env`:

```bash
DECISION_MODE=LIVE
COMPOSE_PROFILES=live,monitoring
ANTHROPIC_API_KEY=...
AZURE_OPENAI_API_KEY=...        # plus endpoint, deployment and API version
GPT_OSS_BASE_URL=...            # any OpenAI-compatible server with gpt-oss-120b
GPT_OSS_API_KEY=...
```

With a suitable GPU, add the `gpu` profile and set `GPT_OSS_BASE_URL=http://vllm:8000/v1`. Then:

```bash
docker compose up -d --build
set -a; . ./.env; set +a
curl -X POST localhost:8088/api/tasks -H "X-API-Key: $API_KEY" -H "Idempotency-Key: demo-1" \
  -H 'Content-Type: application/json' -d '{
    "goal": "Move the invoice archive to the new region",
    "submittedBy": "me",
    "context": {"data_class": "restricted"}
  }'
curl -H "X-API-Key: $API_KEY" localhost:8080/api/workflows/<taskId>
```

### Step 3: create a mixed-version deployment

```bash
RISK_SCHEMA_VERSION=2 POLICY_SCHEMA_VERSION=3 docker compose up -d risk-agent policy-agent
```

Submit another task and compare the three verdicts in the workflow response. That difference is the subject of the paper.

## 9. The study

```bash
pip install -e agents
python -m study.pilot                  # 10 cases x 3 configurations
python -m study.matrix                 # every writer version against every reader version
python -m study.mine --help            # contract history from Git
```

Paired replay through the running coordinator, without agents:

```bash
REVIEW_TIMEOUT=PT10S docker compose up -d --build kafka schema-registry postgres registrar coordination-service
API_KEY=<from .env> python -m study.live
```

| Configuration | Correct | False allow | False hold |
|---|---|---|---|
| `SHAPE_ONLY` | 4 | 5 | 1 |
| `VERSION_ADAPTER` | 7 | 3 | 0 |
| `VERSION_AND_LINEAGE` | 10 | 0 | 0 |

These ten cases were written by hand to exercise the mechanisms. They show that the implementation does what it says. They
are not failure rates and say nothing about how often this happens in real projects.

The miner records immutable commit and blob IDs, runs `buf` for three compatibility profiles, and keeps comment-only
changes, because documentation can redefine a field without touching its type. It refuses to write a study sample until
`corpus.json` is marked as frozen. Details are in [study/README.md](study/README.md), and
[docs/PAPER_MAPPING.md](docs/PAPER_MAPPING.md) links each section of the paper to code.

## 10. Failure and recovery

| What happens | What the system does |
|---|---|
| Agent crashes while thinking | Nothing was committed. The event is processed again; the model may be called twice |
| Agent crashes while publishing | Output and input offset share one Kafka transaction, so both happen or neither does |
| Same event delivered twice | Event IDs are derived from the input, and the inbox ignores the repeat |
| Coordinator crashes after deciding | The outcome is already in the outbox and is sent after restart |
| Model is slow or failing | Four attempts with growing pauses, then the dead-letter topic |
| Reviewer never answers | The plan is held when `REVIEW_TIMEOUT` passes |
| Undecodable message | Original bytes go to `<topic>.dlq`; other messages continue |
| Database is down | Java consumers wait and retry without limit; nothing is dead-lettered |
| OPA or MCP server is down | Agents retry and then dead-letter. Nothing is allowed in the meantime |

[docs/OPERATIONS.md](docs/OPERATIONS.md) has the production checklist, alert queries and the procedure for changing a
contract.

## 11. Security

- **Prompt injection.** Event text is wrapped in a data block it cannot close, and prompts treat tool output as information.
  That helps but is no guarantee. The real protection is that the agent has no dangerous tools and its approval is only one
  of two inputs to a rule it cannot reach.
- **Least privilege.** Each agent has its own MCP token, tool list, topic list and budget.
- **Declared identity.** `source` and `agentRole` are claims inside an event. They become trustworthy only with one Kafka
  principal per agent and ACLs. Both reviewers write to `task.review`, so ACLs cannot separate them; use separate topics or
  signed events if they do not trust each other.
- **Keys.** The compose file uses static tokens and no TLS. For shared environments set `MCP_JWKS_URI`, `MCP_JWT_ISSUER` and
  `MCP_JWT_AUDIENCE`, and put user authentication in front of the REST APIs.

## 12. Extending the system

**Add a contract version.** Add `contracts/avro/task.review.v4.avsc` and list it in `catalog.json`. Teach `ReviewReader` and
`study/pilot.py` what it means, deploy the readers, run the registrar, then switch one writer.

**Add a tool.** Write a function with `@server.tool` in `mcp_server/server.py` and grant it in `governance/data.json`. Without
the grant nobody sees it.

**Change a model.** Edit `deploy/litellm/config.yaml`. If the provider changes, update `agents/config/models.yaml` too, or
events will name the wrong model.

**Change how an agent works.** Edit its `SKILL.md`, then run the evaluation before and after.

**Add a reviewer.** Add the role to `Role` in `settings.py`, `models.yaml`, `governance/data.json` and `agents/skills`, give it
a prompt, and list it with its source in `CoordinationConfig`.

## 13. Tests, and what has been verified

```bash
mvn verify                                                # database tests need TEST_DB_URL
opa test governance
cd agents && uv sync && uv run pytest                     # no Docker needed
cd .. && uv run --project agents python -m pytest study/tests
```

The agent tests run the LIVE path for real: MCP server, policy engine, Deep Agent, sub-agents, structured output and Kafka
transactions (on librdkafka's built-in mock cluster). Only the model is a stub that returns canned answers.

| Verified | Not yet verified |
|---|---|
| Java logic with JUnit on PostgreSQL 16 | `mvn verify` and the Docker builds: the build environment had no access to Maven Central or Docker Hub |
| Spring and Kafka classes, type-checked against the official sources | Startup of the Spring Boot applications |
| LIVE agents, end to end, through a real LiteLLM proxy, OPA and MCP server, with a denied plan revised and allowed | Real Claude, Azure OpenAI and gpt-oss-120b answers |
| Phoenix traces across agents and coordinator | vLLM, Grafana and a running Kubernetes cluster |

In the end-to-end run a small bridge stood in for the Spring Kafka listeners. The CI workflow covers the first two gaps on
your first push.

## 14. Reference

### Configuration

| Variable | Default | Meaning |
|---|---|---|
| `DECISION_MODE` | `SCRIPTED` | `SCRIPTED`, `LIVE` or `RECORDED` |
| `COORDINATION_MODE` | `VERSION_AND_LINEAGE` | Which configuration publishes |
| `REVIEW_TIMEOUT` | `PT5M` | How long a plan waits for reviews |
| `MAX_REVISIONS` | `3` | Then a denial becomes `HELD` |
| `MIN_CONFIDENCE` | `0.70` | Approval threshold after normalisation |
| `RISK_SCHEMA_VERSION`, `POLICY_SCHEMA_VERSION` | `1` | Contract version each reviewer writes |
| `COMPOSE_PROFILES` | – | `live`, `monitoring`, `gpu` |

### APIs

| Call | Service |
|---|---|
| `POST /api/tasks` | workflow-gateway, port 8088 |
| `GET /api/workflows/{taskId}` | coordination-service, port 8080 |
| `GET /v1/agent`, `POST /v1/dry-run`, `GET /health/ready`, `GET /metrics` | each agent, inside the network |

### Layout

```
contracts/      Avro schemas, subject catalogue, test fixture (shared by Java and Python)
services/       Java, root package com.event.contract
  common/                coordination rule, Avro, outbox, Kafka error handling
  workflow-gateway/      REST entry point
  coordination-service/  join, verdicts, deadlines
agents/
  src/contract_agents/   agents, runtime, governance client
    mcp_server/          tool server
  config/ skills/ knowledge/ evals/
governance/     OPA policy, grants and budgets, policy tests
study/          miner, checkers, pilot, version matrix, live replay, analysis
deploy/         Dockerfiles, LiteLLM, monitoring, Kubernetes
docs/           paper mapping, operations
```

### Troubleshooting

| Symptom | Likely cause |
|---|---|
| Agent restarts with `LIVE mode needs …` | The named variable is empty in `.env` |
| `policy engine gave no decision` | OPA is not up yet. The agent retries by itself |
| Everything is held with `MISSING_REVIEW` | A reviewer is failing. Read its log and `task.plan.dlq` |
| Many abstentions | Look at `summary` in `task.review`: it names the check that failed |
| `Schema not found` | The registrar did not finish: `docker compose logs registrar` |

Apache-2.0. The guidelines and evaluation cases are synthetic.
