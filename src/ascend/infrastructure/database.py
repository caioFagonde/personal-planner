import sqlite3
from datetime import datetime
from pathlib import Path

from sqlalchemy import BigInteger, Boolean, Text, create_engine
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column, sessionmaker


class Base(DeclarativeBase):
    pass


class TaskModel(Base):
    __tablename__ = "tasks"

    id: Mapped[str] = mapped_column(primary_key=True)
    title: Mapped[str] = mapped_column(nullable=False)
    status: Mapped[str] = mapped_column(nullable=False, default="todo")
    priority: Mapped[str] = mapped_column(nullable=False, default="med")
    due_date: Mapped[str | None] = mapped_column(nullable=True)
    tags: Mapped[str] = mapped_column(nullable=False, default="")
    created_at: Mapped[datetime] = mapped_column(nullable=False)
    updated_at: Mapped[datetime] = mapped_column(nullable=False)


class NoteModel(Base):
    __tablename__ = "notes"

    id: Mapped[str] = mapped_column(primary_key=True)
    title: Mapped[str] = mapped_column(nullable=False)
    path: Mapped[str] = mapped_column(nullable=False)
    tags: Mapped[str] = mapped_column(nullable=False, default="")
    created_at: Mapped[datetime] = mapped_column(nullable=False)
    updated_at: Mapped[datetime] = mapped_column(nullable=False)
    content_hash: Mapped[str | None] = mapped_column(nullable=True)


class NoteGeoTagModel(Base):
    """Kept in its own table so existing databases gain it through create_all."""

    __tablename__ = "note_geotags"

    note_id: Mapped[str] = mapped_column(primary_key=True)
    lat: Mapped[float] = mapped_column(nullable=False, index=True)
    lon: Mapped[float] = mapped_column(nullable=False, index=True)
    alt_m: Mapped[float | None] = mapped_column(nullable=True)
    accuracy_m: Mapped[float | None] = mapped_column(nullable=True)
    heading_deg: Mapped[float | None] = mapped_column(nullable=True)


class NoteLinkModel(Base):
    __tablename__ = "note_links"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    source_note_id: Mapped[str] = mapped_column(nullable=False)
    target_note_title: Mapped[str] = mapped_column(nullable=False)
    target_note_id: Mapped[str | None] = mapped_column(nullable=True)
    link_type: Mapped[str] = mapped_column(nullable=False, default="wikilink")


class StudySessionModel(Base):
    __tablename__ = "study_sessions"

    id: Mapped[str] = mapped_column(primary_key=True)
    subject: Mapped[str] = mapped_column(nullable=False)
    duration_minutes: Mapped[int] = mapped_column(nullable=False, default=0)
    started_at: Mapped[datetime] = mapped_column(nullable=False)
    ended_at: Mapped[datetime | None] = mapped_column(nullable=True)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)


class CalendarAccountModel(Base):
    __tablename__ = "calendar_accounts"

    id: Mapped[str] = mapped_column(primary_key=True)
    provider: Mapped[str] = mapped_column(nullable=False, default="local")
    email: Mapped[str] = mapped_column(nullable=False, default="")
    display_name: Mapped[str] = mapped_column(nullable=False, default="Local")
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    created_at: Mapped[datetime] = mapped_column(nullable=False)
    updated_at: Mapped[datetime] = mapped_column(nullable=False)


class CalendarEventModel(Base):
    __tablename__ = "calendar_events"

    id: Mapped[str] = mapped_column(primary_key=True)
    summary: Mapped[str] = mapped_column(nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    start_time: Mapped[datetime] = mapped_column(nullable=False)
    end_time: Mapped[datetime] = mapped_column(nullable=False)
    location: Mapped[str | None] = mapped_column(nullable=True)
    all_day: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    recurrence: Mapped[str | None] = mapped_column(nullable=True)
    timezone: Mapped[str] = mapped_column(nullable=False, default="UTC")
    tags: Mapped[str] = mapped_column(nullable=False, default="")
    calendar_id: Mapped[str] = mapped_column(nullable=False, default="default")
    account_id: Mapped[str | None] = mapped_column(nullable=True)
    source: Mapped[str] = mapped_column(nullable=False, default="local")
    created_at: Mapped[datetime] = mapped_column(nullable=False)
    updated_at: Mapped[datetime] = mapped_column(nullable=False)


class CalendarEventLinkModel(Base):
    __tablename__ = "calendar_event_links"

    id: Mapped[str] = mapped_column(primary_key=True)
    local_event_id: Mapped[str] = mapped_column(nullable=False)
    provider: Mapped[str] = mapped_column(nullable=False)
    account_id: Mapped[str] = mapped_column(nullable=False)
    remote_calendar_id: Mapped[str] = mapped_column(nullable=False, default="primary")
    remote_event_id: Mapped[str] = mapped_column(nullable=False)
    etag: Mapped[str | None] = mapped_column(nullable=True)
    remote_updated_at: Mapped[datetime | None] = mapped_column(nullable=True)
    local_updated_at: Mapped[datetime | None] = mapped_column(nullable=True)
    sync_state: Mapped[str] = mapped_column(nullable=False, default="synced")


class CalendarSyncCursorModel(Base):
    __tablename__ = "calendar_sync_cursors"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    account_id: Mapped[str] = mapped_column(nullable=False)
    calendar_id: Mapped[str] = mapped_column(nullable=False, default="primary")
    sync_token: Mapped[str | None] = mapped_column(nullable=True)
    page_token: Mapped[str | None] = mapped_column(nullable=True)
    last_sync_at: Mapped[datetime | None] = mapped_column(nullable=True)


class OutboxMessageModel(Base):
    __tablename__ = "outbox_messages"

    id: Mapped[str] = mapped_column(primary_key=True)
    task_id: Mapped[str | None] = mapped_column(nullable=True)
    channel: Mapped[str] = mapped_column(nullable=False, default="email")
    recipient: Mapped[str] = mapped_column(nullable=False, default="")
    template_id: Mapped[str] = mapped_column(nullable=False, default="")
    rendered_payload_hash: Mapped[str | None] = mapped_column(nullable=True)
    status: Mapped[str] = mapped_column(nullable=False, default="pending")
    attempt_count: Mapped[int] = mapped_column(nullable=False, default=0)
    next_attempt_at: Mapped[datetime | None] = mapped_column(nullable=True)
    provider_message_id: Mapped[str | None] = mapped_column(nullable=True)
    created_at: Mapped[datetime] = mapped_column(nullable=False)
    sent_at: Mapped[datetime | None] = mapped_column(nullable=True)
    last_error: Mapped[str | None] = mapped_column(Text, nullable=True)


class FileModel(Base):
    __tablename__ = "file_artifacts"

    id: Mapped[str] = mapped_column(primary_key=True)
    path: Mapped[str] = mapped_column(nullable=False, unique=True)
    filename: Mapped[str] = mapped_column(nullable=False)
    extension: Mapped[str] = mapped_column(nullable=False, default="")
    size_bytes: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    content_hash: Mapped[str | None] = mapped_column(nullable=True)
    mime_type: Mapped[str] = mapped_column(nullable=False, default="application/octet-stream")
    last_modified: Mapped[datetime] = mapped_column(nullable=False)
    created_at: Mapped[datetime] = mapped_column(nullable=False)


class IngestionJobModel(Base):
    __tablename__ = "ingestion_jobs"

    id: Mapped[str] = mapped_column(primary_key=True)
    source_path: Mapped[str] = mapped_column(nullable=False)
    job_type: Mapped[str] = mapped_column(nullable=False)
    status: Mapped[str] = mapped_column(nullable=False, default="pending")
    progress_percent: Mapped[int] = mapped_column(nullable=False, default=0)
    extracted_text: Mapped[str | None] = mapped_column(Text, nullable=True)
    metadata_json: Mapped[str | None] = mapped_column(Text, nullable=True)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(nullable=False)
    updated_at: Mapped[datetime] = mapped_column(nullable=False)


class SnippetModel(Base):
    __tablename__ = "snippets"

    id: Mapped[str] = mapped_column(primary_key=True)
    title: Mapped[str] = mapped_column(nullable=False)
    command: Mapped[str] = mapped_column(Text, nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False, default="")
    tags: Mapped[str] = mapped_column(nullable=False, default="")
    created_at: Mapped[datetime] = mapped_column(nullable=False)


class SyncMappingModel(Base):
    __tablename__ = "sync_mappings"

    id: Mapped[str] = mapped_column(primary_key=True)
    local_path: Mapped[str] = mapped_column(nullable=False, unique=True)
    remote_id: Mapped[str] = mapped_column(nullable=False)
    remote_hash: Mapped[str | None] = mapped_column(nullable=True)
    local_hash: Mapped[str | None] = mapped_column(nullable=True)
    last_synced_at: Mapped[datetime | None] = mapped_column(nullable=True)
    sync_token: Mapped[str | None] = mapped_column(nullable=True)


class SyncConflictModel(Base):
    __tablename__ = "sync_conflicts"

    id: Mapped[str] = mapped_column(primary_key=True)
    local_path: Mapped[str] = mapped_column(nullable=False)
    remote_id: Mapped[str] = mapped_column(nullable=False)
    conflict_path: Mapped[str] = mapped_column(nullable=False)
    detected_at: Mapped[datetime] = mapped_column(nullable=False)
    resolved: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    resolution_notes: Mapped[str | None] = mapped_column(Text, nullable=True)


class SyncStateModel(Base):
    __tablename__ = "sync_states"

    adapter_name: Mapped[str] = mapped_column(primary_key=True)
    status: Mapped[str] = mapped_column(nullable=False, default="idle")
    last_synced_at: Mapped[datetime | None] = mapped_column(nullable=True)
    details: Mapped[str | None] = mapped_column(Text, nullable=True)


class DatabaseManager:
    def __init__(self, db_path: Path):
        self.db_path = db_path
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        url = f"sqlite:///{self.db_path}"
        self.engine = create_engine(url, connect_args={"check_same_thread": False})
        self._configure_wal()
        Base.metadata.create_all(self.engine)
        self.SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=self.engine)

    def _configure_wal(self) -> None:
        with sqlite3.connect(self.db_path) as conn:
            conn.execute("PRAGMA journal_mode=WAL;")
            conn.execute("PRAGMA synchronous=NORMAL;")

    def get_session(self) -> Session:
        return self.SessionLocal()
