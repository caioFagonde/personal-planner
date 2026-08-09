from __future__ import annotations

import hashlib
from datetime import UTC, datetime
from pathlib import Path

from ascend.domain.models import ReconciliationAction, ReconciliationPlan, SyncConflict, SyncMapping
from ascend.infrastructure.database import DatabaseManager, SyncConflictModel, SyncMappingModel


class SyncReconciler:
    """Pure-ish reconciliation planner plus safe local pull/conflict application.

    Uploads are intentionally executed by the remote adapter/orchestrator. This class
    owns comparison, local writes, conflict preservation, and mapping baselines.
    """

    def __init__(self, db: DatabaseManager, vault_path: Path):
        self.db = db
        self.vault_path = vault_path.resolve()

    @staticmethod
    def hash_bytes(content: bytes) -> str:
        return hashlib.sha256(content).hexdigest()

    @classmethod
    def hash_path(cls, path: Path) -> str:
        h = hashlib.sha256()
        with path.open("rb") as handle:
            for chunk in iter(lambda: handle.read(1024 * 1024), b""):
                h.update(chunk)
        return h.hexdigest()

    def get_mappings(self) -> list[SyncMapping]:
        with self.db.get_session() as session:
            models = session.query(SyncMappingModel).all()
            return [
                SyncMapping(
                    id=str(m.id),
                    local_path=str(m.local_path),
                    remote_id=str(m.remote_id),
                    remote_hash=m.remote_hash,
                    local_hash=m.local_hash,
                    last_synced_at=m.last_synced_at.replace(tzinfo=UTC)
                    if m.last_synced_at
                    else None,
                    sync_token=m.sync_token,
                )
                for m in models
            ]

    def get_conflicts(self) -> list[SyncConflict]:
        with self.db.get_session() as session:
            models = (
                session.query(SyncConflictModel).filter(SyncConflictModel.resolved.is_(False)).all()
            )
            return [
                SyncConflict(
                    id=str(m.id),
                    local_path=str(m.local_path),
                    remote_id=str(m.remote_id),
                    conflict_path=str(m.conflict_path),
                    detected_at=m.detected_at.replace(tzinfo=UTC),
                    resolved=bool(m.resolved),
                    resolution_notes=m.resolution_notes,
                )
                for m in models
            ]

    def plan_reconciliation(
        self, remote_states: list[dict[str, str]], dry_run: bool = True
    ) -> ReconciliationPlan:
        now = datetime.now(UTC)
        actions: list[ReconciliationAction] = []
        local_files = {
            str(path.relative_to(self.vault_path)): path
            for path in self.vault_path.glob("**/*.md")
            if path.is_file()
        }
        remote_by_path = {str(item["path"]): item for item in remote_states}
        mappings = {mapping.local_path: mapping for mapping in self.get_mappings()}

        for path in sorted(set(local_files) | set(remote_by_path)):
            local_file = local_files.get(path)
            remote = remote_by_path.get(path)
            mapping = mappings.get(path)

            if local_file is None and remote is not None:
                action = ReconciliationAction(
                    action_type="PULL",
                    entity_path=path,
                    remote_id=remote["id"],
                    details="Remote-only Markdown file will be added to the local vault.",
                )
                actions.append(action)
                if not dry_run:
                    self._apply_pull(path, remote, now)
                continue

            if local_file is not None and remote is None:
                actions.append(
                    ReconciliationAction(
                        action_type="PUSH",
                        entity_path=path,
                        remote_id=mapping.remote_id if mapping else None,
                        details="Local-only Markdown file requires upload.",
                    )
                )
                continue

            assert local_file is not None and remote is not None
            local_hash = self.hash_path(local_file)
            remote_hash = str(
                remote.get("hash") or self.hash_bytes(remote.get("content", "").encode("utf-8"))
            )

            if local_hash == remote_hash:
                actions.append(
                    ReconciliationAction(
                        action_type="NO_CHANGE",
                        entity_path=path,
                        remote_id=remote["id"],
                        details="Content hashes match.",
                    )
                )
                if not dry_run:
                    self.record_mapping(path, remote["id"], local_hash, remote_hash, now)
                continue

            if mapping is None:
                actions.append(
                    ReconciliationAction(
                        action_type="CONFLICT",
                        entity_path=path,
                        remote_id=remote["id"],
                        details="First-contact divergence: both sides exist with different content; preserving both.",
                    )
                )
                if not dry_run:
                    self._handle_conflict(path, remote["id"], str(remote.get("content", "")), now)
                continue

            local_changed = local_hash != mapping.local_hash
            remote_changed = remote_hash != mapping.remote_hash
            if local_changed and remote_changed:
                actions.append(
                    ReconciliationAction(
                        action_type="CONFLICT",
                        entity_path=path,
                        remote_id=remote["id"],
                        details="Local and remote both changed since the last sync; preserving both.",
                    )
                )
                if not dry_run:
                    self._handle_conflict(path, remote["id"], str(remote.get("content", "")), now)
            elif local_changed:
                actions.append(
                    ReconciliationAction(
                        action_type="PUSH",
                        entity_path=path,
                        remote_id=remote["id"],
                        details="Only the local version changed since the last sync.",
                    )
                )
            elif remote_changed:
                actions.append(
                    ReconciliationAction(
                        action_type="PULL",
                        entity_path=path,
                        remote_id=remote["id"],
                        details="Only the remote version changed since the last sync.",
                    )
                )
                if not dry_run:
                    self._apply_pull(path, remote, now)
            else:
                actions.append(
                    ReconciliationAction(
                        action_type="CONFLICT",
                        entity_path=path,
                        remote_id=remote["id"],
                        details="Sync baseline is inconsistent; refusing to choose a winner.",
                    )
                )

        return ReconciliationPlan(
            adapter_name="google_drive", dry_run=dry_run, actions=actions, timestamp=now
        )

    def _apply_pull(self, local_path: str, remote: dict[str, str], now: datetime) -> None:
        content = remote.get("content")
        if content is None:
            raise ValueError(f"Remote content missing for pull: {local_path}")
        destination = (self.vault_path / local_path).resolve()
        destination.relative_to(self.vault_path)
        destination.parent.mkdir(parents=True, exist_ok=True)
        temp = destination.with_name(f".{destination.name}.ascend-sync-tmp")
        temp.write_text(content, encoding="utf-8")
        temp.replace(destination)
        digest = self.hash_path(destination)
        remote_hash = str(remote.get("hash") or digest)
        self.record_mapping(local_path, remote["id"], digest, remote_hash, now)

    def _handle_conflict(
        self, local_path: str, remote_id: str, remote_content: str, now: datetime
    ) -> None:
        source = Path(local_path)
        conflict_name = str(
            source.with_name(f"{source.stem}.remote-conflict-{int(now.timestamp())}{source.suffix}")
        )
        conflict_file = (self.vault_path / conflict_name).resolve()
        conflict_file.relative_to(self.vault_path)
        conflict_file.parent.mkdir(parents=True, exist_ok=True)
        conflict_file.write_text(remote_content, encoding="utf-8")
        conflict_obj = SyncConflict(
            local_path=local_path,
            remote_id=remote_id,
            conflict_path=conflict_name,
            detected_at=now,
        )
        with self.db.get_session() as session:
            session.add(
                SyncConflictModel(
                    id=conflict_obj.id,
                    local_path=conflict_obj.local_path,
                    remote_id=conflict_obj.remote_id,
                    conflict_path=conflict_obj.conflict_path,
                    detected_at=now.replace(tzinfo=None),
                    resolved=False,
                )
            )
            session.commit()

    def record_mapping(
        self,
        local_path: str,
        remote_id: str,
        local_hash: str,
        remote_hash: str,
        now: datetime | None = None,
    ) -> None:
        now = now or datetime.now(UTC)
        with self.db.get_session() as session:
            existing = (
                session.query(SyncMappingModel)
                .filter(SyncMappingModel.local_path == local_path)
                .first()
            )
            if existing:
                existing.remote_id = remote_id
                existing.local_hash = local_hash
                existing.remote_hash = remote_hash
                existing.last_synced_at = now.replace(tzinfo=None)
            else:
                mapping = SyncMapping(
                    local_path=local_path,
                    remote_id=remote_id,
                    local_hash=local_hash,
                    remote_hash=remote_hash,
                    last_synced_at=now,
                )
                session.add(
                    SyncMappingModel(
                        id=mapping.id,
                        local_path=mapping.local_path,
                        remote_id=mapping.remote_id,
                        local_hash=mapping.local_hash,
                        remote_hash=mapping.remote_hash,
                        last_synced_at=now.replace(tzinfo=None),
                    )
                )
            session.commit()

    # Compatibility for older internal tests/callers.
    _save_mapping = record_mapping
