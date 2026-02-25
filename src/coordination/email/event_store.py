import json
import base64 as _b64
from datetime import datetime
from enum import Enum

from coordination.email.graph_client import GraphClient
from coordination.email.html_templates import render_snapshot


class _Encoder(json.JSONEncoder):
    def default(self, obj):
        if isinstance(obj, datetime):
            return obj.isoformat()
        if isinstance(obj, Enum):
            return obj.value
        return super().default(obj)


class EmailEventStore:
    def __init__(self, graph: GraphClient, coordinator_address: str) -> None:
        self.graph = graph
        self.coordinator_address = coordinator_address

    def emit_event(self, case_id: str, event_type: str, payload: dict) -> None:
        subject = f"CASE {case_id} | EVENT {event_type}"
        body = json.dumps({"event_type": event_type, "payload": payload}, indent=2, cls=_Encoder)
        self.graph.send_mail(subject=subject, body=body, to=[self.coordinator_address], cc=[])

    def emit_snapshot(self, case_id: str, revision: int, summary: str, machine_block: dict,
                      recipients: list[str], patient_label: str = "") -> None:
        pt = f"{patient_label} | " if patient_label else ""
        subject = f"{pt}CASE {case_id} | SNAPSHOT rev {revision}"

        # Build the HTML body with styled task table
        tasks = machine_block.get("tasks", [])
        html_body = render_snapshot(
            case_id=case_id,
            revision=revision,
            patient_name=machine_block.get("patient_name", ""),
            patient_mrn=machine_block.get("patient_mrn", ""),
            sender=machine_block.get("sender", ""),
            tasks=tasks,
            donor_type=machine_block.get("donor_type", ""),
            donor_eval_status=machine_block.get("donor_eval_status", ""),
            donor_testing_status=machine_block.get("donor_testing_status", ""),
            current_treatment=machine_block.get("current_treatment", ""),
        )
        # Encode the machine block as base64 in a hidden div so Exchange doesn't strip it
        machine_json = json.dumps(machine_block, cls=_Encoder)
        machine_b64 = _b64.b64encode(machine_json.encode()).decode()
        hidden = (
            f'<div style="display:none;visibility:hidden;height:0;overflow:hidden;'
            f'font-size:1px;line-height:0;max-height:0;opacity:0;">'
            f'COORD_DATA_START:{machine_b64}:COORD_DATA_END</div>'
        )
        html_body += "\n" + hidden

        self.graph.send_mail(subject=subject, body=html_body, to=recipients, cc=[self.coordinator_address])


    def find_latest_snapshot(self, case_id: str) -> dict | None:
        # graph_client already wraps search in quotes in the URL — pass raw case_id
        messages: list[dict] = []
        for folder in ("SentItems", "Inbox"):
            messages.extend(self.graph.list_messages(search=case_id, top=50, folder=folder))
        # Fallback: search by SNAPSHOT keyword if quoted search returned nothing
        if not messages:
            for folder in ("SentItems", "Inbox"):
                messages.extend(self.graph.list_messages(search="SNAPSHOT", top=50, folder=folder))

        coordinator = self.coordinator_address.lower()
        latest = None
        latest_ts = ""
        latest_rev = -1
        for msg in messages:
            subject = msg.get("subject", "")
            if "SNAPSHOT" not in subject or case_id not in subject:
                continue
            sender = msg.get("from", {}).get("emailAddress", {}).get("address", "").lower()
            if sender and sender != coordinator:
                # Avoid picking physician replies that quote a snapshot subject.
                continue
            parts = subject.split("rev")
            rev = -1
            if len(parts) >= 2:
                try:
                    rev = int(parts[-1].strip())
                except ValueError:
                    rev = -1
            received = msg.get("receivedDateTime") or ""
            # Prefer most recent snapshot by timestamp; use rev only as tie-breaker
            if not latest:
                latest, latest_ts, latest_rev = msg, received, rev
                continue
            if received > latest_ts:
                latest, latest_ts, latest_rev = msg, received, rev
                continue
            if received == latest_ts and rev > latest_rev:
                latest, latest_ts, latest_rev = msg, received, rev

        if latest:
            # The search endpoint truncates body content — re-fetch the full message so
            # _parse_snapshot_block can find the COORD_DATA_START block.
            try:
                full = self.graph.get_message(latest["id"])
                latest = {**latest, "body": full.get("body", latest.get("body", {}))}
            except Exception as exc:
                print(f"[event_store] WARNING: could not re-fetch full snapshot body: {exc}")

        return latest

