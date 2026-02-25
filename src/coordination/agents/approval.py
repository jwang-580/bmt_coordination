from __future__ import annotations

import json
from dataclasses import dataclass

from coordination.llm.client import LlamaCppClient
from coordination.llm.prompts import TASK_APPROVAL_PROMPT
from coordination.utils import extract_json, safe_list


@dataclass
class TaskDecision:
    task_id: str
    title: str
    decision: str        # approved | rejected | needs_clarification | no_mention
    reason: str | None


@dataclass
class ApprovalResult:
    general_approval: bool
    decisions: list[TaskDecision]

    def approved_ids(self) -> set[str]:
        return {d.task_id for d in self.decisions if d.decision in ("approved", "no_mention") and self.general_approval}

    def rejected_ids(self) -> set[str]:
        return {d.task_id for d in self.decisions if d.decision == "rejected"}

    def clarification_needed(self) -> list[TaskDecision]:
        return [d for d in self.decisions if d.decision == "needs_clarification"]


class TaskApprovalAgent:
    def __init__(self, llm: LlamaCppClient | None) -> None:
        self.llm = llm

    def evaluate(
        self,
        subject: str,
        sender: str,
        body: str,
        proposed_tasks: list[dict],   # list of {"task_id": ..., "title": ...}
    ) -> ApprovalResult:
        if self.llm and proposed_tasks:
            task_list = "\n".join(
                f"  {t['task_id']}: {t['title']}" for t in proposed_tasks
            )
            prompt = TASK_APPROVAL_PROMPT.format(
                tasks=task_list,
                subject=subject,
                sender=sender,
                body=body,
            )
            result = extract_json(self.llm.complete(prompt))
            if result and "decisions" in result:
                id_set = {t["task_id"] for t in proposed_tasks}
                decisions = []
                for d in result.get("decisions", []):
                    tid = str(d.get("task_id", ""))
                    if tid not in id_set:
                        continue
                    decisions.append(TaskDecision(
                        task_id=tid,
                        title=str(d.get("title", "")),
                        decision=str(d.get("decision", "no_mention")),
                        reason=d.get("reason") or None,
                    ))
                # Ensure every proposed task has a decision
                decided_ids = {d.task_id for d in decisions}
                general = bool(result.get("general_approval", False))
                for t in proposed_tasks:
                    if t["task_id"] not in decided_ids:
                        decisions.append(TaskDecision(
                            task_id=t["task_id"],
                            title=t["title"],
                            decision="approved" if general else "no_mention",
                            reason=None,
                        ))
                return ApprovalResult(general_approval=general, decisions=decisions)

        # Heuristic fallback: simple keyword check
        lower = body.lower()
        general = any(w in lower for w in ["approve", "approved", "yes", "go ahead", "proceed"])
        decisions = [
            TaskDecision(task_id=t["task_id"], title=t["title"],
                         decision="approved" if general else "no_mention", reason=None)
            for t in proposed_tasks
        ]
        return ApprovalResult(general_approval=general, decisions=decisions)
