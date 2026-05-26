"""
Agent Registry — Manages agent lifecycle and metadata.
"""

import json
import time
import uuid
from enum import Enum
from typing import Any, Dict, List, Optional


class AgentStatus(Enum):
    PENDING = "pending"
    RUNNING = "running"
    PAUSED = "paused"
    STOPPED = "stopped"
    FAILED = "failed"
    TERMINATED = "terminated"


class DuplicateExternalIdError(ValueError):
    """Raised when registering an agent with a duplicate external_id."""


class AgentRegistry:
    def __init__(self, storage_backend: str = "memory"):
        self.storage_backend = storage_backend
        self._agents: Dict[str, Dict[str, Any]] = {}
        self._index: Dict[str, List[str]] = {}
        self._external_ids: Dict[str, str] = {}  # external_id → agent_id mapping

    def _is_active(self, status: str) -> bool:
        """Check if an agent status is considered active (not terminated/disabled)."""
        return status not in (AgentStatus.TERMINATED.value,)

    def _validate_external_id(self, external_id: str) -> None:
        """Validate that external_id is unique among active agents.
        
        Raises DuplicateExternalIdError if a duplicate is found.
        Disabled/terminated accounts allow reuse as per documented rules.
        """
        if external_id is None:
            return
        existing_agent_id = self._external_ids.get(external_id)
        if existing_agent_id is not None:
            existing = self._agents.get(existing_agent_id)
            if existing and self._is_active(existing.get("status", "")):
                raise DuplicateExternalIdError(
                    f"External ID '{external_id}' is already in use by active agent "
                    f"'{existing_agent_id}' (status: {existing.get('status')})"
                )
            # If existing is terminated/disabled, allow reuse — update mapping
            self._external_ids.pop(external_id, None)

    def register(
        self,
        name: str,
        agent_type: str,
        config: Optional[Dict] = None,
        external_id: Optional[str] = None,
    ) -> str:
        self._validate_external_id(external_id)

        agent_id = str(uuid.uuid4())
        timestamp = time.time()
        self._agents[agent_id] = {
            "id": agent_id,
            "name": name,
            "type": agent_type,
            "status": AgentStatus.PENDING.value,
            "config": config or {},
            "external_id": external_id,
            "created_at": timestamp,
            "updated_at": timestamp,
            "version": "1.0.0",
            "metrics": {"tasks_completed": 0, "errors": 0, "uptime": 0},
        }
        group = agent_type.split(".")[0]
        if group not in self._index:
            self._index[group] = []
        self._index[group].append(agent_id)
        if external_id is not None:
            self._external_ids[external_id] = agent_id
        return agent_id

    def get(self, agent_id: str) -> Optional[Dict[str, Any]]:
        return self._agents.get(agent_id)

    def list(
        self, status: Optional[AgentStatus] = None, group: Optional[str] = None
    ) -> List[Dict[str, Any]]:
        agents = self._agents.values()
        if status:
            agents = [a for a in agents if a["status"] == status.value]
        if group:
            agent_ids = self._index.get(group, [])
            agents = [a for a in agents if a["id"] in agent_ids]
        return list(agents)

    def update_status(self, agent_id: str, status: AgentStatus) -> bool:
        if agent_id not in self._agents:
            return False
        self._agents[agent_id]["status"] = status.value
        self._agents[agent_id]["updated_at"] = time.time()
        return True

    def delete(self, agent_id: str) -> bool:
        if agent_id not in self._agents:
            return False
        agent = self._agents.pop(agent_id)
        group = agent["type"].split(".")[0]
        if group in self._index and agent_id in self._index[group]:
            self._index[group].remove(agent_id)
        # Clean up external_id mapping
        ext_id = agent.get("external_id")
        if ext_id is not None and self._external_ids.get(ext_id) == agent_id:
            self._external_ids.pop(ext_id, None)
        return True

    def count(self) -> int:
        return len(self._agents)
