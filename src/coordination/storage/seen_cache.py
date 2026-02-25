from __future__ import annotations

import json
import os
from threading import Lock


class SeenCache:
    def __init__(self, path: str) -> None:
        self.path = path
        self._lock = Lock()
        self._seen = self._load()

    def _load(self) -> set[str]:
        if not os.path.exists(self.path):
            return set()
        with open(self.path, "r", encoding="utf-8") as f:
            try:
                data = json.load(f)
                return set(data)
            except json.JSONDecodeError:
                return set()

    def _save(self) -> None:
        os.makedirs(os.path.dirname(self.path), exist_ok=True)
        with open(self.path, "w", encoding="utf-8") as f:
            json.dump(sorted(self._seen), f)

    def add(self, message_id: str) -> None:
        with self._lock:
            if message_id not in self._seen:
                self._seen.add(message_id)
                self._save()

    def contains(self, message_id: str) -> bool:
        with self._lock:
            return message_id in self._seen
