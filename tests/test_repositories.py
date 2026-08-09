from pathlib import Path

from ascend.domain.models import Note, StudySession, Task, TaskPriority
from ascend.infrastructure.database import DatabaseManager
from ascend.infrastructure.repositories import (
    SQLiteNoteRepository,
    SQLiteStudyRepository,
    SQLiteTaskRepository,
)
from ascend.infrastructure.vault import VaultManager


def test_task_repository_operations(tmp_path: Path) -> None:
    db = DatabaseManager(tmp_path / "test.db")
    repo = SQLiteTaskRepository(db)

    task = Task(title="Repository Task Test", priority=TaskPriority.HIGH)
    added = repo.add(task)
    assert added.id == task.id

    all_tasks = repo.list_all()
    assert len(all_tasks) == 1
    assert all_tasks[0].title == "Repository Task Test"

    completed = repo.mark_done(task.id)
    assert completed is not None
    assert completed.status.value == "done"

    pending = repo.list_pending()
    assert len(pending) == 0


def test_note_repository_search(tmp_path: Path) -> None:
    db = DatabaseManager(tmp_path / "test.db")
    vault = VaultManager(tmp_path / "vault")
    repo = SQLiteNoteRepository(db, vault)

    n1 = Note(
        title="Python Architecture",
        path="python.md",
        tags=["python", "core"],
        content="Local-first design pattern.",
    )
    n2 = Note(
        title="Kotlin Android UI",
        path="android.md",
        tags=["kotlin", "android"],
        content="Jetpack Compose UI screen.",
    )

    repo.save(n1)
    repo.save(n2)

    results = repo.search("python")
    assert len(results) == 1
    assert results[0].title == "Python Architecture"

    tag_results = repo.search("android")
    assert len(tag_results) == 1
    assert tag_results[0].title == "Kotlin Android UI"


def test_study_repository_session_tracking(tmp_path: Path) -> None:
    db = DatabaseManager(tmp_path / "test.db")
    repo = SQLiteStudyRepository(db)

    session = StudySession(subject="Algorithms", duration_minutes=30)
    saved = repo.save(session)
    assert saved.id == session.id

    assert repo.get_today_minutes() == 30
