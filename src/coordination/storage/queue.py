from __future__ import annotations

import json
import os
from threading import Lock


class MessageQueue:
    def __init__(self, path: str) -> None:
        self.path = path
        self._lock = Lock()
        os.makedirs(os.path.dirname(self.path), exist_ok=True)
        if not os.path.exists(self.path):
            with open(self.path, "w", encoding="utf-8") as f:
                f.write("")

    def enqueue(self, message_id: str) -> None:
        with self._lock:
            with open(self.path, "a", encoding="utf-8") as f:
                f.write(json.dumps({"message_id": message_id}) + "\n")

    def dequeue_batch(self, limit: int = 20) -> list[str]:
        with self._lock:
            if not os.path.exists(self.path):
                return []
            with open(self.path, "r", encoding="utf-8") as f:
                lines = f.readlines()
            batch = lines[:limit]
            rest = lines[limit:]
            with open(self.path, "w", encoding="utf-8") as f:
                f.writelines(rest)
            result = []
            for line in batch:
                try:
                    data = json.loads(line)
                    result.append(data.get("message_id", ""))
                except json.JSONDecodeError:
                    continue
            return [mid for mid in result if mid]
