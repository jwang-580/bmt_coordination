from __future__ import annotations

from datetime import datetime


def generate_case_id(now: datetime | None = None, seq: int = 1) -> str:
    now = now or datetime.utcnow()
    return f"C-{now.strftime('%Y%m%d')}-{seq:03d}"


def generate_task_id(seq: int) -> str:
    return f"T-{seq:03d}"
