from pathlib import Path

from ascend.domain.models import Task, TaskCommunicationIntent, TaskPriority
from ascend.infrastructure.communications import (
    ContactManager,
    OutboxDispatcher,
    OutboxRepository,
    TemplateRenderer,
)
from ascend.infrastructure.database import DatabaseManager


def test_contact_manager_roundtrip(tmp_path: Path) -> None:
    mgr = ContactManager(tmp_path / "contacts.json")
    assert mgr.list_all() == []
    assert mgr.get("secretary") is None

    contact = mgr.save_contact("secretary", "Cris", "cris@example.com", "+5511999")
    assert contact.key == "secretary"
    assert contact.name == "Cris"
    assert contact.email == "cris@example.com"

    fetched = mgr.get("secretary")
    assert fetched is not None
    assert fetched.name == "Cris"

    all_contacts = mgr.list_all()
    assert len(all_contacts) == 1


def test_template_renderer(tmp_path: Path) -> None:
    tpl_dir = tmp_path / "templates"
    tpl_dir.mkdir()
    (tpl_dir / "test.j2").write_text("Hello {{ name }}!")
    renderer = TemplateRenderer(tpl_dir)
    result = renderer.render("test.j2", {"name": "Cris"})
    assert result == "Hello Cris!"


def test_template_renderer_email(tmp_path: Path) -> None:
    tpl_dir = tmp_path / "templates"
    tpl_dir.mkdir()
    (tpl_dir / "email.j2").write_text("Subject: Test — {{ title }}\n\nBody line.\n")
    renderer = TemplateRenderer(tpl_dir)
    subject, body = renderer.render_email("email.j2", {"title": "Meeting"})
    assert subject == "Test — Meeting"
    assert "Body line." in body


def test_outbox_repository_save_and_list(tmp_path: Path) -> None:
    db = DatabaseManager(tmp_path / "test.db")
    repo = OutboxRepository(db)
    from ascend.domain.models import OutboxMessage

    msg = OutboxMessage(
        task_id="task-1",
        channel="email",
        recipient="test@example.com",
        template_id="test.j2",
    )
    saved = repo.save(msg)
    assert saved.status.value == "pending"

    pending = repo.list_pending()
    assert len(pending) == 1
    assert pending[0].recipient == "test@example.com"

    all_msgs = repo.list_all()
    assert len(all_msgs) == 1


def test_outbox_enqueue_for_task(tmp_path: Path) -> None:
    db = DatabaseManager(tmp_path / "test.db")
    repo = OutboxRepository(db)

    contacts_path = tmp_path / "contacts.json"
    mgr = ContactManager(contacts_path)
    mgr.save_contact("secretary", "Cris", "cris@example.com", "+5511999")

    project_root = Path(__file__).resolve().parent.parent
    renderer = TemplateRenderer(project_root / "templates")

    dispatcher = OutboxDispatcher(
        outbox_repo=repo,
        template_renderer=renderer,
        contact_manager=mgr,
        gmail_adapter=None,
    )

    task = Task(
        title="Confirm meeting room",
        priority=TaskPriority.HIGH,
        due_date="2026-08-10",
        tags=["operations"],
    )
    messages = dispatcher.enqueue_for_task(task, TaskCommunicationIntent.DELEGATE, "secretary")
    assert len(messages) == 2
    channels = {m.channel for m in messages}
    assert channels == {"email", "sms"}
    assert all(m.status.value == "pending" for m in messages)
