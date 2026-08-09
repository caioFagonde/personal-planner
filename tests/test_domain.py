from ascend.domain.models import (
    Note,
    Task,
    TaskPriority,
    TaskStatus,
    TodayDashboard,
)


def test_task_creation_defaults() -> None:
    task = Task(title="Test Task")
    assert task.title == "Test Task"
    assert task.status == TaskStatus.TODO
    assert task.priority == TaskPriority.MED
    assert task.id is not None


def test_note_creation() -> None:
    note = Note(title="Architecture Note", path="arch.md", tags=["arch", "design"])
    assert note.title == "Architecture Note"
    assert note.path == "arch.md"
    assert "arch" in note.tags


def test_today_dashboard_projection() -> None:
    today = TodayDashboard(
        date="2026-08-06",
        openTaskCount=4,
        recentNotes=["Note 1", "Note 2"],
        studyMinutes=60,
        syncStatus="IDLE",
        healthStatus="OK",
    )
    assert today.openTaskCount == 4
    assert today.studyMinutes == 60
    assert today.syncStatus == "IDLE"
