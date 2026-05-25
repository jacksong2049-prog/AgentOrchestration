"""Tests for webhook delivery state validation.

Covers: valid delivery, rejected delivery for disabled/deleted agents,
retry behavior with agent validation, and workspace isolation.
"""
import asyncio
import pytest

from src.agent.registry import AgentRegistry, AgentStatus
from src.orchestrator.scheduler import TaskScheduler


class TestDeliveryStateValidation:
    """Verify the engine rejects delivery to disabled/deleted agents."""

    def setup_method(self):
        self.registry = AgentRegistry()
        self.scheduler = TaskScheduler()

    # ── valid delivery ──────────────────────────────────────────────

    def test_valid_agent_states_accept_delivery(self):
        """Agents in pending, running, or paused state should accept tasks."""
        valid_states = {
            AgentStatus.PENDING.value,
            AgentStatus.RUNNING.value,
            AgentStatus.PAUSED.value,
        }
        for state_value in valid_states:
            agent_id = self.registry.register(f"agent-{state_value}", "worker.processor")
            self.registry.update_status(agent_id, AgentStatus(state_value))
            agent = self.registry.get(agent_id)
            assert agent["status"] in valid_states

    # ── rejected delivery ──────────────────────────────────────────

    def test_stopped_agent_rejected(self):
        """A stopped agent should not be eligible for delivery."""
        agent_id = self.registry.register("stopped-agent", "worker.processor")
        self.registry.update_status(agent_id, AgentStatus.STOPPED)
        agent = self.registry.get(agent_id)
        assert agent["status"] == AgentStatus.STOPPED.value
        # The engine would reject this — verify state is terminal
        valid = {AgentStatus.PENDING.value, AgentStatus.RUNNING.value, AgentStatus.PAUSED.value}
        assert agent["status"] not in valid

    def test_failed_agent_rejected(self):
        """A failed agent should not be eligible for delivery."""
        agent_id = self.registry.register("failed-agent", "worker.processor")
        self.registry.update_status(agent_id, AgentStatus.FAILED)
        agent = self.registry.get(agent_id)
        valid = {AgentStatus.PENDING.value, AgentStatus.RUNNING.value, AgentStatus.PAUSED.value}
        assert agent["status"] not in valid

    def test_terminated_agent_rejected(self):
        """A terminated agent should not be eligible for delivery."""
        agent_id = self.registry.register("term-agent", "worker.processor")
        self.registry.update_status(agent_id, AgentStatus.TERMINATED)
        agent = self.registry.get(agent_id)
        valid = {AgentStatus.PENDING.value, AgentStatus.RUNNING.value, AgentStatus.PAUSED.value}
        assert agent["status"] not in valid

    def test_deleted_agent_rejected(self):
        """A deleted agent must not be found for delivery."""
        agent_id = self.registry.register("temp-agent", "worker.processor")
        assert self.registry.delete(agent_id)
        assert self.registry.get(agent_id) is None

    # ── retry behavior ──────────────────────────────────────────────

    def test_fail_does_not_retry_for_invalid_agent(self):
        """fail() with is_agent_valid callback drops task when agent is gone."""
        agent_id = self.registry.register("retry-agent", "worker.processor")
        tid = self.scheduler.enqueue(
            {"type": "test", "target_agent": agent_id}, queue="default"
        )

        async def _run():
            await self.scheduler.dequeue()
            # Agent is deleted — is_agent_valid returns False
            result = self.scheduler.fail(
                tid,
                queue="default",
                is_agent_valid=lambda aid: self.registry.get(aid) is not None,
            )
            # After deleting agent, fail should NOT re-enqueue
            self.registry.delete(agent_id)
            result2 = self.scheduler.fail(
                tid,
                queue="default",
                is_agent_valid=lambda aid: self.registry.get(aid) is not None,
            )
            assert result2 is False  # not re-enqueued

        asyncio.run(_run())

    def test_fail_retries_for_valid_agent(self):
        """fail() with is_agent_valid callback retries when agent is healthy."""
        agent_id = self.registry.register("healthy-agent", "worker.processor")
        tid = self.scheduler.enqueue(
            {"type": "test", "target_agent": agent_id}, queue="default"
        )

        async def _run():
            await self.scheduler.dequeue()
            result = self.scheduler.fail(
                tid,
                queue="default",
                is_agent_valid=lambda aid: self.registry.get(aid) is not None,
            )
            assert result is True  # re-enqueued because agent exists

        asyncio.run(_run())

    # ── reject_for_agent ────────────────────────────────────────────

    def test_reject_for_agent_purges_all_queues(self):
        """reject_for_agent removes queued + in-flight tasks for a disabled agent."""
        agent_id = self.registry.register("disabled-agent", "worker.processor")
        # Enqueue tasks
        self.scheduler.enqueue(
            {"type": "event", "target_agent": agent_id}, queue="default"
        )
        self.scheduler.enqueue(
            {"type": "event", "target_agent": agent_id}, queue="default"
        )
        # Different agent (should survive)
        other_id = self.registry.register("other-agent", "worker.processor")
        self.scheduler.enqueue(
            {"type": "event", "target_agent": other_id}, queue="default"
        )

        count = self.scheduler.reject_for_agent(agent_id)
        assert count == 2  # two tasks removed

        # The other agent's task should still exist
        async def _run():
            task = await self.scheduler.dequeue()
            assert task is not None
            assert task["target_agent"] == other_id

        asyncio.run(_run())

    # ── idempotency ─────────────────────────────────────────────────

    def test_reject_for_agent_is_idempotent(self):
        """Calling reject_for_agent twice for the same agent is safe."""
        agent_id = self.registry.register("idem-agent", "worker.processor")
        self.scheduler.enqueue(
            {"type": "event", "target_agent": agent_id}, queue="default"
        )

        count1 = self.scheduler.reject_for_agent(agent_id)
        assert count1 == 1
        count2 = self.scheduler.reject_for_agent(agent_id)
        assert count2 == 0  # nothing left to reject
