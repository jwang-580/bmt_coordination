from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
from typing import Any


class EventType(str, Enum):
    NOTE_RECEIVED = "NOTE_RECEIVED"
    TASKS_PROPOSED = "TASKS_PROPOSED"
    TASK_CREATED = "TASK_CREATED"
    OUTBOUND_REQUEST_SENT = "OUTBOUND_REQUEST_SENT"
    INBOUND_REPLY_RECEIVED = "INBOUND_REPLY_RECEIVED"
    TASK_STATE_UPDATED = "TASK_STATE_UPDATED"
    SNAPSHOT_PUBLISHED = "SNAPSHOT_PUBLISHED"


class TaskState(str, Enum):
    PROPOSED = "proposed"
    REQUESTED = "requested"
    SCHEDULED = "scheduled"
    COMPLETED = "completed"
    BLOCKED = "blocked"
    NEEDS_CLARIFICATION = "needs_clarification"
    WRONG_RECIPIENT = "wrong_recipient"
    CANCELLED = "cancelled"


@dataclass
class EmailMessage:
    message_id: str
    subject: str
    sender: str
    to: list[str]
    cc: list[str]
    received_at: datetime
    body_text: str
    attachments: list["Attachment"] = field(default_factory=list)
    thread_id: str | None = None


@dataclass
class Attachment:
    name: str
    content_type: str
    content_bytes: bytes


@dataclass
class Task:
    task_id: str
    title: str
    owner: str
    priority: str
    due_date: str | None
    evidence: list[str]
    status: TaskState = TaskState.PROPOSED
    last_update: datetime | None = None
    result: str = ""   # clinical result summary — shown in Results column of snapshot


@dataclass
class Case:
    case_id: str
    created_at: datetime
    subject: str
    sender: str
    patient_name: str = ""        # e.g. "Jane Doe"
    patient_mrn: str = ""         # e.g. "9008723453"
    donor_type: str = ""          # e.g. "matched sibling", "MUD", "haploidentical", "cord blood"
    donor_eval_status: str = ""   # e.g. "pending", "scheduled", "completed", "not started"
    donor_testing_status: str = "" # e.g. "pending", "HLA sent", "results received"
    current_treatment: str = ""   # e.g. "7+3 induction", "R-CHOP", "azacitidine"
    tasks: dict[str, Task] = field(default_factory=dict)
    revision: int = 0

    @property
    def patient_label(self) -> str:
        """First initial + last name, e.g. 'J. Doe'. Falls back to MRN or empty."""
        parts = self.patient_name.strip().split()
        if len(parts) >= 2:
            return f"{parts[0][0]}. {parts[-1]}"
        if self.patient_name:
            return self.patient_name
        if self.patient_mrn:
            return f"MRN {self.patient_mrn}"
        return ""


@dataclass
class Event:
    event_id: str
    event_type: EventType
    case_id: str
    created_at: datetime
    payload: dict[str, Any]
    source_message_id: str | None = None


@dataclass
class Snapshot:
    case_id: str
    revision: int
    created_at: datetime
    state: dict[str, Any]
