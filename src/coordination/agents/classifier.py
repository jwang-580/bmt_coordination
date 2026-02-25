from __future__ import annotations

from dataclasses import dataclass
import re

from coordination.llm.client import LlamaCppClient
from coordination.llm.prompts import CLASSIFY_PROMPT
from coordination.utils import extract_json


_CASE_RE = re.compile(r"\[CASE (C-\d{8}-\d{3})\]")
_TASK_RE = re.compile(r"\[TASK (T-\d{3})\]")


@dataclass
class Classification:
    classification: str
    case_id: str | None
    task_id: str | None
    rationale: str
    patient_name: str = ""
    patient_mrn: str = ""
    donor_type: str = ""
    current_treatment: str = ""


class IntakeClassifier:
    def __init__(self, llm: LlamaCppClient | None) -> None:
        self.llm = llm

    def classify(self, subject: str, sender: str, body: str) -> Classification:
        case_id = self._extract_case_id(subject + " " + body)
        task_id = self._extract_task_id(subject + " " + body)

        if self.llm:
            prompt = CLASSIFY_PROMPT.format(subject=subject, sender=sender, body=body)
            result = extract_json(self.llm.complete(prompt))
            if result and "classification" in result:
                return Classification(
                    classification=str(result.get("classification", "irrelevant")),
                    case_id=result.get("case_id") or case_id,
                    task_id=result.get("task_id") or task_id,
                    rationale=str(result.get("rationale", "")),
                    patient_name=str(result.get("patient_name", "") or ""),
                    patient_mrn=str(result.get("patient_mrn", "") or ""),
                    donor_type=str(result.get("donor_type", "") or ""),
                    current_treatment=str(result.get("current_treatment", "") or ""),
                )

        # Heuristic fallback
        classification = "reply" if case_id or task_id else "new_request"
        if subject.lower().startswith("fyi"):
            classification = "irrelevant"
        return Classification(
            classification=classification,
            case_id=case_id,
            task_id=task_id,
            rationale="heuristic",
        )

    def _extract_case_id(self, text: str) -> str | None:
        match = _CASE_RE.search(text)
        return match.group(1) if match else None

    def _extract_task_id(self, text: str) -> str | None:
        match = _TASK_RE.search(text)
        return match.group(1) if match else None
