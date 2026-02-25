from __future__ import annotations

import html as _html_mod
import os
import re as _re
import time
from datetime import datetime, timezone
from html.parser import HTMLParser

from coordination.agents.approval import TaskApprovalAgent
from coordination.agents.classifier import IntakeClassifier
from coordination.agents.task_extractor import TaskExtractor
from coordination.agents.task_normalizer import TaskNormalizer
from coordination.agents.reply_interpreter import ReplyInterpreter
from coordination.agents.reply_updater import ReplyUpdater
from coordination.agents.composer import CommunicationComposer
from coordination.config import load_settings
from coordination.email.graph_client import GraphClient, GraphConfig
from coordination.email.event_store import EmailEventStore
from coordination.llm.client import LlamaCppClient, LLMConfig
from coordination.models import EmailMessage, Attachment
from coordination.processor import Processor
from coordination.storage.seen_cache import SeenCache
from coordination.storage.sequence import Sequence
from coordination.storage.patient_index import PatientIndex


def _strip_html(html: str) -> str:
    """Strip HTML tags and decode entities, returning plain text."""
    class _Stripper(HTMLParser):
        def __init__(self) -> None:
            super().__init__()
            self._parts: list[str] = []

        def handle_data(self, data: str) -> None:
            self._parts.append(data)

        def handle_entityref(self, name: str) -> None:  # type: ignore[override]
            self._parts.append(_html_mod.unescape(f"&{name};"))

        def handle_charref(self, name: str) -> None:  # type: ignore[override]
            self._parts.append(_html_mod.unescape(f"&#{name};"))

    stripper = _Stripper()
    stripper.feed(html)
    return _re.sub(r"\s+", " ", "".join(stripper._parts)).strip()


def _parse_message(message: dict, attachments: list[Attachment] | None = None) -> EmailMessage:
    sender = message.get("from", {}).get("emailAddress", {}).get("address", "")
    to_list = [r.get("emailAddress", {}).get("address", "") for r in message.get("toRecipients", [])]
    cc_list = [r.get("emailAddress", {}).get("address", "") for r in message.get("ccRecipients", [])]
    raw_body = message.get("body", {}).get("content", "")
    body = _strip_html(raw_body) if raw_body.strip().startswith("<") else raw_body
    received = message.get("receivedDateTime")
    if received:
        received_at = datetime.fromisoformat(received.replace("Z", "+00:00"))
    else:
        received_at = datetime.now(tz=timezone.utc)
    return EmailMessage(
        message_id=message.get("id", ""),
        subject=message.get("subject", ""),
        sender=sender,
        to=to_list,
        cc=cc_list,
        received_at=received_at,
        body_text=body,
        attachments=attachments or [],
        thread_id=message.get("conversationId"),
    )


def build_processor(settings, data_dir: str = "") -> Processor:
    llm_config = LLMConfig(
        endpoint=settings.llm_endpoint,
        model=settings.llm_model,
        max_tokens=settings.llm_max_tokens,
        temperature=settings.llm_temperature,
    )
    llm = LlamaCppClient(llm_config) if settings.llm_endpoint else None

    classifier = IntakeClassifier(llm)
    extractor = TaskExtractor(llm)
    normalizer = TaskNormalizer(llm, os.path.join(os.getcwd(), "config", "task_vocab.json"))
    reply_interpreter = ReplyInterpreter(llm)
    reply_updater = ReplyUpdater(llm)
    approval_agent = TaskApprovalAgent(llm)
    composer = CommunicationComposer(settings.coordinator_address)

    graph = GraphClient(
        GraphConfig(
            tenant_id=settings.graph_tenant_id,
            client_id=settings.graph_client_id,
            client_secret=settings.graph_client_secret,
            user_id=settings.graph_user_id,
            scopes=settings.graph_scopes,
        )
    )
    event_store = EmailEventStore(graph, settings.coordinator_address)

    patient_index_path = os.path.join(data_dir or settings.data_dir, "patients.json")
    patient_index = PatientIndex(patient_index_path)

    return Processor(
        settings=settings,
        classifier=classifier,
        extractor=extractor,
        normalizer=normalizer,
        reply_interpreter=reply_interpreter,
        reply_updater=reply_updater,
        approval_agent=approval_agent,
        composer=composer,
        event_store=event_store,
        patient_index=patient_index,
    )


def main() -> None:
    import queue
    import threading

    settings = load_settings()
    data_dir = settings.data_dir
    os.makedirs(data_dir, exist_ok=True)

    seen = SeenCache(os.path.join(data_dir, "seen.json"))
    seq = Sequence(os.path.join(data_dir, "seq.json"))

    processor = build_processor(settings, data_dir=data_dir)
    graph = processor.event_store.graph
    coordinator = settings.coordinator_address.lower()

    poll_interval = int(os.environ.get("POLL_INTERVAL_SECONDS", "10"))
    print(f"Polling agent inbox every {poll_interval}s. Press Ctrl-C to stop.")

    # Thread-safe queue of (message_id, raw_message_dict)
    work_queue: queue.Queue = queue.Queue()

    def _is_internal(email: EmailMessage) -> bool:
        """Return True for self-sent snapshots/events that should be ignored."""
        if email.sender.lower() == coordinator:
            return True
        if email.subject.upper().startswith("CASE "):
            return True
        return False

    def poll_thread() -> None:
        """Background thread: poll inbox every poll_interval seconds."""
        while True:
            try:
                messages = graph.poll_inbox(top=20)
                new = 0
                for message in messages:
                    message_id = message.get("id", "")
                    if not message_id or seen.contains(message_id):
                        continue
                    email = _parse_message(message)
                    if _is_internal(email):
                        seen.add(message_id)
                        continue
                    seen.add(message_id)   # mark now to prevent double-enqueue
                    work_queue.put((message_id, message))
                    new += 1
                if new:
                    print(f"[poll] Queued {new} new message(s) for processing.")
            except Exception as exc:
                print(f"[poll] ERROR fetching inbox: {exc}")
            time.sleep(poll_interval)

    t = threading.Thread(target=poll_thread, daemon=True)
    t.start()

    # Main thread: process messages from the queue (blocks during LLM calls)
    while True:
        try:
            message_id, message = work_queue.get(timeout=1)
        except queue.Empty:
            continue
        attachments: list[Attachment] = []
        try:
            if not message.get("hasAttachments"):
                print(f"[worker] hasAttachments=false for {message_id}, attempting attachment fetch anyway")
            for att in graph.list_attachments(message_id):
                if att.get("isInline"):
                    continue
                name = att.get("name", "")
                content_type = att.get("contentType", "")
                if not name and not content_type:
                    continue
                content_bytes = b""
                if att.get("contentBytes"):
                    import base64
                    content_bytes = base64.b64decode(att["contentBytes"])
                else:
                    content_bytes = graph.get_attachment_content(message_id, att.get("id", ""))
                if content_bytes:
                    attachments.append(
                        Attachment(
                            name=name,
                            content_type=content_type,
                            content_bytes=content_bytes,
                        )
                    )
            if attachments:
                print(f"[worker] fetched {len(attachments)} attachment(s) for {message_id}")
        except Exception as exc:
            print(f"[worker] WARNING: failed to fetch attachments: {exc}")
        email = _parse_message(message, attachments=attachments)
        print(f"[worker] Processing: {email.subject!r} from {email.sender}")
        try:
            processor.process_email(email, case_seq=seq.next_case())
            print(f"[worker] Done: {email.subject!r}")
        except Exception as exc:
            print(f"[worker] ERROR processing {message_id}: {exc}")
        work_queue.task_done()


if __name__ == "__main__":
    main()
