import pytest
from src.agent.registry import AgentRegistry, AgentStatus, DuplicateExternalIdError


class TestAgentRegistry:
    def setup_method(self):
        self.registry = AgentRegistry()

    def test_register_agent(self):
        agent_id = self.registry.register("test-agent", "worker.processor")
        assert agent_id is not None
        assert self.registry.count() == 1

    def test_get_agent(self):
        agent_id = self.registry.register("test-agent", "worker.processor")
        agent = self.registry.get(agent_id)
        assert agent is not None
        assert agent["name"] == "test-agent"
        assert agent["type"] == "worker.processor"

    def test_get_nonexistent_agent(self):
        agent = self.registry.get("nonexistent-id")
        assert agent is None

    def test_list_agents(self):
        self.registry.register("agent-1", "worker.processor")
        self.registry.register("agent-2", "worker.analyzer")
        self.registry.register("agent-3", "monitor.watcher")
        assert len(self.registry.list()) == 3

    def test_list_agents_by_group(self):
        self.registry.register("agent-1", "worker.processor")
        self.registry.register("agent-2", "monitor.watcher")
        workers = self.registry.list(group="worker")
        assert len(workers) == 1

    def test_update_status(self):
        agent_id = self.registry.register("test-agent", "worker.processor")
        assert self.registry.update_status(agent_id, AgentStatus.RUNNING)
        agent = self.registry.get(agent_id)
        assert agent["status"] == "running"

    def test_delete_agent(self):
        agent_id = self.registry.register("test-agent", "worker.processor")
        assert self.registry.delete(agent_id)
        assert self.registry.count() == 0

    def test_delete_nonexistent_agent(self):
        assert not self.registry.delete("nonexistent-id")

    # --- External ID uniqueness tests ---

    def test_register_with_external_id(self):
        agent_id = self.registry.register(
            "sa-bot", "service.account", external_id="ext-001"
        )
        agent = self.registry.get(agent_id)
        assert agent["external_id"] == "ext-001"

    def test_reject_duplicate_external_id(self):
        self.registry.register("sa-bot-1", "service.account", external_id="ext-001")
        with pytest.raises(DuplicateExternalIdError):
            self.registry.register(
                "sa-bot-2", "service.account", external_id="ext-001"
            )

    def test_allow_reuse_after_delete(self):
        """Disabled/terminated accounts allow external_id reuse."""
        agent_id = self.registry.register(
            "sa-bot", "service.account", external_id="ext-001"
        )
        # Delete the agent
        self.registry.delete(agent_id)
        # Now should be able to reuse the external_id
        new_id = self.registry.register(
            "sa-bot-v2", "service.account", external_id="ext-001"
        )
        agent = self.registry.get(new_id)
        assert agent["external_id"] == "ext-001"

    def test_allow_reuse_after_terminate(self):
        """Terminated accounts allow external_id reuse."""
        agent_id = self.registry.register(
            "sa-bot", "service.account", external_id="ext-001"
        )
        self.registry.update_status(agent_id, AgentStatus.TERMINATED)
        # Now should be able to reuse
        new_id = self.registry.register(
            "sa-bot-v2", "service.account", external_id="ext-001"
        )
        agent = self.registry.get(new_id)
        assert agent["external_id"] == "ext-001"

    def test_unique_external_ids_across_types(self):
        """External IDs must be unique regardless of agent type."""
        self.registry.register("sa-1", "service.account", external_id="ext-001")
        with pytest.raises(DuplicateExternalIdError):
            self.registry.register("sa-2", "worker.processor", external_id="ext-001")

    def test_register_without_external_id(self):
        """Agents without external_id should work normally."""
        agent_id = self.registry.register("sa-bot", "service.account")
        agent = self.registry.get(agent_id)
        assert agent["external_id"] is None
        # Should allow multiple agents without external_id
        agent_id2 = self.registry.register("sa-bot-2", "service.account")
        assert self.registry.count() == 2

    def test_update_preserves_external_id(self):
        """Status updates should not affect external_id."""
        agent_id = self.registry.register(
            "sa-bot", "service.account", external_id="ext-001"
        )
        self.registry.update_status(agent_id, AgentStatus.RUNNING)
        agent = self.registry.get(agent_id)
        assert agent["external_id"] == "ext-001"
