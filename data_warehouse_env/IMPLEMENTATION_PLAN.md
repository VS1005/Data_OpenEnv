# Data Warehouse Environment Implementation Plan

This plan turns the current scaffold into a complete hackathon-ready OpenEnv environment. It starts at the data layer because that is the foundation for state design, rewards, graders, and baseline reproducibility.

## 1. Data collection and workload synthesis

Goal: create deterministic, realistic warehouse workloads without depending on private or changing external data.

### 1.1 Base relational dataset

- Use DuckDB TPC-H with a fixed `SCALE_FACTOR`.
- Make database generation deterministic and path-stable inside `server/data_gen.py`.
- Persist the generated base database as `server/tpch_base.duckdb`.

### 1.2 Canonical workload templates

Define a small, explicit template catalog instead of generating arbitrary SQL at runtime. Each template should contain:

- `template_id`
- `task_id`
- canonical SQL text
- involved tables
- query family label
- historical frequency
- per-run cost statistics
- drift segment metadata for the hard task

Recommended template families:

- customer revenue rollups
- nation or region sales summaries
- supplier spend and return analysis
- order priority and shipping delay summaries
- part-category revenue or margin breakdowns

### 1.3 Candidate materialization pool

For each task, mine a bounded candidate set from common subplans:

- join-heavy fact-plus-dimension subsets
- pre-aggregations used by multiple templates
- narrow hub views that cover multiple downstream queries
- intentionally misleading low-value candidates for realism

Each candidate row should store:

- `candidate_id`
- `task_id`
- `query_sql`
- `estimated_bytes`
- `estimated_create_cost_ms`
- `estimated_reuse_saving_ms`
- `templates_supported`
- optional `dominates` or `overlaps_with` metadata

### 1.4 Live workload stream for hard mode

Add a deterministic event table:

- `env_workload_events(step_number, template_id, frequency_weight, segment_name)`

This lets the hard task change the active workload after a known drift step while staying fully reproducible.

## 2. Database metadata schema

Extend the current hidden environment tables to support tasks and grading cleanly.

Recommended tables:

- `env_query_templates`
- `env_candidates`
- `env_materialized`
- `env_task_configs`
- `env_workload_events`
- `env_episode_metrics`

`env_task_configs` should include:

- `task_id`
- `task_name`
- `difficulty`
- `memory_limit_bytes`
- `max_steps`
- `drift_step`
- `baseline_total_cost`
- `oracle_total_cost`

## 3. Task design

The three tasks should share mechanics but differ in workload geometry.

### Task 1: Hotspot caching

- Loose budget
- Few dominant templates
- High payoff from 1 to 2 obvious materializations

Grader target:
- normalized improvement over baseline cost

### Task 2: Overlapping knapsack

- Tight budget
- several partially redundant candidates
- the best policy uses shared-support hub views

Grader target:
- cost reduction weighted by bytes consumed

### Task 3: Workload drift

- initial hotspot set changes mid-episode
- success requires dropping stale views and reallocating budget

Grader target:
- pre-drift and post-drift improvement, with explicit recovery credit after drift

## 4. Observation design refinements

The current observation shape is close, but we should add a few fields for agent clarity.

Recommended additions:

- `task_id`
- `task_name`
- `difficulty`
- `remaining_steps`
- `recent_realized_savings_ms`
- `last_action_status`
- `last_action_error`
- `active_template_window` for the hard task

Keep raw SQL out of the observation unless strictly needed. The environment should test operational reasoning, not prompt-length endurance.

## 5. Action semantics

Keep the action space structured and small:

- `materialize(candidate_id)`
- `drop(candidate_id)`
- `wait()`

Validation rules to implement:

- reject unknown candidate IDs
- reject `drop` on inactive views
- reject duplicate materialization
- reject materialization that exceeds budget
- optionally penalize repeated churn on the same view

## 6. Reward shaping

Step rewards should be informative before the final grader fires.

### Dense step components

- realized cost reduction on the current workload window
- budget utilization efficiency
- penalty for invalid or redundant actions
- small penalty for unnecessary action churn

### Episode score

Score each task in `[0.0, 1.0]`:

```text
score = clamp(
  (agent_cost_reduction - baseline_reduction)
  / (oracle_reduction - baseline_reduction),
  0.0,
  1.0
)
```

This makes the grader deterministic and comparable across models.

## 7. Query cost evaluation

This is the most important systems implementation step after data generation.

Plan:

- compute baseline cost for each template with no materializations
- compute candidate-assisted cost using rewritten SQL or direct table substitution
- cache repeated cost evaluations
- store per-template deltas in `env_episode_metrics`

Preferred measurement order:

1. physical execution time on a warmed local DuckDB connection if stable enough
2. `EXPLAIN ANALYZE` parsing
3. plan-derived proxy metrics if runtime noise is too high

The hard requirement is determinism. If wall-clock timing is noisy, prefer stable plan-based surrogates.

## 8. Query rewriting

`server/query_rewriter.py` should move from stub to deterministic rule engine.

Recommended approach:

- parse template and candidate SQL with `sqlglot`
- normalize projections, predicates, grouping, and join graph
- match query templates against candidate signatures
- when a candidate covers a query, rewrite to read from `mat_<candidate_id>`

Keep the first version conservative. Exact-match or near-exact subplan replacement is enough for the hackathon.

## 9. State wrapper and episode mechanics

`server/duckdb_state.py` should become the single source of truth for:

- episode reset
- task initialization
- action validation
- budget accounting
- materialization lifecycle
- workload window updates
- reward computation inputs

Episode boundary recommendations:

- `max_steps = 6` for easy
- `max_steps = 8` for medium
- `max_steps = 10` for hard

## 10. FastAPI and OpenEnv compliance

The server must expose:

- `POST /reset`
- `POST /step`
- `GET /state`
- `GET /health`
- `GET /metadata`
- `GET /schema`
- `POST /mcp`

Packaging files required:

- `openenv.yaml`
- `pyproject.toml`
- `README.md`
- `Dockerfile`
- root `inference.py`

## 11. Baseline inference

The hackathon evaluator requires a root `inference.py` with structured logs.

Implementation checklist:

- use `OpenAI` client only
- read `API_BASE_URL`, `MODEL_NAME`, and `HF_TOKEN`
- emit exact log lines in `[START]`, `[STEP]`, `[END]` format
- run all 3 tasks in a reproducible order
- cap episode runtime to stay within the 20 minute limit

Baseline strategy recommendation:

- prompt the model with a compact observation summary
- ask for exactly one JSON action
- apply light retry logic on malformed outputs
- use temperature near zero for reproducibility

## 12. Documentation and submission

Before submission, the environment should have:

- README with motivation, actions, observations, rewards, and tasks
- baseline scores for all 3 tasks
- Docker build instructions
- Hugging Face Space deployment instructions
- pre-validation instructions using the hackathon script

## 13. Suggested implementation order

1. Make `data_gen.py` deterministic and populate all metadata tables.
2. Add `task_id` and task config support to the state wrapper.
3. Implement budget-safe `materialize` and `drop` semantics.
4. Replace placeholder rewards with cost-delta rewards.
5. Implement conservative query rewriting.
6. Add deterministic task graders and oracle normalization.
7. Write root `inference.py` with exact logging format.
8. Add deployment polish: Docker, README, validation run, HF Space push.

## 14. Biggest risks to watch

- noisy cost measurement causing flaky rewards
- candidate pool that is too large for frontier models to reason over efficiently
- rewards that encourage churn instead of sustained improvement
- hard task drift that is too subtle for the agent to detect from the observation
- submission failure because `inference.py`, Docker, or validator requirements are only partially implemented
