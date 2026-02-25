from __future__ import annotations

from dataclasses import dataclass

from coordination.email.html_templates import render_task_request


@dataclass
class OutboundDraft:
    subject: str
    body: str
    to: list[str]
    cc: list[str]


class CommunicationComposer:
    def __init__(self, coordinator_address: str) -> None:
        self.coordinator_address = coordinator_address

    def draft_task_request(
        self,
        case_id: str,
        task_id: str,
        title: str,
        owner: str,
        recipient: str,
        patient_label: str = "",
        patient_mrn: str = "",
        patient_context: str = "",
    ) -> OutboundDraft:
        subject = f"[CASE {case_id}] [TASK {task_id}] Pre-BMT Workup Request: {title}"
        body = render_task_request(
            case_id=case_id,
            task_id=task_id,
            title=title,
            patient_label=patient_label,
            patient_mrn=patient_mrn,
            context=patient_context,
        )
        return OutboundDraft(subject=subject, body=body, to=[recipient], cc=[self.coordinator_address])

    def draft_snapshot(self, case_id: str, revision: int, summary: str, machine_block: str, recipients: list[str]) -> OutboundDraft:
        subject = f"CASE {case_id} | SNAPSHOT rev {revision}"
        body = f"{summary}\n\n---\n{machine_block}\n"
        return OutboundDraft(subject=subject, body=body, to=recipients, cc=[self.coordinator_address])
