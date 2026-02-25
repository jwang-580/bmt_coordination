from __future__ import annotations

import json
import os
from threading import Lock


class Sequence:
    def __init__(self, path: str) -> None:
        self.path = path
        self._lock = Lock()
        os.makedirs(os.path.dirname(self.path), exist_ok=True)
        if not os.path.exists(self.path):
            with open(self.path, "w", encoding="utf-8") as f:
                json.dump({"case": 0}, f)

    def next_case(self) -> int:
        with self._lock:
            with open(self.path, "r", encoding="utf-8") as f:
                data = json.load(f)
            data["case"] = int(data.get("case", 0)) + 1
            with open(self.path, "w", encoding="utf-8") as f:
                json.dump(data, f)
            return data["case"]
