import json
import os
import duckdb

BASE_DIR = os.path.dirname(__file__)
SPIDER_DIR = os.path.join(BASE_DIR, "../../../spider_data")

TASKS = {
    "easy": {"db_name": "concert_singer", "budget_mb": 5.0},
    "medium": {"db_name": "car_1", "budget_mb": 10.0},
    "hard": {"db_name": "flight_2", "budget_mb": 20.0}
}

def build_task_db(task_id: str, config: dict):
    db_name = config["db_name"]
    sqlite_path = os.path.join(SPIDER_DIR, "database", db_name, f"{db_name}.sqlite")
    
    if not os.path.exists(sqlite_path):
        print(f"Skipping {task_id}: SQLite DB {sqlite_path} not found.")
        return
    
    duckdb_path = os.path.join(BASE_DIR, f"{task_id}_base.duckdb")
    if os.path.exists(duckdb_path):
        os.remove(duckdb_path)
        
    con = duckdb.connect(duckdb_path)
    
    # Enable SQLite scanner and import
    con.execute("INSTALL sqlite;")
    con.execute("LOAD sqlite;")
    
    con.execute(f"CALL sqlite_attach('{sqlite_path}');")
    
    # Load Workload
    spider_data = []
    with open(os.path.join(SPIDER_DIR, "train_spider.json"), "r") as f:
        spider_data.extend(json.load(f))
    with open(os.path.join(SPIDER_DIR, "dev.json"), "r") as f:
        spider_data.extend(json.load(f))
        
    queries = [q["query"].replace("\"", "'") for q in spider_data if q["db_id"] == db_name]
    
    unique_queries = list(set(queries))
    if len(unique_queries) > 50:
        unique_queries = unique_queries[:50]
        
    con.execute("CREATE TABLE env_workload (query_id INT, query_text TEXT, frequency INT, baseline_cost DOUBLE)")
    for i, q in enumerate(unique_queries):
        try:
            # We enforce profiling tokens natively
            plan_json = con.execute(f"PRAGMA enable_profiling='json'; EXPLAIN ANALYZE {q}").fetchone()[1]
            cost = json.loads(plan_json)["timing"] if plan_json else 10.0
        except Exception:
            cost = 10.0
            
        freq = (i % 5) + 1
        con.execute("INSERT INTO env_workload VALUES (?, ?, ?, ?)", (i+1, q, freq, cost))
        
    # Config DB
    con.execute("CREATE TABLE env_config (db_domain TEXT, task_id TEXT, budget_mb DOUBLE)")
    con.execute("INSERT INTO env_config VALUES (?, ?, ?)", (db_name, task_id, config["budget_mb"]))
    
    # Derived Tables Tracking
    con.execute("CREATE SCHEMA IF NOT EXISTS derived;")
    con.execute("CREATE TABLE env_derived (table_name TEXT, estimated_mb DOUBLE)")
    
    # Ledger Tracking
    con.execute("CREATE TABLE env_ledger (query_id INT, original_cost DOUBLE, new_cost DOUBLE, savings DOUBLE)")
    
    con.close()
    print(f"Generated task {task_id} with {len(unique_queries)} queries.")

if __name__ == "__main__":
    for task_id, config in TASKS.items():
        build_task_db(task_id, config)