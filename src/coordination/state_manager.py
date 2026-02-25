from __future__ import annotations

from dataclasses import asdict
from datetime import datetime

from coordination.models import Case, Task, TaskState
from coordination.state_machine import can_transition


class StateManager:
    def __init__(self, case: Case) -> None:
        self.case = case

    def add_task(self, task: Task) -> None:
        self.case.tasks[task.task_id] = task
        self.case.revision += 1

    def update_task_state(self, task_id: str, new_state: TaskState, now: datetime) -> bool:
        task = self.case.tasks.get(task_id)
        if not task:
            return False
        if not can_transition(task.status, new_state):
            return False
        task.status = new_state
        task.last_update = now
        self.case.revision += 1
        return True

    def snapshot_state(self) -> dict:
        return {
            "case_id": self.case.case_id,
            "subject": self.case.subject,
            "sender": self.case.sender,
            "patient_name": self.case.patient_name,
            "patient_mrn": self.case.patient_mrn,
            "donor_type": self.case.donor_type,
            "donor_eval_status": self.case.donor_eval_status,
            "donor_testing_status": self.case.donor_testing_status,
            "current_treatment": self.case.current_treatment,
            "revision": self.case.revision,
            "tasks": [asdict(task) for task in self.case.tasks.values()],
        }
