# Data Warehouse Optimizer OpenEnv

This repository contains the cutting-edge structural optimization environment for DuckDB.
It allows testing LLMs as Elite Database Administrators to perform physical design tasks (Index creation, clustering, materialized views).

## Structure
- `data_warehouse_env/`: Internal server code, FastAPI endpoint, and DuckDB environment actions & states.
- `examples/data_warehouse_inference.py`: The benchmarking and inference execution sandbox using standard OpenAI SDK.
- `scripts/run_inference.sh`: The automated runner script.

## Running
```bash
export OPENAI_API_KEY="sk-..."
chmod +x scripts/run_inference.sh
./scripts/run_inference.sh
```
