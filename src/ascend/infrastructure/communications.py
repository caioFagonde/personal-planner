from __future__ import annotations

import hashlib
import json
import logging
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from jinja2 import Environment, FileSystemLoader, TemplateNotFound

from ascend.domain.models import (
    ContactProfile,
    OutboxMessage,
    OutboxStatus,
    Task,
    TaskCommunicationIntent,
)
from ascend.infrastructure.adapters import AdapterError, GmailSendingAdapter
from ascend.infrastructure.database import DatabaseManager, OutboxMessageModel

logger = logging.getLogger(__name__)


class ContactManager:
    def __init__(self, config_path: Path):
        self.config_path = config_path

    def _load(self) -> dict[str, Any]:
        if not self.config_path.exists():
            return {}
        try:
            return json.loads(self.config_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return {}

    def _save(self, data: dict[str, Any]) -> None:
        self.config_path.parent.mkdir(parents=True, exist_ok=True)
        self.config_path.write_text(
            json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8"
        )

    def get(self, key: str) -> ContactProfile | None:
        data = self._load()
        contacts = data.get("contacts", {})
        entry = contacts.get(key)
        if not entry:
            return None
        return ContactProfile(
            key=key,
            name=str(entry.get("name", key)),
            email=str(entry.get("email", "")),
            phone=str(entry.get("phone", "")),
        )

    def list_all(self) -> list[ContactProfile]:
        data = self._load()
        contacts = data.get("contacts", {})
        return [
            ContactProfile(
                key=k,
                name=str(v.get("name", k)),
                email=str(v.get("email", "")),
                phone=str(v.get("phone", "")),
            )
            for k, v in contacts.items()
        ]

    def save_contact(self, key: str, name: str, email: str = "", phone: str = "") -> ContactProfile:
        data = self._load()
        if "contacts" not in data:
            data["contacts"] = {}
        data["contacts"][key] = {"name": name, "email": email, "phone": phone}
        self._save(data)
        return ContactProfile(key=key, name=name, email=email, phone=phone)


class TemplateRenderer:
    def __init__(self, templates_dir: Path):
        self.templates_dir = templates_dir
        if templates_dir.exists():
            self.env = Environment(
                loader=FileSystemLoader(str(templates_dir)),
                autoescape=False,
                keep_trailing_newline=True,
            )
        else:
            self.env = None

    def render(self, template_id: str, context: dict[str, Any]) -> str:
        if not self.env:
            raise AdapterError(f"Templates directory does not exist: {self.templates_dir}")
        try:
            template = self.env.get_template(template_id)
        except TemplateNotFound as exc:
            raise AdapterError(f"Template not found: {template_id}") from exc
        return template.render(**context)

    def render_email(self, template_id: str, context: dict[str, Any]) -> tuple[str, str]:
        rendered = self.render(template_id, context)
        lines = rendered.strip().splitlines()
        subject = ""
        body_start = 0
        if lines and lines[0].startswith("Subject:"):
            subject = lines[0].removeprefix("Subject:").strip()
            body_start = 1
            while body_start < len(lines) and not lines[body_start].strip():
                body_start += 1
        body = "\n".join(lines[body_start:]).strip()
        return subject, body


class OutboxRepository:
    def __init__(self, db: DatabaseManager):
        self.db = db

    def _to_domain(self, model: OutboxMessageModel) -> OutboxMessage:
        return OutboxMessage(
            id=str(model.id),
            task_id=model.task_id,
            channel=str(model.channel),
            recipient=str(model.recipient),
            template_id=str(model.template_id),
            rendered_payload_hash=model.rendered_payload_hash,
            status=OutboxStatus(model.status),
            attempt_count=int(model.attempt_count),
            next_attempt_at=model.next_attempt_at.replace(tzinfo=UTC)
            if model.next_attempt_at
            else None,
            provider_message_id=model.provider_message_id,
            created_at=model.created_at.replace(tzinfo=UTC),
            sent_at=model.sent_at.replace(tzinfo=UTC) if model.sent_at else None,
            last_error=model.last_error,
        )

    def save(self, msg: OutboxMessage) -> OutboxMessage:
        with self.db.get_session() as session:
            existing = (
                session.query(OutboxMessageModel).filter(OutboxMessageModel.id == msg.id).first()
            )
            if existing:
                existing.status = msg.status.value
                existing.attempt_count = msg.attempt_count
                existing.next_attempt_at = (
                    msg.next_attempt_at.replace(tzinfo=None) if msg.next_attempt_at else None
                )
                existing.provider_message_id = msg.provider_message_id
                existing.sent_at = msg.sent_at.replace(tzinfo=None) if msg.sent_at else None
                existing.last_error = msg.last_error
                session.commit()
                return self._to_domain(existing)
            model = OutboxMessageModel(
                id=msg.id,
                task_id=msg.task_id,
                channel=msg.channel,
                recipient=msg.recipient,
                template_id=msg.template_id,
                rendered_payload_hash=msg.rendered_payload_hash,
                status=msg.status.value,
                attempt_count=msg.attempt_count,
                next_attempt_at=msg.next_attempt_at.replace(tzinfo=None)
                if msg.next_attempt_at
                else None,
                provider_message_id=msg.provider_message_id,
                created_at=msg.created_at.replace(tzinfo=None),
                sent_at=msg.sent_at.replace(tzinfo=None) if msg.sent_at else None,
                last_error=msg.last_error,
            )
            session.add(model)
            session.commit()
            return self._to_domain(model)

    def list_pending(self) -> list[OutboxMessage]:
        now = datetime.now(UTC).replace(tzinfo=None)
        with self.db.get_session() as session:
            models = (
                session.query(OutboxMessageModel)
                .filter(
                    OutboxMessageModel.status.in_(["pending", "retry"]),
                    (OutboxMessageModel.next_attempt_at.is_(None))
                    | (OutboxMessageModel.next_attempt_at <= now),
                )
                .order_by(OutboxMessageModel.created_at.asc())
                .all()
            )
            return [self._to_domain(m) for m in models]

    def list_all(self) -> list[OutboxMessage]:
        with self.db.get_session() as session:
            models = (
                session.query(OutboxMessageModel)
                .order_by(OutboxMessageModel.created_at.desc())
                .all()
            )
            return [self._to_domain(m) for m in models]

    def list_for_task(self, task_id: str) -> list[OutboxMessage]:
        with self.db.get_session() as session:
            models = (
                session.query(OutboxMessageModel)
                .filter(OutboxMessageModel.task_id == task_id)
                .order_by(OutboxMessageModel.created_at.desc())
                .all()
            )
            return [self._to_domain(m) for m in models]


class OutboxDispatcher:
    MAX_ATTEMPTS = 3

    def __init__(
        self,
        outbox_repo: OutboxRepository,
        template_renderer: TemplateRenderer,
        contact_manager: ContactManager,
        gmail_adapter: GmailSendingAdapter | None = None,
    ):
        self.outbox_repo = outbox_repo
        self.renderer = template_renderer
        self.contacts = contact_manager
        self.gmail = gmail_adapter

    def enqueue_for_task(
        self,
        task: Task,
        intent: TaskCommunicationIntent,
        contact_key: str,
        channels: list[str] | None = None,
        template_base: str = "secretary-task",
    ) -> list[OutboxMessage]:
        contact = self.contacts.get(contact_key)
        if not contact:
            raise AdapterError(f"Contact '{contact_key}' not found in contacts configuration")

        if channels is None:
            channels = []
            if contact.email:
                channels.append("email")
            if contact.phone:
                channels.append("sms")
        if not channels:
            raise AdapterError(f"Contact '{contact_key}' has no email or phone configured")

        intent_label = (
            "Nova tarefa" if intent == TaskCommunicationIntent.NOTIFY else "Tarefa delegada"
        )
        context = {
            "task": task,
            "contact": contact,
            "intent": intent.value,
            "intent_label": intent_label,
        }

        messages: list[OutboxMessage] = []
        for channel in channels:
            template_id = f"communications/{template_base}.{channel}.j2"
            rendered = self.renderer.render(template_id, context)
            payload_hash = hashlib.sha256(rendered.encode("utf-8")).hexdigest()
            msg = OutboxMessage(
                task_id=task.id,
                channel=channel,
                recipient=contact.email if channel == "email" else contact.phone,
                template_id=template_id,
                rendered_payload_hash=payload_hash,
            )
            messages.append(self.outbox_repo.save(msg))
        return messages

    def dispatch_pending(self) -> list[OutboxMessage]:
        pending = self.outbox_repo.list_pending()
        results: list[OutboxMessage] = []
        for msg in pending:
            results.append(self._dispatch_one(msg))
        return results

    def _dispatch_one(self, msg: OutboxMessage) -> OutboxMessage:
        msg.attempt_count += 1
        if msg.channel == "email":
            return self._send_email(msg)
        elif msg.channel == "sms":
            msg.status = OutboxStatus.PENDING
            msg.last_error = "SMS channel: awaiting Android relay (not yet implemented)"
            return self.outbox_repo.save(msg)
        else:
            msg.status = OutboxStatus.FAILED
            msg.last_error = f"Unknown channel: {msg.channel}"
            return self.outbox_repo.save(msg)

    def _send_email(self, msg: OutboxMessage) -> OutboxMessage:
        if not self.gmail:
            msg.status = OutboxStatus.FAILED
            msg.last_error = "Gmail adapter not configured"
            return self.outbox_repo.save(msg)

        contact = None
        if msg.task_id:
            for c in self.contacts.list_all():
                if c.email == msg.recipient:
                    contact = c
                    break
        context = {
            "task": type(
                "T",
                (),
                {
                    "id": msg.task_id,
                    "title": "Task",
                    "due_date": None,
                    "priority": "med",
                    "tags": [],
                },
            )(),
            "contact": contact
            or ContactProfile(key="unknown", name=msg.recipient, email=msg.recipient),
            "intent": "notify",
            "intent_label": "Nova tarefa",
        }

        try:
            subject, body = self.renderer.render_email(msg.template_id, context)
        except AdapterError:
            subject = "[ASCEND] Notification"
            body = f"Task notification for: {msg.recipient}"

        try:
            result = self.gmail.send_email(
                to=msg.recipient,
                subject=subject,
                body=body,
            )
            msg.status = OutboxStatus.SENT
            msg.sent_at = datetime.now(UTC)
            msg.provider_message_id = result.get("message_id", "")
        except AdapterError as exc:
            if msg.attempt_count >= self.MAX_ATTEMPTS:
                msg.status = OutboxStatus.FAILED
            else:
                msg.status = OutboxStatus.RETRY
                msg.next_attempt_at = datetime.now(UTC) + timedelta(minutes=2**msg.attempt_count)
            msg.last_error = str(exc)

        return self.outbox_repo.save(msg)
