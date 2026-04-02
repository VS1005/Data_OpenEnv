import os
import sys
import json
import requests
import argparse
from openai import OpenAI

# The local FastAPI OpenEnv server for Data Warehouse Optimizer
ENV_URL = "http://127.0.0.1:8000"

# --- THE ELITE DBA PROMPT ---
# Incorporating creativity, complexity, and strict JSON markdown compliance
SYSTEM_PROMPT = """You are an Elite Database Administrator (DBA) AI Agent.
Your mission is to perform cutting-edge backend optimizations on a high-throughput DuckDB Data Warehouse environment.

### The Objective
The system is suffering from performance bottlenecks due to a heavy read-only workload running on raw unoptimized tables.
Your goal is to maximize total execution time savings across the query workload while strictly respecting a limited memory cache budget for derived objects.

### The Agentic Workflow
1. **Discover Reality:** The full workload is hidden. You MUST call `retrieve_query_log` to observe the system's execution history. Sort by `total_time` or `latency` to discover the slow queries causing the bottlenecks.
2. **Inspect & Profile:** Call `inspect_schema` or `inspect_storage` on the offending tables to understand their makeup and layout (column types, DuckDB zone maps). Use `profile_query` to get exact EXPLAIN traces on problem queries.
3. **Execute Physical Design Optimizations (NOVEL):** 
   - Use `cluster_table` to physically rewrite the table row order on Disk, matching the most frequent `WHERE` or `JOIN` conditions, optimizing DuckDB's Zone Maps to skip massively unneeded data!
   - Use `create_index` to build Adaptive Radix Trees on high-selectivity columns. Memory costs will be deducted from your budget!
   - Use `analyze_table` to collect fresh optimizer statistics.
4. **Create Derived Views:** Use `create_derived_table` to pre-aggregate or pre-join repetitive heavy data sub-graphs. 
5. **Validate & Rollup:** Call `evaluate_workload` repeatedly to benchmark your current state against the un-optimized baseline. You will passively receive dense reward points if you lower the total execution time!

### Restrictions
- DuckDB requires exact column strings.
- Budget overflows via `create_index` or `create_derived_table` will result in failed actions. Use `drop_index` or `drop_derived_table` to reclaim space.
- The `evaluate_workload` action tests your optimized state exactly; it uses a dynamic AST query rewriter to map original queries to your new tables, keeping original table records unmutated!

### Action Schema
You must perform exactly ONE action per turn by returning a valid markdown JSON block matching the SchemaOptAction format.
{
  "action_type": "<action_string>",
  ...<other parameters>
}

**Valid Action Types & Parameters:**
- `retrieve_query_log` (Optional params: "sort_by" = "cost", "frequency", or "total_time")
- `inspect_schema` (Required params: "table_names" = ["tab1", "tab2"])
- `inspect_storage` (Required params: "table_names" = ["tab1", "tab2"])
- `profile_query` (Required params: "query_id")
- `create_index` (Required params: "index_name", "table_name", "column_names")
- `cluster_table` (Required params: "table_name", "column_names")
- `analyze_table` (Required params: "table_names")
- `create_derived_table` (Required params: "table_name", "sql_query")
- `evaluate_workload` (No params)
- `submit` (No params)

Example Generation:
```json
{
  "action_type": "retrieve_query_log",
  "sort_by": "total_time"
}
```
"""

def parse_json_action(text: str) -> dict:
    try:
        if "```json" in text:
            block = text.split("```json")[1].split("```")[0].strip()
        elif "```" in text:
            block = text.split("```")[1].strip()
        else:
            block = text.strip()
        return json.loads(block)
    except Exception as e:
        print(f"Failed to parse Action JSON. Defending with fallback. Error: {e}")
        return {"action_type": "retrieve_query_log", "sort_by": "total_time"}

def reset_env(difficulty: str) -> dict:
    resp = requests.post(f"{ENV_URL}/reset", json={"episode_id": difficulty})
    resp.raise_for_status()
    return resp.json()["observation"]

def step_env(action: dict) -> tuple[dict, float, bool, dict]:
    resp = requests.post(f"{ENV_URL}/step", json={"action": action})
    resp.raise_for_status()
    data = resp.json()
    return data["observation"], data["reward"], data["done"], data["info"]

def main():
    parser = argparse.ArgumentParser(description="Evaluate standard OpenAI LLM on Data Warehouse Agent Task.")
    parser.add_argument("--difficulty", choices=["easy", "medium", "hard"], default="easy", help="Dataset complexity.")
    parser.add_argument("--model", type=str, default="gpt-4o", help="OpenAI Model string.")
    
    args = parser.parse_args()
    
    OPENAI_API_KEY = os.getenv("OPENAI_API_KEY")
    if not OPENAI_API_KEY:
        print("Warning: Please set OPENAI_API_KEY environment variable. Exiting.")
        sys.exit(1)
        
    client = OpenAI(api_key=OPENAI_API_KEY)

    print(f"=== Starting Data Warehouse LLM Inference Benchmark ===")
    print(f"Difficulty: {args.difficulty.upper()} | Model: {args.model}")
    
    try:
        obs = reset_env(args.difficulty)
    except Exception as e:
        print(f"Error connecting to env server at {ENV_URL}: {e}")
        print("Make sure server is running!")
        sys.exit(1)
        
    done = False
    messages = [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user", "content": f"Environment Initialized (Map: {obs.get('database_domain')}). The workload is hidden from your observation state. Retrieve query logs to begin optimization.\\nInitial Observation: {json.dumps(obs, indent=2)}"}
    ]
    
    total_reward = 0.0
    step_num = 1
    
    print("\n--- BEGIN AGENT TRAJECTORY ---\n")
    while not done:
        print(f"\n[STEP {step_num}] LLM Thinking...")
        response = client.chat.completions.create(
            model=args.model,
            messages=messages,
            temperature=0.2,
        )
        
        llm_reply = response.choices[0].message.content
        messages.append({"role": "assistant", "content": llm_reply})
        
        action_dict = parse_json_action(llm_reply)
        action_name = action_dict.get('action_type', 'UNKNOWN')
        
        print(f"-> Agent Executed Action: \033[92m{action_name.upper()}\033[0m")
        if action_name == "create_index":
            print(f"   Target: {action_dict.get('index_name')} on {action_dict.get('table_name')} {action_dict.get('column_names')}")
        elif action_name == "cluster_table":
            print(f"   Target: Physical Zone Map clustering on {action_dict.get('table_name')} {action_dict.get('column_names')}")

        try:
            obs, reward, done, info = step_env(action_dict)
            total_reward += reward
            
            print(f"<- Component Reward: \033[93m+{reward:.4f}\033[0m  (Cumulative: {total_reward:.4f})")
            print(f"<- Delta Info (from DB Engine): {info.get('delta_score', 0.0)}")
            
            # Feed state back
            obs_str = f"Observation Feedback from Engine after {action_name}:\n================\n{obs.get('last_action_feedback')}\n================\nScore State: {obs.get('current_score')}"
            messages.append({"role": "user", "content": obs_str})
            step_num += 1
            
        except Exception as e:
            print(f"<- ! Environment Step Error: {e}")
            messages.append({"role": "user", "content": f"Action execution failed: {e}. Please correct your parameters and JSON payload and try again."})
            
    print("\n==================================================")
    print(f"🚀 TASK COMPLETED ({args.difficulty.upper()} LEVEL)")
    print(f"🚀 MODEL: {args.model}")
    print(f"🚀 TOTAL AGENT RL REWARD: {total_reward:.4f}")
    print(f"🚀 FINAL DATABASE EXECUTION SAVINGS SCORE: {obs.get('current_score'):.4f} seconds")
    print("==================================================")

if __name__ == "__main__":
    main()
