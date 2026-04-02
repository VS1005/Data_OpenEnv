#!/usr/bin/env bash
# Startup script for testing Data Warehouse Schema Optimizer Inference

# 1. Ensure databases are generated
cd /Users/vsingh/Documents/OpenEnv/OpenEnv/data_warehouse_env/server
python data_gen.py

# 2. Start the Uvicorn Environment Server in the background
echo "Starting OpenEnv FastAPI Server on Port 8000..."
PYTHONPATH=/Users/vsingh/Documents/OpenEnv/OpenEnv/src:/Users/vsingh/Documents/OpenEnv/OpenEnv python -m uvicorn data_warehouse_env.server.app:app --host 127.0.0.1 --port 8000 &
SERVER_PID=$!

# Wait for server to boot up
sleep 3

# 3. Run Inference
echo "Booting GPT-4 Inference Sandbox..."
cd /Users/vsingh/Documents/OpenEnv/OpenEnv
export OPENAI_API_KEY="${OPENAI_API_KEY:-your-api-key-here}"
python examples/data_warehouse_inference.py

# Cleanup Server
echo "Killing Server..."
kill $SERVER_PID
