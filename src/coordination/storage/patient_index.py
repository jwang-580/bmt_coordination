"""
PatientIndex — persistent map of patient identity → case_id.

Lookup priority:
  1. MRN (exact match, most reliable)
  2. Normalized name (lowercase, letters only)

Stored as data/patients.json:
{
  "by_mrn":  {"9008723453": "C-20260224-010"},
  "by_name": {"janedoe":    "C-20260224-010"}
}
"""
from __future__ import annotations

import json
import os
import re


def _normalize_name(name: str) -> str:
    """Strip spaces/punctuation, lowercase — 'Jane Doe' → 'janedoe'."""
    return re.sub(r"[^a-z]", "", name.lower())


class PatientIndex:
    def __init__(self, path: str) -> None:
        self.path = path
        self._data: dict = {"by_mrn": {}, "by_name": {}, "by_name_raw": {}}
        self._load()

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def find_case(self, patient_name: str = "", patient_mrn: str = "") -> str | None:
        """Return existing case_id for this patient, or None if not found."""
        if patient_mrn:
            case_id = self._data["by_mrn"].get(patient_mrn.strip())
            if case_id:
                return case_id
        if patient_name:
            key = _normalize_name(patient_name)
            if key:
                case_id = self._data["by_name"].get(key)
                if case_id:
                    return case_id
        return None

    def find_case_fuzzy(self, patient_name: str, min_ratio: float = 0.85,
                        max_results: int = 3) -> list[dict]:
        """Return a ranked list of near-matches on name."""
        from difflib import SequenceMatcher
        if not patient_name:
            return []
        target = _normalize_name(patient_name)
        if not target:
            return []
        candidates: list[dict] = []
        for key, case_id in self._data["by_name"].items():
            score = SequenceMatcher(a=target, b=key).ratio()
            if score >= min_ratio:
                candidates.append({
                    "case_id": case_id,
                    "score": score,
                    "name": self._data.get("by_name_raw", {}).get(key, ""),
                })
        candidates.sort(key=lambda x: x["score"], reverse=True)
        return candidates[:max_results]

    def register(self, case_id: str, patient_name: str = "", patient_mrn: str = "") -> None:
        """Associate this patient identity with the given case_id."""
        if patient_mrn:
            self._data["by_mrn"][patient_mrn.strip()] = case_id
        if patient_name:
            key = _normalize_name(patient_name)
            if key:
                self._data["by_name"][key] = case_id
                self._data["by_name_raw"][key] = patient_name
        self._save()

    def update_case_id(self, old_case_id: str, new_case_id: str) -> None:
        """Reassign all entries pointing to old_case_id to new_case_id."""
        for idx in ("by_mrn", "by_name"):
            for k, v in self._data[idx].items():
                if v == old_case_id:
                    self._data[idx][k] = new_case_id
        self._save()

    # ------------------------------------------------------------------
    # Private helpers
    # ------------------------------------------------------------------

    def _load(self) -> None:
        if os.path.exists(self.path):
            try:
                with open(self.path, "r", encoding="utf-8") as f:
                    loaded = json.load(f)
                self._data["by_mrn"].update(loaded.get("by_mrn", {}))
                self._data["by_name"].update(loaded.get("by_name", {}))
                self._data["by_name_raw"].update(loaded.get("by_name_raw", {}))
            except (json.JSONDecodeError, OSError):
                pass

    def _save(self) -> None:
        with open(self.path, "w", encoding="utf-8") as f:
            json.dump(self._data, f, indent=2)
