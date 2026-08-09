from pathlib import Path

from ascend.application.services import AscendServices
from ascend.config import Settings


def test_ascend_services_end_to_end_flow(tmp_path: Path) -> None:
    settings = Settings(home=tmp_path, vault_path=tmp_path / "vault")
    services = AscendServices(settings)

    # Seed demo
    res = services.seed_demo_data()
    assert res["tasks"] == 4
    assert res["notes"] == 2

    # Check Today Dashboard
    today = services.get_today_dashboard()
    assert today.openTaskCount == 4
    assert len(today.recentNotes) == 2

    # Check Health
    health = services.get_health()
    assert health.status == "ok"
    assert "sqlite_wal" in health.capabilities
    assert "google_drive" in health.adapters

    # Task done
    tasks = services.list_tasks(pending_only=True)
    done_task = services.complete_task(tasks[0].id)
    assert done_task is not None
    assert done_task.status.value == "done"

    updated_today = services.get_today_dashboard()
    assert updated_today.openTaskCount == 3

    # Study session start/stop
    services.start_study("Compiler Design")
    assert services.get_active_study() is not None
    stopped = services.stop_study()
    assert stopped is not None
    assert stopped.ended_at is not None


def test_google_drive_folder_setting_persists(tmp_path) -> None:
    from ascend.config import Settings

    settings = Settings(home=tmp_path / "data", config_home=tmp_path / "config")
    first = AscendServices(settings)
    assert first.set_google_drive_folder("My Ascend Vault") == "My Ascend Vault"

    second = AscendServices(Settings(home=tmp_path / "data", config_home=tmp_path / "config"))
    assert second.google_drive_adapter.repository_folder == "My Ascend Vault"
