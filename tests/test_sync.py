from datetime import UTC, datetime
from pathlib import Path

from ascend.infrastructure.database import DatabaseManager
from ascend.infrastructure.sync import SyncReconciler


def test_sync_reconciler_dry_run_safety(tmp_path: Path) -> None:
    db = DatabaseManager(tmp_path / "test.db")
    vault_path = tmp_path / "vault"
    vault_path.mkdir()

    local_note = vault_path / "note.md"
    local_note.write_text("Local content", encoding="utf-8")

    reconciler = SyncReconciler(db, vault_path)

    remote_states = [
        {
            "id": "rem_1",
            "path": "note.md",
            "hash": "different_remote_hash",
            "content": "Remote content",
        }
    ]

    plan = reconciler.plan_reconciliation(remote_states, dry_run=True)
    assert plan.dry_run is True
    assert len(plan.actions) == 1
    assert plan.actions[0].action_type == "CONFLICT"

    assert local_note.read_text(encoding="utf-8") == "Local content"


def test_sync_conflict_preserves_both_sides(tmp_path: Path) -> None:
    db = DatabaseManager(tmp_path / "test.db")
    vault_path = tmp_path / "vault"
    vault_path.mkdir()

    local_note = vault_path / "note.md"
    local_note.write_text("Local modified content", encoding="utf-8")

    reconciler = SyncReconciler(db, vault_path)

    now = datetime.now(UTC)
    reconciler._save_mapping("note.md", "rem_1", "old_local_hash", "old_remote_hash", now)

    remote_states = [
        {
            "id": "rem_1",
            "path": "note.md",
            "hash": "new_remote_hash",
            "content": "Remote modified content",
        }
    ]

    plan = reconciler.plan_reconciliation(remote_states, dry_run=False)
    assert len(plan.actions) == 1
    assert plan.actions[0].action_type == "CONFLICT"

    assert local_note.read_text(encoding="utf-8") == "Local modified content"

    conflicts = reconciler.get_conflicts()
    assert len(conflicts) == 1
    conflict_file = vault_path / conflicts[0].conflict_path
    assert conflict_file.exists()
    assert conflict_file.read_text(encoding="utf-8") == "Remote modified content"


def test_sync_local_only_plans_push(tmp_path: Path) -> None:
    db = DatabaseManager(tmp_path / "test.db")
    vault_path = tmp_path / "vault"
    vault_path.mkdir()
    (vault_path / "local.md").write_text("local", encoding="utf-8")

    reconciler = SyncReconciler(db, vault_path)
    plan = reconciler.plan_reconciliation([], dry_run=True)

    assert [action.action_type for action in plan.actions] == ["PUSH"]
    assert plan.actions[0].entity_path == "local.md"
