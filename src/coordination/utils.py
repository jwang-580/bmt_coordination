from __future__ import annotations

import json
import re
from datetime import datetime, timezone
from typing import Any


_JSON_BLOCK = re.compile(r"\{[\s\S]*\}")


def utc_now() -> datetime:
    return datetime.now(tz=timezone.utc)


def extract_json(text: str) -> dict[str, Any] | None:
    # Strip markdown code fences (```json ... ``` or ``` ... ```)
    text = re.sub(r"^```[a-zA-Z]*\n?", "", text.strip())
    text = re.sub(r"\n?```$", "", text.strip())
    match = _JSON_BLOCK.search(text)
    if not match:
        return None
    try:
        return json.loads(match.group(0))
    except json.JSONDecodeError:
        return None


def safe_list(value: Any) -> list[str]:
    if value is None:
        return []
    if isinstance(value, list):
        return [str(v) for v in value]
    return [str(value)]


def normalize_ws(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip()
