from __future__ import annotations

from coordination.models import TaskState


ALLOWED_TRANSITIONS: dict[TaskState, set[TaskState]] = {
    TaskState.PROPOSED: {TaskState.REQUESTED, TaskState.SCHEDULED, TaskState.COMPLETED, TaskState.CANCELLED},
    TaskState.REQUESTED: {
        TaskState.SCHEDULED,
        TaskState.COMPLETED,
        TaskState.BLOCKED,
        TaskState.NEEDS_CLARIFICATION,
        TaskState.WRONG_RECIPIENT,
        TaskState.CANCELLED,
    },
    TaskState.SCHEDULED: {TaskState.COMPLETED, TaskState.BLOCKED, TaskState.CANCELLED},
    TaskState.BLOCKED: {TaskState.REQUESTED, TaskState.CANCELLED},
    TaskState.NEEDS_CLARIFICATION: {TaskState.REQUESTED, TaskState.CANCELLED},
    TaskState.WRONG_RECIPIENT: {TaskState.REQUESTED, TaskState.CANCELLED},
    TaskState.COMPLETED: set(),
    TaskState.CANCELLED: set(),
}


def can_transition(current: TaskState, target: TaskState) -> bool:
    return target in ALLOWED_TRANSITIONS.get(current, set())
