from __future__ import annotations

from dataclasses import dataclass
import json
import os

from coordination.llm.client import LlamaCppClient
from coordination.llm.prompts import TASK_NORMALIZE_PROMPT
from coordination.utils import extract_json, safe_list


@dataclass
class NormalizedTask:
    title: str
    owner: str
    priority: str
    due_date: str | None
    evidence: list[str]


class TaskNormalizer:
    def __init__(self, llm: LlamaCppClient | None, vocab_path: str) -> None:
        self.llm = llm
        self.vocab_path = vocab_path
        self.vocab = self._load_vocab()

    def _load_vocab(self) -> dict:
        if os.path.exists(self.vocab_path):
            with open(self.vocab_path, "r", encoding="utf-8") as f:
                return json.load(f)
        return {}

    def normalize(self, tasks: list[dict]) -> list[NormalizedTask]:
        if self.llm:
            prompt = TASK_NORMALIZE_PROMPT.format(vocab=json.dumps(self.vocab), tasks=json.dumps(tasks))
            result = extract_json(self.llm.complete(prompt))
            if result and "tasks" in result:
                normalized = []
                for item in result.get("tasks", []):
                    title = str(item.get("title", "")).strip()
                    if not title:
                        continue
                    normalized.append(
                        NormalizedTask(
                            title=title,
                            owner=str(item.get("owner", "coordinator")),
                            priority=str(item.get("priority", "medium")),
                            due_date=item.get("due_date"),
                            evidence=safe_list(item.get("evidence")),
                        )
                    )
                if normalized:
                    return normalized

        # Deterministic fallback
        normalized = []
        for task in tasks:
            normalized.append(
                NormalizedTask(
                    title=str(task.get("title", "")),
                    owner="coordinator",
                    priority="medium",
                    due_date=None,
                    evidence=safe_list(task.get("evidence")),
                )
            )
        return normalized
