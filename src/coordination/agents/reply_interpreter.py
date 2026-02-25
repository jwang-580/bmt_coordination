from __future__ import annotations

from dataclasses import dataclass

from coordination.llm.client import LlamaCppClient
from coordination.llm.prompts import REPLY_INTERPRET_PROMPT
from coordination.utils import extract_json, safe_list


@dataclass
class ReplyOutcome:
    outcome: str
    evidence: list[str]


class ReplyInterpreter:
    def __init__(self, llm: LlamaCppClient | None) -> None:
        self.llm = llm

    def interpret(self, subject: str, sender: str, body: str) -> ReplyOutcome:
        if self.llm:
            prompt = REPLY_INTERPRET_PROMPT.format(subject=subject, sender=sender, body=body)
            result = extract_json(self.llm.complete(prompt))
            if result and "outcome" in result:
                return ReplyOutcome(
                    outcome=str(result.get("outcome", "unknown")),
                    evidence=safe_list(result.get("evidence")),
                )

        # Heuristic fallback
        lower = body.lower()
        for outcome in ["scheduled", "completed", "blocked", "needs clarification", "wrong recipient"]:
            if outcome in lower:
                return ReplyOutcome(outcome=outcome.replace(" ", "_"), evidence=[outcome])
        return ReplyOutcome(outcome="unknown", evidence=[])
