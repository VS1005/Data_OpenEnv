import duckdb
import os
import shutil
import json
from typing import List, Dict, Any, Tuple
from data_warehouse_env.server.query_rewriter import QueryRewriter

class DuckDBStateWrapper:
    def __init__(self, task_id: str = "easy"):
        self.base_db_path = os.path.join(os.path.dirname(__file__), f"{task_id}_base.duckdb")
        self.active_db_path = os.path.join(os.path.dirname(__file__), f"active_{task_id}_env.duckdb")
        self.con = None
        self.rewriter = QueryRewriter()

    def reset_db(self):
        if self.con:
            self.con.close()
            self.con = None
            
        if os.path.exists(self.active_db_path):
            os.remove(self.active_db_path)
            
        if not os.path.exists(self.base_db_path):
            raise FileNotFoundError(f"Base DB {self.base_db_path} not found. Run data_gen.py first.")
            
        shutil.copy2(self.base_db_path, self.active_db_path)
        self.con = duckdb.connect(self.active_db_path)
    
    def get_config(self) -> Dict[str, Any]:
        row = self.con.execute("SELECT db_domain, budget_mb FROM env_config").fetchone()
        return {"database_domain": row[0], "total_budget_mb": row[1]}
        
    def get_used_budget(self) -> float:
        row = self.con.execute("SELECT sum(estimated_mb) FROM env_derived").fetchone()
        return float(row[0]) if row[0] is not None else 0.0

    def get_derived_objects(self) -> List[Dict[str, Any]]:
        try:
            # We track whether it's an index or table in the 'object_type' column
            rows = self.con.execute("SELECT object_type, name, target, estimated_mb FROM env_derived").fetchall()
            return [{"object_type": r[0], "name": r[1], "target": r[2], "estimated_mb": r[3]} for r in rows]
        except Exception:
            return []

    def get_workload(self) -> List[Dict[str, Any]]:
        rows = self.con.execute("SELECT query_id, query_text, frequency, baseline_cost FROM env_workload").fetchall()
        return [{"query_id": r[0], "text": r[1], "frequency": r[2], "baseline_cost": r[3]} for r in rows]

    def get_ledger(self) -> List[Dict[str, Any]]:
        rows = self.con.execute("SELECT query_id, original_cost, new_cost, savings FROM env_ledger").fetchall()
        return [{"query_id": r[0], "original_cost": r[1], "new_cost": r[2], "savings": r[3]} for r in rows]

    def _execute_plan(self, query: str) -> float:
        try:
            plan_json = self.con.execute(f"PRAGMA enable_profiling='json'; EXPLAIN ANALYZE {query}").fetchone()[1]
            return float(json.loads(plan_json)["timing"])
        except Exception:
            return 9999.0

    def execute_action(self, action: Dict[str, Any]) -> str:
        """Returns action feedback message"""
        try:
            a_type = action["action_type"]
            
            if a_type == "retrieve_query_log":
                # Agent retrieves logs sorted by different metrics to mimic real DBA dashboards
                sort_by = action.get("sort_by", "total_time")
                workload = self.get_workload()
                
                # Default "total_time" means frequency * baseline_cost
                if sort_by == "cost":
                    workload.sort(key=lambda x: x["baseline_cost"], reverse=True)
                elif sort_by == "frequency":
                    workload.sort(key=lambda x: x["frequency"], reverse=True)
                else:
                    workload.sort(key=lambda x: x["frequency"] * x["baseline_cost"], reverse=True)
                
                res = f"Query Log (Sorted by {sort_by}):\n"
                for w in workload[:10]: # Return top 10 bottlenecks
                    total_time = w["frequency"] * w["baseline_cost"]
                    res += f"- QID: {w['query_id']} | Freq: {w['frequency']} | Avg Cost: {w['baseline_cost']:.4f}s | Total Time Impact: {total_time:.4f}s\n  SQL: {w['text']}\n"
                return res + "\nHint: Look closely at the exact JOINs and WHERE clauses in these bottlenecks."

            elif a_type == "inspect_schema":
                tables_to_inspect = action.get("table_names", [])
                if not tables_to_inspect:
                    tabs = self.con.execute("SHOW TABLES").fetchall()
                    return "Tables: " + ", ".join([t[0] for t in tabs if not t[0].startswith("env_")])
                res = ""
                for t in tables_to_inspect:
                    schema = self.con.execute(f"DESCRIBE {t}").fetchall()
                    res += f"Table {t} schema: " + str(schema) + "\n"
                return res

            elif a_type == "inspect_storage":
                tables_to_inspect = action.get("table_names", [])
                if not tables_to_inspect:
                    return "Error: Provide table_names to inspect storage statistics."
                res = "STORAGE INFO (DuckDB Zone Maps & Compression):\n"
                for t in tables_to_inspect:
                    try:
                        storage = self.con.execute(f"PRAGMA storage_info('{t}')").df()
                        zone_maps = storage[['column_name', 'segment_type', 'compression', 'stats']].to_dict('records')
                        res += f"--- {t} Zone Maps ---\n"
                        for z in zone_maps:
                            res += f"{z['column_name']} | Type: {z['segment_type']} | Comp: {z['compression']} | Stats: {z['stats'][:100]}\n"
                    except Exception as e:
                        res += f"Could not pull storage info for {t}: {e}\n"
                return res

            elif a_type == "execute_read_query":
                sql = action.get("sql_query")
                if "CREATE" in sql.upper() or "DROP" in sql.upper() or "INSERT" in sql.upper() or "UPDATE" in sql.upper():
                    return "Error: execute_read_query is only for SELECT statements."
                res = self.con.execute(f"SELECT * FROM ({sql}) LIMIT 10").fetchall()
                return f"Query returned (max 10 rows): {str(res)}"

            elif a_type == "create_index":
                tname = action.get("table_name")
                cols = action.get("column_names")
                iname = action.get("index_name")
                if not all([tname, cols, iname]):
                    return "Error: Missing parameters."
                col_str = ", ".join(cols)
                self.con.execute(f"CREATE INDEX {iname} ON {tname}({col_str})")
                rows = self.con.execute(f"SELECT COUNT(*) FROM {tname}").fetchone()[0]
                est_mb = (rows * 16) / 1024.0 / 1024.0
                self.con.execute("CREATE TABLE IF NOT EXISTS env_derived (object_type TEXT, name TEXT, target TEXT, estimated_mb DOUBLE)")
                self.con.execute(f"INSERT INTO env_derived VALUES ('index', '{iname}', '{tname}', {est_mb})")
                return f"Created ART index '{iname}'. Payload: {est_mb:.4f}MB."

            elif a_type == "drop_index":
                iname = action.get("index_name")
                if not iname: return "Error: Missing index_name."
                self.con.execute(f"DROP INDEX {iname}")
                self.con.execute("DELETE FROM env_derived WHERE name = ? AND object_type = 'index'", (iname,))
                return f"Dropped index '{iname}'."

            elif a_type == "cluster_table":
                tname = action.get("table_name")
                cols = action.get("column_names")
                if not all([tname, cols]): return "Error: Missing parameters."
                col_str = ", ".join(cols)
                self.con.execute(f"CREATE TABLE _tmp_cluster AS SELECT * FROM {tname} ORDER BY {col_str}")
                self.con.execute(f"DROP TABLE {tname}")
                self.con.execute(f"ALTER TABLE _tmp_cluster RENAME TO {tname}")
                return f"Physically reordered table {tname} on {col_str}."

            elif a_type == "analyze_table":
                tables = action.get("table_names", [])
                for t in tables:
                    self.con.execute(f"ANALYZE {t}")
                return f"Updated optimizer statistics for {', '.join(tables)}."

            elif a_type == "create_derived_table":
                tname = action.get("table_name")
                sql = action.get("sql_query")
                self.con.execute(f"CREATE TABLE {tname} AS ({sql})")
                
                size_res = self.con.execute("SELECT COUNT(*) FROM " + tname).fetchone()[0]
                col_cnt = len(self.con.execute(f"DESCRIBE {tname}").fetchall())
                est_mb = (size_res * col_cnt * 8) / (1024 * 1024.0)
                
                conf = self.get_config()
                used = self.get_used_budget()
                if used + est_mb > conf["total_budget_mb"]:
                    self.con.execute(f"DROP TABLE {tname}")
                    return f"Error: Size {est_mb:.2f}MB exceeds budget."
                    
                self.con.execute("CREATE TABLE IF NOT EXISTS env_derived (object_type TEXT, name TEXT, target TEXT, estimated_mb DOUBLE)")
                self.con.execute("INSERT INTO env_derived VALUES ('table', ?, '', ?)", (tname, est_mb))
                return f"Created derived table {tname} (Size: {est_mb:.4f}MB)"

            elif a_type == "drop_derived_table":
                tname = action.get("table_name")
                self.con.execute(f"DROP TABLE {tname}")
                self.con.execute("DELETE FROM env_derived WHERE name = ? AND object_type = 'table'", (tname,))
                return f"Dropped {tname}."

            elif a_type == "profile_query":
                qid = action.get("query_id")
                row = self.con.execute("SELECT query_text FROM env_workload WHERE query_id = ?", (qid,)).fetchone()
                if not row: return f"Query {qid} not found."
                q = row[0]
                
                # Apply rewriting if derived tables exist!
                derived = self.get_derived_objects()
                # Run rewriter
                q = self.rewriter.rewrite_query(q, derived)

                plan_json = self.con.execute(f"PRAGMA enable_profiling='json'; EXPLAIN ANALYZE {q}").fetchone()[1]
                try:
                    plan = json.loads(plan_json)
                    return f"Rewritten Query: {q}\nTiming: {plan.get('timing')} - Profile JSON:\n {plan_json[:800]}..."
                except:
                    return "Plan trace unavailable."

            elif a_type == "evaluate_workload":
                # Dynamically evaluates the ENTIRE workload based on current state (Indexes/Clustering/Rewrites)
                workload = self.get_workload()
                derived = self.get_derived_objects()
                total_savings = 0.0
                
                res_str = "Workload Evaluation Report:\n"
                
                for wq in workload:
                    orig_q = wq["text"]
                    # Optionally rewrite
                    new_q = self.rewriter.rewrite_query(orig_q, derived)
                    
                    bg_cost = float(wq["baseline_cost"])
                    freq = wq["frequency"]
                    
                    try:
                        # Verify Correctness against original hash
                        hash_orig = self.con.execute(f"SELECT list(hash(*)) FROM ({orig_q} ORDER BY ALL LIMIT 100)").fetchone()[0]
                        hash_new = self.con.execute(f"SELECT list(hash(*)) FROM ({new_q} ORDER BY ALL LIMIT 100)").fetchone()[0]
                        
                        if str(hash_orig) != str(hash_new):
                            res_str += f"Q{wq['query_id']}: Correctness Error (Results diverge).\n"
                            continue
                            
                        new_cost = self._execute_plan(new_q)
                        savings = (bg_cost - new_cost) * freq
                        
                        # Update ledger
                        ex_row = self.con.execute("SELECT query_id FROM env_ledger WHERE query_id = ?", (wq['query_id'],)).fetchone()
                        if not ex_row:
                            self.con.execute("INSERT INTO env_ledger VALUES (?, ?, ?, ?)", (wq['query_id'], bg_cost, new_cost, savings))
                        else:
                            self.con.execute("UPDATE env_ledger SET new_cost = ?, savings = ? WHERE query_id = ?", (new_cost, savings, wq['query_id']))
                            
                        res_str += f"Q{wq['query_id']}: Old: {bg_cost:.4f}s, New: {new_cost:.4f}s. Savings: +{savings:.4f}\n"
                        total_savings += savings
                    except Exception as e:
                        res_str += f"Q{wq['query_id']} Error: {str(e)}\n"
                        
                res_str += f"--- Total Validated Savings over workload: {total_savings:.4f} ---"
                return res_str

            elif a_type == "submit":
                return "Episode finalized."
                
            return "Unknown action type."
        except Exception as e:
            return f"Action Failed with internal Exception: {str(e)}"

    def dump_observation(self, step: int, max_st: int, last_feedback: str) -> Dict[str, Any]:
        conf = self.get_config()
        ledger = self.get_ledger()
        
        score = sum([row["savings"] for row in ledger if row["savings"] > 0])

        obs = {
            "step_number": step,
            "max_steps": max_st,
            "database_domain": conf["database_domain"],
            "total_budget_mb": conf["total_budget_mb"],
            "used_budget_mb": self.get_used_budget(),
            "derived_objects": self.get_derived_objects(),
            "rewrite_ledger": ledger,
            "last_action_feedback": last_feedback,
            "current_score": score
        }
        return obs

    def close(self):
        if self.con:
            self.con.close()
