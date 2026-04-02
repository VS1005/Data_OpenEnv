import os
import re
from typing import Dict, Any, Tuple
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel

from openenv.core.env_server.types import (
    ResetRequest,
    ResetResponse,
    StepRequest,
)

from data_warehouse_env.server.models import (
    SchemaOptAction,
    SchemaOptObservation,
    ActionType
)
from data_warehouse_env.server.duckdb_state import DuckDBStateWrapper

app = FastAPI(title="Schema Optimization Environment (Spider Database)")

class EnvState:
    def __init__(self, task_id: str = "easy"):
        self.db = DuckDBStateWrapper(task_id=task_id)
        self.step_number = 0
        self.max_steps = 20
        self.last_action_feedback = ""
        self.previous_score = 0.0

env_state = None

@app.post("/reset", response_model=ResetResponse)
async def reset(request: ResetRequest) -> ResetResponse:
    global env_state
    task_id = request.episode_id if request.episode_id in ["easy", "medium", "hard"] else "easy"
    env_state = EnvState(task_id=task_id)
        
    env_state.db.reset_db()
    env_state.step_number = 0
    env_state.previous_score = 0.0
    env_state.last_action_feedback = "Environment initialized. Welcome Database Administrator."
    
    obs = env_state.db.dump_observation(
        step=env_state.step_number,
        max_st=env_state.max_steps,
        last_feedback=env_state.last_action_feedback
    )
    
    schema_obs = SchemaOptObservation(**obs)
    return ResetResponse(
        observation=schema_obs.model_dump(),
        reward=0.0,
        done=False
    )

@app.post("/step")
async def step(request: StepRequest) -> Dict[str, Any]:
    global env_state
    if env_state is None:
        raise HTTPException(status_code=400, detail="Environment not reset")

    try:
        action = SchemaOptAction(**request.action)
    except Exception as e:
        raise HTTPException(status_code=400, detail=f"Invalid action schema: {e}")

    env_state.step_number += 1
    reward = 0.0

    feedback = env_state.db.execute_action(action.model_dump())
    env_state.last_action_feedback = feedback
    
    # Dump new observation
    obs = env_state.db.dump_observation(
        step=env_state.step_number,
        max_st=env_state.max_steps,
        last_feedback=env_state.last_action_feedback
    )
    
    # Calculate step reward as the delta in total workload savings
    current_score = obs["current_score"]
    
    # Give a dense baseline reward for a successful evaluation run resulting in any savings 
    if action.action_type == ActionType.EVALUATE_WORKLOAD and "Total Validated Savings" in feedback:
        # Extract total savings from the feedback string
        match = re.search(r"Total Validated Savings over workload:\s+([-\d.]+)", feedback)
        if match:
            savings = float(match.group(1))
            if savings > 0.01:
                reward += 1.0 # Dense standard reward for finding a real optimization 
                
    # Also density reward for using the query log!
    if action.action_type == ActionType.RETRIEVE_QUERY_LOG:
        # It's good practice as a DBA to review logs before guessing.
        reward += 0.2
                
    # Also add the continuous mathematical delta between new optimization total vs old total
    delta = current_score - env_state.previous_score
    if delta > 0:
        reward += delta
        
    env_state.previous_score = current_score

    done = env_state.step_number >= env_state.max_steps or action.action_type == ActionType.SUBMIT
    schema_obs = SchemaOptObservation(**obs)
    
    return {
        "observation": schema_obs.model_dump(),
        "reward": float(reward),
        "done": done,
        "info": {"delta_score": delta}
    }

@app.get("/state")
async def state() -> Dict[str, Any]:
    global env_state
    if env_state is None:
        raise HTTPException(status_code=400, detail="Environment not reset")
    
    obs = env_state.db.dump_observation(
        step=env_state.step_number,
        max_st=env_state.max_steps,
        last_feedback=env_state.last_action_feedback
    )
    schema_obs = SchemaOptObservation(**obs)
    return {
        "observation": schema_obs.model_dump(),
        "attributes": {}
    }
