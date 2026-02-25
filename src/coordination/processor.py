from __future__ import annotations

import json
from datetime import datetime

from coordination.agents.approval import TaskApprovalAgent
from coordination.agents.classifier import IntakeClassifier
from coordination.agents.task_extractor import TaskExtractor
from coordination.agents.task_normalizer import TaskNormalizer
from coordination.agents.reply_interpreter import ReplyInterpreter
from coordination.agents.reply_updater import ReplyUpdater
from coordination.agents.composer import CommunicationComposer
from coordination.config import Settings
from coordination.email.event_store import EmailEventStore
from coordination.ids import generate_case_id, generate_task_id
from coordination.models import Case, EmailMessage, Task, TaskState
from coordination.state_manager import StateManager
from coordination.storage.patient_index import PatientIndex
import os
from coordination.utils import normalize_ws, utc_now
from coordination.pdf_extractor import extract_text_from_pdf_bytes


class Processor:
    def __init__(
        self,
        settings: Settings,
        classifier: IntakeClassifier,
        extractor: TaskExtractor,
        normalizer: TaskNormalizer,
        reply_interpreter: ReplyInterpreter,
        reply_updater: ReplyUpdater,
        approval_agent: TaskApprovalAgent,
        composer: CommunicationComposer,
        event_store: EmailEventStore,
        patient_index: PatientIndex | None = None,
    ) -> None:
        self.settings = settings
        self.classifier = classifier
        self.extractor = extractor
        self.normalizer = normalizer
        self.reply_interpreter = reply_interpreter
        self.reply_updater = reply_updater
        self.approval_agent = approval_agent
        self.composer = composer
        self.event_store = event_store
        self.patient_index = patient_index
        self.owner_map = self._load_owner_map()

    def process_email(self, email: EmailMessage, case_seq: int) -> None:
        if email.attachments:
            extracted_blocks: list[str] = []
            for att in email.attachments:
                name = att.name or ""
                ctype = (att.content_type or "").lower()
                if name.lower().endswith(".pdf") or "pdf" in ctype:
                    text = extract_text_from_pdf_bytes(att.content_bytes)
                    if text:
                        extracted_blocks.append(f"[PDF:{name}]\n{text}")
                    else:
                        print(f"[pdf] WARNING: no text extracted from {name}")
            if extracted_blocks:
                email.body_text = (email.body_text or "") + "\n\n" + "\n\n".join(extracted_blocks)
        classification = self.classifier.classify(email.subject, email.sender, email.body_text)

        if classification.classification == "irrelevant":
            return

        patient_name = classification.patient_name
        patient_mrn = classification.patient_mrn

        if classification.classification == "new_request" or not classification.case_id:
            # If this looks like a status request, route to existing case by patient identity.
            if self._is_status_request(email.body_text) and self.patient_index:
                existing_case_id = self.patient_index.find_case(
                    patient_name=patient_name, patient_mrn=patient_mrn
                )
                if existing_case_id:
                    print(f"[dedup] Status request matched existing case {existing_case_id}")
                    self._handle_reply(existing_case_id, None, email)
                    return
                # Fuzzy match by name (when MRN missing)
                if patient_name:
                    matches = self.patient_index.find_case_fuzzy(patient_name)
                    if matches:
                        top = matches[0]
                        second = matches[1] if len(matches) > 1 else None
                        if top["score"] >= 0.90 and (not second or (top["score"] - second["score"]) >= 0.05):
                            print(f"[dedup] Fuzzy status match → {top['case_id']} ({top['score']:.2f})")
                            self._handle_reply(top["case_id"], None, email)
                            return
                        self._send_case_match_clarification(
                            recipient=email.sender,
                            patient_name=patient_name,
                            patient_mrn=patient_mrn,
                            candidates=matches,
                        )
                        return
                # Status request but no match — ask for clarification instead of opening a new case.
                self._send_case_match_clarification(
                    recipient=email.sender,
                    patient_name=patient_name,
                    patient_mrn=patient_mrn,
                    candidates=[],
                )
                return
            # Check if we already have a case for this patient
            existing_case_id = None
            if self.patient_index:
                existing_case_id = self.patient_index.find_case(
                    patient_name=patient_name, patient_mrn=patient_mrn
                )
                # Fallback: try the email subject as a patient name if LLM didn't extract one
                if not existing_case_id and not patient_name and not patient_mrn:
                    subject_name = email.subject.strip()
                    existing_case_id = self.patient_index.find_case(patient_name=subject_name)
                    if existing_case_id:
                        patient_name = subject_name
                        print(f"[dedup] Matched patient from subject line: '{subject_name}'")
                # Fallback: fuzzy match on subject if still no match
                if not existing_case_id:
                    name_to_try = patient_name or email.subject.strip()
                    if name_to_try:
                        fuzzy = self.patient_index.find_case_fuzzy(name_to_try)
                        if fuzzy:
                            top = fuzzy[0]
                            second = fuzzy[1] if len(fuzzy) > 1 else None
                            if top["score"] >= 0.85 and (not second or (top["score"] - second["score"]) >= 0.05):
                                existing_case_id = top["case_id"]
                                if not patient_name:
                                    patient_name = name_to_try
                                print(f"[dedup] Fuzzy match → {top['case_id']} ({top['score']:.2f}) via '{name_to_try}'")

            if existing_case_id:
                print(f"[dedup] Patient '{patient_name or patient_mrn}' matched existing case {existing_case_id}")
                self._handle_additional_note(existing_case_id, email)
            else:
                _DONOR_KW = {"unrelated", "sibling", "haploidentical", "cord blood",
                             "autologous", "auto", "hla", "mud", "donor type", "matched"}
                body_lower = (email.body_text or "").lower()
                safe_donor_type = classification.donor_type if (
                    classification.donor_type and
                    any(kw in body_lower for kw in _DONOR_KW)
                ) else ""
                if classification.donor_type and not safe_donor_type:
                    print(f"[classifier] Ignoring hallucinated donor_type={classification.donor_type!r} (no donor keywords in body)")
                case_id = generate_case_id(now=email.received_at, seq=case_seq)
                self._handle_new_case(
                    case_id, email,
                    patient_name=patient_name,
                    patient_mrn=patient_mrn,
                    donor_type=safe_donor_type,
                    current_treatment=classification.current_treatment,
                )
            return

        if classification.classification == "reply":
            self._handle_reply(classification.case_id, classification.task_id, email)
            return

    def _handle_new_case(self, case_id: str, email: EmailMessage,
                         patient_name: str = "", patient_mrn: str = "",
                         donor_type: str = "", current_treatment: str = "") -> None:
        case = Case(
            case_id=case_id,
            created_at=email.received_at,
            subject=email.subject,
            sender=email.sender,
            patient_name=patient_name,
            patient_mrn=patient_mrn,
            donor_type=donor_type,
            current_treatment=current_treatment,
        )
        manager = StateManager(case)

        extracted = self.extractor.extract(email.subject, email.sender, email.body_text)
        normalized = self.normalizer.normalize([{"title": t.title, "evidence": t.evidence} for t in extracted])

        for idx, task in enumerate(normalized, start=1):
            task_id = generate_task_id(idx)
            manager.add_task(
                Task(
                    task_id=task_id,
                    title=task.title,
                    owner=task.owner,
                    priority=task.priority,
                    due_date=task.due_date,
                    evidence=task.evidence,
                    status=TaskState.PROPOSED,
                    last_update=utc_now(),
                )
            )

        summary = self._format_summary(case)
        machine = manager.snapshot_state()
        self.event_store.emit_snapshot(case_id, case.revision, summary, machine,
                                       [email.sender], patient_label=case.patient_label)

        # Register patient identity so future emails route here
        if self.patient_index and (patient_name or patient_mrn):
            self.patient_index.register(case_id, patient_name=patient_name, patient_mrn=patient_mrn)
            print(f"[dedup] Registered patient '{patient_name or patient_mrn}' → {case_id}")

    def _handle_additional_note(self, case_id: str, email: EmailMessage) -> None:
        """A second email about the same patient: append any new tasks and update case fields."""
        latest_snapshot = self.event_store.find_latest_snapshot(case_id)
        if not latest_snapshot:
            print(f"[dedup] No snapshot found for {case_id}, treating as new case")
            return

        snapshot_body = latest_snapshot.get("body", {}).get("content", "")
        state_block = self._parse_snapshot_block(snapshot_body)
        if not state_block:
            return

        case = self._case_from_snapshot(state_block)
        manager = StateManager(case)

        # Extract tasks from the new email
        extracted = self.extractor.extract(email.subject, email.sender, email.body_text)
        normalized = self.normalizer.normalize([{"title": t.title, "evidence": t.evidence} for t in extracted])

        # Only add tasks that don't already exist (match by title)
        existing_titles = {t.title.lower() for t in case.tasks.values()}
        next_idx = len(case.tasks) + 1
        added = 0
        for task in normalized:
            if task.title.lower() not in existing_titles:
                task_id = generate_task_id(next_idx)
                manager.add_task(
                    Task(
                        task_id=task_id,
                        title=task.title,
                        owner=task.owner,
                        priority=task.priority,
                        due_date=task.due_date,
                        evidence=task.evidence,
                        status=TaskState.PROPOSED,
                        last_update=utc_now(),
                    )
                )
                existing_titles.add(task.title.lower())
                next_idx += 1
                added += 1

        print(f"[dedup] Added {added} new task(s) to existing case {case_id}")

        # Also apply case-level field updates (donor info, treatment) from this email/PDF
        field_updated = self._apply_reply_updates(case, manager, email)
        if field_updated:
            print(f"[dedup] Case-level fields updated for {case_id}")

        summary = self._format_summary(case)
        machine = manager.snapshot_state()
        self.event_store.emit_snapshot(case_id, case.revision, summary, machine,
                                       [email.sender], patient_label=case.patient_label)

    def _handle_reply(self, case_id: str, task_id: str | None, email: EmailMessage) -> None:
        print(f"[reply] case_id={case_id} task_id={task_id} sender={email.sender}")
        latest_snapshot = self.event_store.find_latest_snapshot(case_id)
        if not latest_snapshot:
            print(f"[worker] WARNING: no snapshot found for case {case_id} — cannot process reply")
            return

        snapshot_body = latest_snapshot.get("body", {}).get("content", "")
        snap_subject  = latest_snapshot.get("subject", f"CASE {case_id} | SNAPSHOT")

        # Handle status requests without needing the machine block — just resend the snapshot
        if not task_id and self._is_status_request(email.body_text):
            print(f"[worker] Status request for {case_id} — sending latest snapshot to {email.sender}")
            state_block = self._parse_snapshot_block(snapshot_body)
            if state_block:
                case = self._case_from_snapshot(state_block)
                summary = self._format_summary(case)
                self.event_store.emit_snapshot(
                    case_id,
                    case.revision,
                    summary,
                    state_block,
                    self._reply_recipients(case.sender, email.sender),
                    patient_label=case.patient_label,
                )
                return
            if snapshot_body and snapshot_body.strip() != email.body_text.strip():
                self.event_store.graph.send_mail(
                    subject=f"[Update] {snap_subject}",
                    body=snapshot_body,
                    to=[email.sender],
                    cc=[],
                )
                return
            print(f"[worker] WARNING: no valid snapshot body available for {case_id}")
            return

        state_block = self._parse_snapshot_block(snapshot_body)
        if not state_block:
            print(f"[worker] WARNING: could not parse snapshot machine block for case {case_id}")
            return

        case = self._case_from_snapshot(state_block)
        manager = StateManager(case)

        if not task_id:
            # LLM-driven updates/new tasks
            proposed = [
                {"task_id": t.task_id, "title": t.title}
                for t in case.tasks.values()
                if t.status == TaskState.PROPOSED
            ]

            print("[reply] applying LLM reply updates")
            updated = self._apply_reply_updates(case, manager, email)

            result = None
            if proposed:
                result = self.approval_agent.evaluate(
                    subject=email.subject,
                    sender=email.sender,
                    body=email.body_text,
                    proposed_tasks=proposed,
                )

            approved = False
            if result:
                # Cancel rejected tasks
                for d in result.decisions:
                    if d.decision == "rejected":
                        task = case.tasks.get(d.task_id)
                        if task:
                            task.status = TaskState.CANCELLED
                            task.evidence = task.evidence + [f"Rejected by physician: {d.reason or 'no reason given'}"]
                            case.revision += 1
                            print(f"[approval] Task {d.task_id} '{d.title}' CANCELLED: {d.reason}")

                # Dispatch approved tasks
                approved_ids = result.approved_ids()
                for task in case.tasks.values():
                    if task.task_id in approved_ids and task.status == TaskState.PROPOSED:
                        recipient = self.owner_map.get(task.owner, self.settings.coordinator_address)
                        draft = self.composer.draft_task_request(
                            case_id=case_id,
                            task_id=task.task_id,
                            title=task.title,
                            owner=task.owner,
                            recipient=recipient,
                            patient_label=case.patient_label,
                            patient_mrn=case.patient_mrn,
                            patient_context=self._build_task_context(case, task),
                        )
                        self.event_store.graph.send_mail(draft.subject, draft.body, draft.to, draft.cc)
                        manager.update_task_state(task.task_id, TaskState.REQUESTED, utc_now())
                        approved = True
                        print(f"[approval] Task {task.task_id} '{task.title}' dispatched")

                # Reply to physician with clarification questions
                clarifications = result.clarification_needed()
                if clarifications:
                    self._send_clarification_request(case_id, case, clarifications, email.sender)

            if not updated and not approved and not result:
                # No update signals and no approval decisions — nothing to do
                return

            # Send updated snapshot
            summary = self._format_summary(case)
            machine = manager.snapshot_state()
            self.event_store.emit_snapshot(
                case_id,
                case.revision,
                summary,
                machine,
                self._reply_recipients(case.sender, email.sender),
                patient_label=case.patient_label,
            )
            return

        outcome = self.reply_interpreter.interpret(email.subject, email.sender, email.body_text)
        target_state = self._map_outcome(outcome.outcome)
        if manager.update_task_state(task_id, target_state, utc_now()):
            summary = self._format_summary(case)
            machine = manager.snapshot_state()
            self.event_store.emit_snapshot(
                case_id,
                case.revision,
                summary,
                machine,
                self._reply_recipients(case.sender, email.sender),
                patient_label=case.patient_label,
            )

    def _parse_snapshot_block(self, body: str) -> dict | None:
        import re as _re
        import base64 as _b64
        import html as _html

        # Format 1 (current): base64-encoded JSON in hidden div
        m = _re.search(r'COORD_DATA_START:([A-Za-z0-9+/=]+):COORD_DATA_END', body)
        if m:
            try:
                decoded = _b64.b64decode(m.group(1)).decode()
                return json.loads(decoded)
            except Exception:
                pass

        # Format 2 (previous): JSON in HTML comment — Exchange may have preserved it
        m = _re.search(r'<!--\s*MACHINE_BLOCK\s*(.*?)\s*-->', body, _re.DOTALL)
        if m:
            try:
                return json.loads(_html.unescape(m.group(1).strip()))
            except Exception:
                pass

        # Format 3 (legacy): plain text with --- separator
        if "---" in body:
            _, block = body.split("---", 1)
            # Strip any HTML tags that might wrap the JSON
            block = _re.sub(r'<[^>]+>', '', block).strip()
            block = _html.unescape(block)
            try:
                return json.loads(block)
            except Exception:
                pass

        return None


    def _case_from_snapshot(self, state: dict) -> Case:
        case = Case(
            case_id=state["case_id"],
            created_at=datetime.utcnow(),
            subject=state.get("subject", ""),
            sender=state.get("sender", ""),
            patient_name=state.get("patient_name", ""),
            patient_mrn=state.get("patient_mrn", ""),
            donor_type=state.get("donor_type", ""),
            donor_eval_status=state.get("donor_eval_status", ""),
            donor_testing_status=state.get("donor_testing_status", ""),
            current_treatment=state.get("current_treatment", ""),
            revision=state.get("revision", 0),
        )
        for task in state.get("tasks", []):
            case.tasks[task["task_id"]] = Task(
                task_id=task["task_id"],
                title=task["title"],
                owner=task["owner"],
                priority=task.get("priority", "medium"),
                due_date=task.get("due_date"),
                evidence=task.get("evidence", []),
                status=TaskState(task.get("status", TaskState.PROPOSED)),
                last_update=None,
                result=task.get("result", ""),
            )
        return case

    def _map_outcome(self, outcome: str) -> TaskState:
        outcome = outcome.strip().lower().replace(" ", "_")
        mapping = {
            "scheduled": TaskState.SCHEDULED,
            "completed": TaskState.COMPLETED,
            "blocked": TaskState.BLOCKED,
            "needs_clarification": TaskState.NEEDS_CLARIFICATION,
            "wrong_recipient": TaskState.WRONG_RECIPIENT,
        }
        return mapping.get(outcome, TaskState.NEEDS_CLARIFICATION)

    def _format_summary(self, case: Case) -> str:
        lines = [
            f"Case {case.case_id}",
            f"Subject: {normalize_ws(case.subject)}",
            "Tasks:",
        ]
        for task in case.tasks.values():
            lines.append(
                f"- [{task.task_id}] {task.title} | {task.status.value} | owner={task.owner} | priority={task.priority}"
            )
        return "\n".join(lines)

    def _load_owner_map(self) -> dict[str, str]:
        path = os.path.join(os.getcwd(), "config", "owners.json")
        if not os.path.exists(path):
            return {"coordinator": self.settings.coordinator_address}
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)

    def _is_approval(self, body: str) -> bool:
        lower = body.lower()
        return "approve" in lower or "approved" in lower

    def _is_status_request(self, body: str) -> bool:
        lower = body.lower()
        # Heuristic: treat as status request only if it looks like a question
        # and does NOT include clinical/result updates.
        request_phrases = [
            "status", "progress", "how is", "how are", "any news",
            "latest", "where are we", "what's the status", "whats the status",
            "send me", "can you send", "please send",
        ]
        if not any(kw in lower for kw in request_phrases) and "update" not in lower:
            return False
        # If the body includes concrete results or clinical details, treat as a reply/update.
        result_markers = [
            "fev1", "pft", "pulmonary function", "percent", "%", "results",
            "showed", "shows", "measured", "completed", "scheduled", "performed",
            "lab", "imaging", "ct", "mri", "echo",
        ]
        if any(m in lower for m in result_markers):
            return False
        # Prefer explicit question patterns.
        if "?" in lower:
            return True
        return "update" in lower

    def _send_outbound_requests(self, case: Case, manager: StateManager) -> None:
        for task in case.tasks.values():
            if task.status != TaskState.PROPOSED:
                continue
            recipient = self.owner_map.get(task.owner, self.settings.coordinator_address)
            draft = self.composer.draft_task_request(
                case_id=case.case_id,
                task_id=task.task_id,
                title=task.title,
                owner=task.owner,
                recipient=recipient,
                patient_label=case.patient_label,
                patient_mrn=case.patient_mrn,
                patient_context=self._build_task_context(case, task),
            )
            self.event_store.graph.send_mail(draft.subject, draft.body, draft.to, draft.cc)
            manager.update_task_state(task.task_id, TaskState.REQUESTED, utc_now())

    def _send_clarification_request(self, case_id: str, case: Case, clarifications: list, recipient: str) -> None:
        from coordination.email.html_templates import _wrap, _e, _BG, _BORDER, _MUTED, _LTEAL
        items = ""
        for d in clarifications:
            items += (
                f'<tr>'
                f'<td style="padding:10px 12px;border-bottom:1px solid {_BORDER};font-size:13px;">'
                f'<strong>{_e(d.title)}</strong></td>'
                f'<td style="padding:10px 12px;border-bottom:1px solid {_BORDER};font-size:13px;'
                f'color:#856404;">{_e(d.reason or "Please clarify")}</td>'
                f'</tr>'
            )
        table = (
            f'<table width="100%" cellpadding="0" cellspacing="0"'
            f' style="border:1px solid {_BORDER};border-radius:6px;border-collapse:collapse;margin-bottom:20px;">'
            f'<thead><tr style="background:{_BG};">'
            f'<th style="padding:8px 12px;text-align:left;font-size:11px;color:{_MUTED};'
            f'text-transform:uppercase;border-bottom:1px solid {_BORDER};">Task</th>'
            f'<th style="padding:8px 12px;text-align:left;font-size:11px;color:{_MUTED};'
            f'text-transform:uppercase;border-bottom:1px solid {_BORDER};">Question / Concern</th>'
            f'</tr></thead><tbody>{items}</tbody></table>'
        )
        content = (
            f'<p style="margin:0 0 16px;font-size:14px;">The following tasks require clarification before '
            f'we can proceed. Please reply with your guidance for each item, keeping '
            f'<code style="background:#E8F0FE;padding:1px 4px;border-radius:3px;">[CASE {_e(case_id)}]</code> '
            f'in the subject line.</p>'
            + table
        )
        subject = f"[CASE {case_id}] {case.patient_label or ''} — Clarification needed before proceeding"
        body = _wrap(content, title="Clarification Needed", subtitle=f"Case {case_id} · {case.patient_label}")
        self.event_store.graph.send_mail(subject=subject, body=body, to=[recipient], cc=[self.settings.coordinator_address])
        print(f"[approval] Sent clarification request for {len(clarifications)} task(s) to {recipient}")

    def _reply_recipients(self, case_sender: str, reply_sender: str) -> list[str]:
        recipients: list[str] = []
        for addr in (case_sender, reply_sender):
            addr = (addr or "").strip()
            if addr and addr not in recipients:
                recipients.append(addr)
        return recipients or [self.settings.coordinator_address]

    def _apply_reply_updates(self, case: Case, manager: StateManager, email: EmailMessage) -> bool:
        """Apply clinical updates in a reply to existing tasks and add new tasks."""
        updated = False
        tasks = [
            {"task_id": t.task_id, "title": t.title, "status": t.status.value}
            for t in case.tasks.values()
        ]
        result = self.reply_updater.update(
            subject=email.subject,
            sender=email.sender,
            body=email.body_text,
            tasks=tasks,
        )

        def _add_evidence(task: Task, evidence: list[str], notes: str | None) -> None:
            additions = [e for e in evidence if e]
            if additions:
                task.evidence = task.evidence + additions
            if notes:
                task.result = notes   # clinical result summary shown in Results column

        # Apply task status updates
        for upd in result.updates:
            task = case.tasks.get(upd.task_id)
            if not task:
                continue
            try:
                target_state = TaskState(upd.new_status)
            except ValueError:
                continue
            if task.status == target_state:
                _add_evidence(task, upd.evidence, upd.notes)
                updated = True
                continue
            if manager.update_task_state(task.task_id, target_state, utc_now()):
                _add_evidence(task, upd.evidence, upd.notes)
                updated = True

        # Apply case-level updates — only if the body actually contains signal for that field.
        # This guards against the LLM hallucinating values it read from the quoted snapshot table.
        if result.case_updates:
            body_lower = email.body_text.lower() if email.body_text else ""
            _DONOR_KEYWORDS = {"unrelated", "sibling", "haploidentical", "cord blood", "autologous",
                               "auto", "hla", "mismatch", "donor type", "matched", "mud"}
            body_has_donor_signal = any(kw in body_lower for kw in _DONOR_KEYWORDS)

            donor_type = str(result.case_updates.get("donor_type") or "").strip()
            current_treatment = str(result.case_updates.get("current_treatment") or "").strip()
            donor_eval_status = str(result.case_updates.get("donor_eval_status") or "").strip()
            donor_testing_status = str(result.case_updates.get("donor_testing_status") or "").strip()

            if donor_type and donor_type != case.donor_type and body_has_donor_signal:
                case.donor_type = donor_type
                case.revision += 1
                updated = True
            elif donor_type and not body_has_donor_signal:
                print(f"[reply_updater] Ignoring hallucinated donor_type={donor_type!r} (no donor keywords in body)")
            if current_treatment and current_treatment != case.current_treatment:
                case.current_treatment = current_treatment
                case.revision += 1
                updated = True
            if donor_eval_status and donor_eval_status != case.donor_eval_status:
                case.donor_eval_status = donor_eval_status
                case.revision += 1
                updated = True
            if donor_testing_status and donor_testing_status != case.donor_testing_status and body_has_donor_signal:
                case.donor_testing_status = donor_testing_status
                case.revision += 1
                updated = True
            elif donor_testing_status and not body_has_donor_signal:
                print(f"[reply_updater] Ignoring hallucinated donor_testing_status={donor_testing_status!r} (no donor keywords in body)")


        # Add any new tasks mentioned in the reply
        if result.new_tasks:
            existing_titles = {t.title.lower() for t in case.tasks.values()}
            next_idx = len(case.tasks) + 1
            for nt in result.new_tasks:
                if not nt.title:
                    continue
                if nt.title.lower() in existing_titles:
                    continue
                task_id = generate_task_id(next_idx)
                manager.add_task(
                    Task(
                        task_id=task_id,
                        title=nt.title,
                        owner=nt.owner or "coordinator",
                        priority=nt.priority or "medium",
                        due_date=nt.due_date,
                        evidence=nt.evidence,
                        status=TaskState.PROPOSED,
                        last_update=utc_now(),
                    )
                )
                existing_titles.add(nt.title.lower())
                next_idx += 1
                updated = True

        return updated

    def _send_case_match_clarification(
        self,
        recipient: str,
        patient_name: str,
        patient_mrn: str,
        candidates: list[dict],
    ) -> None:
        from coordination.email.html_templates import _wrap, _e, _BG, _BORDER, _MUTED
        rows = ""
        for item in candidates:
            label = item.get("name") or patient_name or "Unknown"
            rows += (
                f'<tr>'
                f'<td style="padding:8px 12px;border-bottom:1px solid {_BORDER};font-size:13px;">'
                f'{_e(label)}</td>'
                f'<td style="padding:8px 12px;border-bottom:1px solid {_BORDER};font-size:13px;">'
                f'<strong>{_e(item.get("case_id",""))}</strong></td>'
                f'<td style="padding:8px 12px;border-bottom:1px solid {_BORDER};font-size:12px;color:{_MUTED};">'
                f'{item.get("score", 0):.2f}</td>'
                f'</tr>'
            )
        table = ""
        if rows:
            table = (
                f'<table width="100%" cellpadding="0" cellspacing="0"'
                f' style="border:1px solid {_BORDER};border-radius:6px;border-collapse:collapse;margin:14px 0;">'
                f'<thead><tr style="background:{_BG};">'
                f'<th style="padding:8px 12px;text-align:left;font-size:11px;color:{_MUTED};'
                f'text-transform:uppercase;border-bottom:1px solid {_BORDER};">Patient</th>'
                f'<th style="padding:8px 12px;text-align:left;font-size:11px;color:{_MUTED};'
                f'text-transform:uppercase;border-bottom:1px solid {_BORDER};">Case ID</th>'
                f'<th style="padding:8px 12px;text-align:left;font-size:11px;color:{_MUTED};'
                f'text-transform:uppercase;border-bottom:1px solid {_BORDER};">Match</th>'
                f'</tr></thead><tbody>{rows}</tbody></table>'
            )
        pt = patient_name or ("MRN " + patient_mrn if patient_mrn else "unknown patient")
        content = (
            f"<p style='margin:0 0 12px;font-size:14px;'>"
            f"I found multiple possible matches for <strong>{_e(pt)}</strong> "
            f"or couldn't confirm the exact case.</p>"
            f"{table}"
            f"<p style='margin:0;font-size:13px;'>"
            f"Please reply with the case ID or MRN to send the latest snapshot."
            f"</p>"
        )
        subject = f"[CASE LOOKUP] Clarification needed for {patient_name or patient_mrn or 'patient'}"
        body = _wrap(content, title="Clarification Needed", subtitle="Please confirm the correct case")
        self.event_store.graph.send_mail(subject=subject, body=body, to=[recipient], cc=[self.settings.coordinator_address])
        print(f"[dedup] Sent case-match clarification to {recipient}")

    def _build_task_context(self, case: Case, task: Task) -> str:
        """Brief case context + referral reason."""
        parts: list[str] = []
        if case.subject:
            parts.append(f"Case summary: {case.subject}")
        if case.donor_type:
            parts.append(f"Donor type: {case.donor_type}")
        if task.evidence:
            parts.append(f"Referral reason: {task.evidence[-1]}")
        return " | ".join(parts)
