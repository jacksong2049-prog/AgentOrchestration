"""Task Scheduler — Priority-based task queuing and dispatch."""

import asyncio
import heapq
import logging
import time
from typing import Any, Callable, Dict, Optional
from uuid import uuid4

logger = logging.getLogger(__name__)


class PriorityQueue:
    def __init__(self):
        self._queue = []
        self._counter = 0

    def push(self, item: Any, priority: int = 0) -> None:
        heapq.heappush(self._queue, (-priority, self._counter, item))
        self._counter += 1

    def pop(self) -> Optional[Any]:
        if self._queue:
            return heapq.heappop(self._queue)[2]
        return None

    def peek(self) -> Optional[Any]:
        if self._queue:
            return self._queue[0][2]
        return None

    def __len__(self) -> int:
        return len(self._queue)

    def remove_for_agent(self, agent_id: str) -> int:
        """Remove all tasks targeting a specific agent. Returns count removed."""
        before = len(self._queue)
        self._queue = [
            entry for entry in self._queue
            if entry[2].get("target_agent") != agent_id
        ]
        heapq.heapify(self._queue)
        return before - len(self._queue)


class TaskScheduler:
    def __init__(self):
        self._queues: Dict[str, PriorityQueue] = {}
        self._scheduled: Dict[str, float] = {}
        self._in_flight: Dict[str, Dict] = {}
        self._max_retries = 3

    def enqueue(self, task: Dict, queue: str = "default", priority: int = 0) -> str:
        task_id = str(uuid4())
        task["id"] = task_id
        task["enqueued_at"] = time.time()
        task["retries"] = 0

        if queue not in self._queues:
            self._queues[queue] = PriorityQueue()
        self._queues[queue].push(task, priority)
        return task_id

    def schedule(self, task: Dict, delay: float, queue: str = "default", priority: int = 0) -> str:
        task_id = str(uuid4())
        task["id"] = task_id
        self._scheduled[task_id] = time.time() + delay
        return task_id

    async def dequeue(self, queue: str = "default", timeout: float = 1.0) -> Optional[Dict]:
        now = time.time()
        expired = [tid for tid, t in self._scheduled.items() if t <= now]
        for tid in expired:
            task = self._scheduled.pop(tid)
            if task:
                self.enqueue(task, queue)

        if queue in self._queues and len(self._queues[queue]) > 0:
            task = self._queues[queue].pop()
            if task:
                self._in_flight[task["id"]] = task
                return task
        return None

    def complete(self, task_id: str) -> bool:
        return self._in_flight.pop(task_id, None) is not None

    def fail(
        self,
        task_id: str,
        queue: str = "default",
        is_agent_valid: Optional[Callable[[str], bool]] = None,
    ) -> bool:
        """Mark a task as failed. Retries if under max and agent is still valid.

        Args:
            task_id: The task that failed.
            queue: Queue to re-enqueue into.
            is_agent_valid: Optional callback(agent_id) -> bool. If provided and
                returns False, the task is NOT re-enqueued (dropped permanently).
                This prevents retrying events for disabled/deleted endpoints.
        """
        task = self._in_flight.pop(task_id, None)
        if task:
            task["retries"] += 1
            if task["retries"] < self._max_retries:
                agent_id = task.get("target_agent")
                if is_agent_valid is not None and agent_id is not None:
                    if not is_agent_valid(agent_id):
                        logger.warning(
                            f"Dropping task {task_id}: agent {agent_id} is no longer valid"
                        )
                        return False
                self.enqueue(task, queue, priority=task.get("priority", 0))
                return True
        return False

    def reject_for_agent(self, agent_id: str) -> int:
        """Reject all queued and scheduled tasks for a specific agent.

        This should be called when an endpoint is disabled, stopped, or deleted
        to prevent queued events from being delivered.

        Returns total count of rejected tasks.
        """
        count = 0
        # Reject from all queues
        for pq in self._queues.values():
            count += pq.remove_for_agent(agent_id)
        # Reject from scheduled
        to_remove = []
        for tid, task in list(self._scheduled.items()):
            if isinstance(task, dict) and task.get("target_agent") == agent_id:
                to_remove.append(tid)
        for tid in to_remove:
            self._scheduled.pop(tid, None)
            count += 1
        # Reject from in-flight (will fail without retry)
        for tid, task in list(self._in_flight.items()):
            if task.get("target_agent") == agent_id:
                self._in_flight.pop(tid, None)
                count += 1
        return count
