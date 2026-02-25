from __future__ import annotations

from dataclasses import dataclass

from coordination.llm.client import LlamaCppClient
from coordination.llm.prompts import TASK_EXTRACT_PROMPT
from coordination.utils import extract_json, safe_list


@dataclass
class ExtractedTask:
    title: str
    evidence: list[str]


class TaskExtractor:
    def __init__(self, llm: LlamaCppClient | None) -> None:
        self.llm = llm

    def extract(self, subject: str, sender: str, body: str, allow_fallback: bool = True) -> list[ExtractedTask]:
        if self.llm:
            prompt = TASK_EXTRACT_PROMPT.format(subject=subject, sender=sender, body=body)
            result = extract_json(self.llm.complete(prompt))
            if result and "tasks" in result:
                tasks = []
                for item in result.get("tasks", []):
                    title = str(item.get("title", "")).strip()
                    evidence = safe_list(item.get("evidence"))
                    if title:
                        tasks.append(ExtractedTask(title=title, evidence=evidence))
                if tasks:
                    return tasks

        if not allow_fallback:
            return []

        # Heuristic fallback: always return the full standard BMT workup
        print("[extractor] LLM unavailable or returned no tasks — using standard BMT workup fallback")
        return [
            ExtractedTask(title="Social work consultation", evidence=[]),
            ExtractedTask(title="Financial counseling and insurance authorization", evidence=[]),
            ExtractedTask(title="PT/OT frailty assessment", evidence=[]),
            ExtractedTask(title="Pulmonary function tests (PFT)", evidence=[]),
            ExtractedTask(title="Echocardiogram", evidence=[]),
            ExtractedTask(title="Dental clearance", evidence=[]),
            ExtractedTask(title="Leukemia physician: obtain disease status and treatment response", evidence=[]),
        ]
