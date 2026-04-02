from __future__ import annotations

try:
    from openenv.core.client_types import StepResult
    from openenv.core.env_client import EnvClient
    from openenv.core.env_server.types import State
except ImportError:
    from core.client_types import StepResult
    from core.env_client import EnvClient
    from core.env_server.types import State

from .models import DataWarehouseAction, DataWarehouseObservation


class DataWarehouseEnv(
    EnvClient[DataWarehouseAction, DataWarehouseObservation, State]
):
    """Typed HTTP client for the Data Warehouse OpenEnv environment."""

    def _step_payload(self, action: DataWarehouseAction) -> dict:
        return action.model_dump()

    def _parse_result(self, data: dict) -> StepResult[DataWarehouseObservation]:
        return StepResult(
            observation=DataWarehouseObservation(**data["observation"]),
            reward=data.get("reward"),
            done=data.get("done", False),
            info=data.get("info", {}),
        )

    def _parse_state(self, data: dict) -> State:
        return State(**data)
