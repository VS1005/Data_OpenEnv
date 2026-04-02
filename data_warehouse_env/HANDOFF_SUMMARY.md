# Data Warehouse Environment Handoff Summary

This file summarizes the current state of `data_warehouse_env`, the design decisions behind it, the research used to shape it, what was implemented, what was tested, and what the next engineer should know before continuing.

## 1. Project goal

This environment is meant to simulate a real DBA / warehouse-optimization workflow for OpenEnv:

- The agent decides which candidate materializations to create or drop.
- The warehouse runs under a strict memory budget.
- The workload may be static or may drift over time.
- The environment returns dense reward during the episode and a normalized score in `[0.0, 1.0]`.

The current design intentionally avoids free-form SQL generation by the agent. The agent acts through a structured action space over a bounded candidate pool. That keeps the environment deterministic, easier to grade, and much closer to the core decision problem: view selection under constraints.

## 2. Research used and why

The environment design was informed by a small web-backed research pass focused on realistic warehouse mechanics and stable local implementation choices.

### DuckDB TPC-H

Source:
- https://duckdb.org/docs/current/core_extensions/tpch

Why it matters:
- DuckDB has a built-in TPC-H extension and `dbgen`, which gives us a deterministic, reproducible warehouse schema and data generator.
- This is a good fit for experimentation because it produces realistic relational joins and aggregates without external data dependencies.
- It is lightweight enough to run locally for hackathon-style development.

Decision taken:
- Use DuckDB TPC-H as the base dataset.
- Generate a local base database in `server/tpch_base.duckdb`.
- Current scale factor used: `0.1`.

### DuckDB EXPLAIN / plan tooling

Source:
- https://duckdb.org/docs/current/guides/meta/explain

Why it matters:
- DuckDB supports `EXPLAIN` and plan inspection.
- That opens the door to future plan-based reward computation or query rewriting.

Decision taken:
- For the experimentation phase, do not depend on fragile full query rewriting.
- Instead, use real SQL and real DuckDB materializations, but compute reward from a deterministic precomputed benefit model derived from workload templates and candidate coverage.
- Keep a lightweight `query_rewriter.py` utility for SQL analysis and future extension.

### Materialized view selection under shifting workloads

Source:
- https://arxiv.org/abs/1903.01363

Why it matters:
- Reinforces that view selection under workload changes is a real optimization problem.
- Validates using workload drift as the hard task rather than just making the problem “bigger”.

Decision taken:
- Keep 3 tasks:
  - `easy`: static hotspot caching
  - `medium`: overlapping knapsack
  - `hard`: workload drift with reallocation pressure

## 3. Main environment design

### State design

The observation now exposes warehouse-planning state, not raw SQL dumps:

- task metadata
- phase metadata
- current step and remaining steps
- budget telemetry
- baseline cost and current cost
- normalized score
- workload templates
- candidates with dynamic marginal gain estimates
- active materialized views with current exclusive contribution
- last action status and error

This gives an agent enough signal to reason about ROI, budget pressure, overlap, and drift.

### Action design

The action space is still intentionally small and structured:

- `materialize(candidate_id)`
- `drop(candidate_id)`
- `wait()`

This is a good design choice and should likely stay.

### Reward design

The current step reward is:

- score delta from before-action to after-action
- minus a normalized action-cost penalty
- plus or minus small shaping terms for:
  - useful materializations
  - sensible drops
  - low-value waiting
  - invalid actions

The normalized score itself is based on:

```text
current improvement / oracle improvement
```

where oracle improvement is precomputed offline for each phase under the task budget.

This is much more stable than using raw wall-clock query timing at every step.

## 4. Current task structure

The environment currently implements three tasks in `server/data_gen.py`.

### Easy

- Task id: `easy`
- Name: `hotspot_caching`
- Loose budget
- Static workload
- Dominant customer-revenue templates

### Medium

- Task id: `medium`
- Name: `overlapping_knapsack`
- Tight budget
- Multiple overlapping candidates
- Shared-support hub views matter

### Hard

- Task id: `hard`
- Name: `workload_drift`
- Drift occurs at step 4
- Early phase is customer-revenue heavy
- Later phase shifts toward supplier and part analytics

The hard task is already working and demonstrates the intended “drop stale views and reallocate” behavior.

## 5. Data model and workload generation

Implemented in:
- [server/data_gen.py](/Users/vsingh/Documents/OpenEnv/OpenEnv/data_warehouse_env/server/data_gen.py)

What it does now:

- generates a DuckDB TPC-H database
- defines canonical workload templates
- defines candidate materializations
- benchmarks template base costs once during generation
- precomputes candidate-template benefit values
- precomputes per-phase oracle subsets under budget
- writes all metadata into hidden environment tables

Important environment tables currently created:

- `env_task_configs`
- `env_task_phases`
- `env_query_templates`
- `env_candidates`
- `env_candidate_benefits`
- `env_materialized`

This is the current backbone of the environment.

## 6. Candidate / workload philosophy

One of the biggest design changes from the original scaffold is this:

The environment is no longer pretending to measure reward by rewriting every SQL query live. Instead:

- workload templates are real SQL queries
- candidate materializations are real DuckDB tables created from real SQL
- the benefit of a candidate on a template is precomputed and stored
- per-step reward comes from the active workload phase and currently materialized set

This is a very good experimental tradeoff because:

- the environment stays realistic
- reward stays deterministic
- the code remains debuggable
- it is easier to train/evaluate agents against

## 7. Files changed and what each now does

### [server/data_gen.py](/Users/vsingh/Documents/OpenEnv/OpenEnv/data_warehouse_env/server/data_gen.py)

Now contains:

- workload template definitions
- candidate definitions
- task definitions
- one-time benchmarking for base costs
- oracle subset search under budget
- environment metadata table population

### [server/duckdb_state.py](/Users/vsingh/Documents/OpenEnv/OpenEnv/data_warehouse_env/server/duckdb_state.py)

Now contains the actual environment mechanics:

- episode DB reset
- task config lookup
- phase lookup
- budget telemetry
- candidate benefit computation
- current phase metrics
- materialize / drop / wait execution
- per-candidate incremental benefit
- exclusive contribution of materialized views
- state snapshot generation

This file is now the core logic engine.

### [server/models.py](/Users/vsingh/Documents/OpenEnv/OpenEnv/data_warehouse_env/server/models.py)

Now contains richer typed models for:

- observation
- templates
- candidates
- materialized views
- budget telemetry

### [server/app.py](/Users/vsingh/Documents/OpenEnv/OpenEnv/data_warehouse_env/server/app.py)

Now wires the FastAPI layer onto the new engine:

- `POST /reset`
- `POST /step`
- `GET /state`
- `GET /health`
- `GET /metadata`
- `GET /schema`
- `POST /mcp`

It also:

- accepts task selection through reset extras
- computes reward via before/after phase metrics
- tracks drift alerts
- tracks episode-average score

### [server/query_rewriter.py](/Users/vsingh/Documents/OpenEnv/OpenEnv/data_warehouse_env/server/query_rewriter.py)

This is currently a lightweight SQL analysis utility, not a full rewriter.

It currently helps with:

- extracting involved tables
- computing rough query complexity
- normalizing identifiers

It is intentionally conservative for now.

### [examples/data_warehouse_inference.py](/Users/vsingh/Documents/OpenEnv/OpenEnv/examples/data_warehouse_inference.py)

This is now a useful local heuristic runner.

It:

- resets the environment for a selected task
- greedily materializes high-gain candidates
- handles hard-task drift by dropping low-value materializations when needed
- prints step-level scores and action outcomes

It is not yet the final hackathon `inference.py`.

## 8. What was tested locally

A local Python 3.11 virtual environment was created only for experimentation.

Installed packages:

- `duckdb`
- `fastapi`
- `uvicorn`
- `requests`
- `pydantic`
- `sqlglot`
- `fastmcp`

The following was successfully run:

### Generate database

```bash
PYTHONPATH=src .venv_data_warehouse/bin/python data_warehouse_env/server/data_gen.py
```

Observed result:

- base DB generated successfully at:
  - `data_warehouse_env/server/tpch_base.duckdb`

### Start server

```bash
PYTHONPATH=src .venv_data_warehouse/bin/python -m uvicorn data_warehouse_env.server.app:app --host 127.0.0.1 --port 8000
```

Observed result:

- server started successfully
- `/reset` and `/step` both worked

### Smoke test reset

`POST /reset` for task `easy` returned:

- `task_id = easy`
- `difficulty = easy`
- `phase = steady`
- `candidate_count = 6`
- `template_count = 8`
- budget telemetry looked correct

### End-to-end hard task run

Command:

```bash
DATA_WAREHOUSE_TASK_ID=hard python3.11 examples/data_warehouse_inference.py
```

Observed result:

- environment ran through all 8 steps
- drift occurred and was reflected in the phase
- heuristic runner dropped a stale view and added a post-drift useful one
- final hard-task score improved after adaptation

Final observed values from the successful hard run:

- final phase score: `0.5883`
- episode score: `0.5491`

That confirms:

- state transitions work
- drift logic works
- action execution works
- budget enforcement works
- reward and score update correctly

## 9. Current strengths of the implementation

- The environment now has a strong core design, not just scaffolding.
- The task progression is meaningful.
- The hard task is genuinely different, not just a larger version of easy.
- The state is compact but decision-relevant.
- The reward is dense and deterministic.
- The workload/candidate setup is realistic enough for experimentation.
- Local end-to-end execution works.

## 10. Known limitations / important notes

### 1. Full SQL rewriting is not implemented

This is intentional for now.

The current implementation uses:

- real SQL templates
- real DuckDB materializations
- deterministic benefit lookup for grading

instead of live AST-based query substitution.

This is acceptable for experimentation and probably the right choice at this stage.

### 2. Reward shaping can still be improved

The current reward works, but the hard-task adaptation policy can still be made cleaner by:

- rewarding timely drops more strongly
- penalizing stale capacity occupancy more explicitly
- possibly including explicit drift-recovery bonus

### 3. The heuristic runner is only a local test tool

It is useful for smoke testing, but it is not the final benchmark inference script.

### 4. Packaging and deployment files exist but are not the current focus

Some packaging scaffolding was added earlier, but the current priority should remain:

- environment quality
- task design
- reward quality
- state quality

not Docker/HF deployment polish.

## 11. Recommended next steps

If someone is taking over now, the best next moves are:

### Highest priority

1. Tune the hard-task reward shaping.
2. Improve candidate sizing / cost realism if needed.
3. Test all 3 tasks carefully, not just hard.
4. Add a stronger baseline policy or LLM baseline.

### Medium priority

1. Improve the heuristic drop policy in the local runner.
2. Add more misleading but realistic low-value candidates.
3. Add tests around:
   - invalid actions
   - budget overflow
   - drift transition
   - normalized score bounds

### Later

1. Consider conservative `sqlglot`-based exact rewrite matching.
2. Build the final hackathon `inference.py`.
3. Return to deployment and validation only after the mechanics feel solid.

## 12. Exact files to inspect first when taking over

In order:

1. [server/data_gen.py](/Users/vsingh/Documents/OpenEnv/OpenEnv/data_warehouse_env/server/data_gen.py)
2. [server/duckdb_state.py](/Users/vsingh/Documents/OpenEnv/OpenEnv/data_warehouse_env/server/duckdb_state.py)
3. [server/app.py](/Users/vsingh/Documents/OpenEnv/OpenEnv/data_warehouse_env/server/app.py)
4. [server/models.py](/Users/vsingh/Documents/OpenEnv/OpenEnv/data_warehouse_env/server/models.py)
5. [examples/data_warehouse_inference.py](/Users/vsingh/Documents/OpenEnv/OpenEnv/examples/data_warehouse_inference.py)

## 13. Quick local run recipe

If the next person wants to continue immediately:

```bash
cd /Users/vsingh/Documents/OpenEnv/OpenEnv
python3.11 -m venv .venv_data_warehouse
.venv_data_warehouse/bin/pip install duckdb fastapi uvicorn requests pydantic sqlglot fastmcp
PYTHONPATH=src .venv_data_warehouse/bin/python data_warehouse_env/server/data_gen.py
PYTHONPATH=src .venv_data_warehouse/bin/python -m uvicorn data_warehouse_env.server.app:app --host 127.0.0.1 --port 8000
```

Then in another terminal:

```bash
DATA_WAREHOUSE_TASK_ID=hard python3.11 examples/data_warehouse_inference.py
```

## 14. Bottom line

The project has moved from “scaffold” to “working experimental environment”.

The important shift is that the environment now has:

- a real warehouse dataset
- meaningful tasks
- dynamic state
- deterministic scoring
- functioning materialization and drop mechanics
- a tested local execution path

The next engineer should treat the core environment as real and refine it, not rebuild it from scratch.
