# Copyright (c) Meta Platforms, Inc. and affiliates.
# All rights reserved.

from openenv.core.env_server.types import Action, Observation
from pydantic import Field, BaseModel
from typing import List, Optional, Any, Dict
from enum import Enum

class ActionType(str, Enum):
    RETRIEVE_QUERY_LOG = "retrieve_query_log" # NOVELTY: Query log mining
    INSPECT_SCHEMA = "inspect_schema"
    INSPECT_STORAGE = "inspect_storage"
    EXECUTE_READ_QUERY = "execute_read_query"
    PROFILE_QUERY = "profile_query"
    CREATE_DERIVED_TABLE = "create_derived_table"
    DROP_DERIVED_TABLE = "drop_derived_table"
    CREATE_INDEX = "create_index"
    DROP_INDEX = "drop_index"
    CLUSTER_TABLE = "cluster_table"
    ANALYZE_TABLE = "analyze_table"
    EVALUATE_WORKLOAD = "evaluate_workload"
    SUBMIT = "submit"

class SchemaOptAction(Action):
    action_type: ActionType = Field(..., description="The action to perform.")
    sort_by: Optional[str] = Field(None, description="For retrieve_query_log: 'cost', 'frequency', or 'total_time'.")
    table_names: Optional[List[str]] = Field(None, description="For inspect_schema/inspect_storage/analyze_table.")
    sql_query: Optional[str] = Field(None, description="For execute_read_query and create_derived_table.")
    table_name: Optional[str] = Field(None, description="Target table for changes.")
    column_names: Optional[List[str]] = Field(None, description="Columns for index or clustering.")
    index_name: Optional[str] = Field(None, description="Name for the new index.")
    query_id: Optional[int] = Field(None, description="For profile_query.")

class WorkloadQuery(BaseModel):
    query_id: int
    text: str
    frequency: int
    baseline_cost: float

class DerivedObject(BaseModel):
    object_type: str # 'table' or 'index'
    name: str
    target: str
    estimated_mb: float

class RewriteLedgerEntry(BaseModel):
    query_id: int
    original_cost: float
    new_cost: float
    savings: float

class SchemaOptObservation(Observation):
    step_number: int = Field(default=0)
    max_steps: int = Field(default=30)
    
    database_domain: str = Field(...)
    total_budget_mb: float = Field(...)
    used_budget_mb: float = Field(default=0.0)
    
    # Hide the full workload by default. Force agent to query the log!
    derived_objects: List[DerivedObject] = Field(default_factory=list)
    rewrite_ledger: List[RewriteLedgerEntry] = Field(default_factory=list)
    
    last_action_feedback: str = Field(default="")
    current_score: float = Field(default=0.0)
