from __future__ import annotations

from dataclasses import dataclass
import json

from coordination.llm.client import LlamaCppClient
from coordination.llm.prompts import REPLY_UPDATE_PROMPT
from coordination.utils import extract_json, safe_list


@dataclass
class TaskUpdate:
    task_id: str
    new_status: str
    evidence: list[str]
    notes: str | None = None


@dataclass
class NewTask:
    title: str
    owner: str
    priority: str
    due_date: str | None
    evidence: list[str]


@dataclass
class ReplyUpdateResult:
    updates: list[TaskUpdate]
    case_updates: dict
    new_tasks: list[NewTask]


class ReplyUpdater:
    def __init__(self, llm: LlamaCppClient | None) -> None:
        self.llm = llm

    def update(self, subject: str, sender: str, body: str, tasks: list[dict]) -> ReplyUpdateResult:
        if self.llm:
            prompt = REPLY_UPDATE_PROMPT.format(
                subject=subject,
                sender=sender,
                body=body,
                tasks=json.dumps(tasks),
            )
            print(f"[reply_updater] prompt:\n{prompt}")
            raw = self.llm.complete(prompt)
            print(f"[reply_updater] raw:\n{raw}")
            result = extract_json(raw)
            if not result:
                print("[reply_updater] WARNING: no JSON parsed from LLM output")
            if result:
                updates: list[TaskUpdate] = []
                for item in result.get("updates", []):
                    task_id = str(item.get("task_id", "")).strip()
                    new_status = str(item.get("new_status", "")).strip()
                    if not task_id or not new_status:
                        continue
                    updates.append(
                        TaskUpdate(
                            task_id=task_id,
                            new_status=new_status,
                            evidence=safe_list(item.get("evidence")),
                            notes=str(item.get("notes")) if item.get("notes") else None,
                        )
                    )
                new_tasks: list[NewTask] = []
                for item in result.get("new_tasks", []):
                    title = str(item.get("title", "")).strip()
                    if not title:
                        continue
                    new_tasks.append(
                        NewTask(
                            title=title,
                            owner=str(item.get("owner", "coordinator")),
                            priority=str(item.get("priority", "medium")),
                            due_date=item.get("due_date"),
                            evidence=safe_list(item.get("evidence")),
                        )
                    )
                case_updates = result.get("case_updates") or {}
                return ReplyUpdateResult(updates=updates, case_updates=case_updates, new_tasks=new_tasks)

        return ReplyUpdateResult(updates=[], case_updates={}, new_tasks=[])
