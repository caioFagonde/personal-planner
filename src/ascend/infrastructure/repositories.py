from datetime import UTC, datetime
from typing import Any
from uuid import NAMESPACE_URL, uuid5

from ascend.domain.models import (
    GeoTag,
    CalendarEvent,
    FileArtifact,
    IngestionJob,
    IngestionJobStatus,
    Note,
    Snippet,
    StudySession,
    Task,
    TaskPriority,
    TaskStatus,
)
from ascend.infrastructure.database import (
    CalendarEventModel,
    DatabaseManager,
    FileModel,
    IngestionJobModel,
    NoteGeoTagModel,
    NoteModel,
    SnippetModel,
    StudySessionModel,
    TaskModel,
)
from ascend.infrastructure.vault import VaultManager, extract_tags


class SQLiteTaskRepository:
    def __init__(self, db: DatabaseManager):
        self.db = db

    def _to_domain(self, model: TaskModel) -> Task:
        tags_list = [t.strip() for t in model.tags.split(",") if t.strip()] if model.tags else []
        return Task(
            id=str(model.id),
            title=str(model.title),
            status=TaskStatus(model.status),
            priority=TaskPriority(model.priority),
            due_date=model.due_date,
            tags=tags_list,
            created_at=model.created_at.replace(tzinfo=UTC),
            updated_at=model.updated_at.replace(tzinfo=UTC),
        )

    def add(self, task: Task) -> Task:
        tags_str = ",".join(task.tags)
        with self.db.get_session() as session:
            model = TaskModel(
                id=task.id,
                title=task.title,
                status=task.status.value,
                priority=task.priority.value,
                due_date=task.due_date,
                tags=tags_str,
                created_at=task.created_at.replace(tzinfo=None),
                updated_at=task.updated_at.replace(tzinfo=None),
            )
            session.add(model)
            session.commit()
            return self._to_domain(model)

    def get(self, task_id: str) -> Task | None:
        with self.db.get_session() as session:
            model = session.query(TaskModel).filter(TaskModel.id == task_id).first()
            return self._to_domain(model) if model else None

    def list_all(self) -> list[Task]:
        with self.db.get_session() as session:
            models = session.query(TaskModel).order_by(TaskModel.created_at.desc()).all()
            return [self._to_domain(m) for m in models]

    def list_pending(self) -> list[Task]:
        with self.db.get_session() as session:
            models = (
                session.query(TaskModel)
                .filter(TaskModel.status != TaskStatus.DONE.value)
                .order_by(TaskModel.created_at.desc())
                .all()
            )
            return [self._to_domain(m) for m in models]

    def mark_done(self, task_id: str) -> Task | None:
        with self.db.get_session() as session:
            model = session.query(TaskModel).filter(TaskModel.id == task_id).first()
            if not model:
                return None
            model.status = TaskStatus.DONE.value
            model.updated_at = datetime.now(UTC).replace(tzinfo=None)
            session.commit()
            return self._to_domain(model)


class SQLiteNoteRepository:
    def __init__(self, db: DatabaseManager, vault: VaultManager):
        self.db = db
        self.vault = vault

    def _to_domain(self, model: NoteModel, content: str = "") -> Note:
        tags = [t.strip() for t in model.tags.split(",") if t.strip()] if model.tags else []
        return Note(
            id=str(model.id),
            title=str(model.title),
            path=str(model.path),
            tags=tags,
            created_at=model.created_at.replace(tzinfo=UTC),
            updated_at=model.updated_at.replace(tzinfo=UTC),
            content=content,
        )

    @staticmethod
    def _upsert_geo(session: Any, note_id: str, geo: GeoTag) -> None:
        row = session.get(NoteGeoTagModel, note_id) or NoteGeoTagModel(note_id=note_id)
        row.lat, row.lon = geo.lat, geo.lon
        row.alt_m, row.accuracy_m, row.heading_deg = geo.alt_m, geo.accuracy_m, geo.heading_deg
        session.merge(row)

    @staticmethod
    def _geo_map(session: Any) -> dict[str, GeoTag]:
        return {
            row.note_id: GeoTag(
                lat=row.lat,
                lon=row.lon,
                alt_m=row.alt_m,
                accuracy_m=row.accuracy_m,
                heading_deg=row.heading_deg,
            )
            for row in session.query(NoteGeoTagModel).all()
        }

    def list_geotagged(self) -> list[Note]:
        with self.db.get_session() as session:
            geos = self._geo_map(session)
        return [n for n in self.list_all() if n.id in geos]

    def save(self, note: Note) -> Note:
        saved_note = self.vault.write_note(note)
        tags_str = ",".join(saved_note.tags)

        with self.db.get_session() as session:
            if saved_note.geo:
                self._upsert_geo(session, saved_note.id, saved_note.geo)
            existing = session.query(NoteModel).filter(NoteModel.id == saved_note.id).first()
            if existing:
                existing.title = saved_note.title
                existing.path = saved_note.path
                existing.tags = tags_str
                existing.updated_at = saved_note.updated_at.replace(tzinfo=None)
            else:
                model = NoteModel(
                    id=saved_note.id,
                    title=saved_note.title,
                    path=saved_note.path,
                    tags=tags_str,
                    created_at=saved_note.created_at.replace(tzinfo=None),
                    updated_at=saved_note.updated_at.replace(tzinfo=None),
                )
                session.add(model)
            session.commit()
        return saved_note

    def get(self, note_id: str) -> Note | None:
        with self.db.get_session() as session:
            model = session.query(NoteModel).filter(NoteModel.id == note_id).first()
            if not model:
                return None
            _, content = self.vault.read_note_content(str(model.path))
            note = self._to_domain(model, content)
            note.geo = self._geo_map(session).get(note.id)
            return note

    def list_all(self) -> list[Note]:
        with self.db.get_session() as session:
            models = session.query(NoteModel).order_by(NoteModel.updated_at.desc()).all()
            geos = self._geo_map(session)
            res: list[Note] = []
            for model in models:
                try:
                    _, content = self.vault.read_note_content(str(model.path))
                except Exception:
                    content = ""
                note = self._to_domain(model, content)
                note.geo = geos.get(note.id)
                res.append(note)
            return res

    def index_existing_file(self, relative_path: str) -> Note:
        """Index an existing Markdown file without rewriting user content."""
        safe_path = self.vault._resolve_safe_path(relative_path)
        metadata, content = self.vault.read_note_content(relative_path)
        stat = safe_path.stat()
        existing_by_path = None
        with self.db.get_session() as session:
            existing_by_path = (
                session.query(NoteModel).filter(NoteModel.path == relative_path).first()
            )
            note_id = str(
                metadata.get("id")
                or (
                    existing_by_path.id
                    if existing_by_path
                    else uuid5(NAMESPACE_URL, f"ascend-vault:{relative_path}")
                )
            )
            title = str(
                metadata.get("title") or safe_path.stem.replace("_", " ").replace("-", " ").title()
            )
            meta_tags = metadata.get("tags") if isinstance(metadata.get("tags"), list) else []
            tags = list(dict.fromkeys([str(tag) for tag in meta_tags] + extract_tags(content)))
            created = datetime.fromtimestamp(stat.st_ctime, tz=UTC)
            updated = datetime.fromtimestamp(stat.st_mtime, tz=UTC)
            note = Note(
                id=note_id,
                title=title,
                path=relative_path,
                tags=tags,
                created_at=created,
                updated_at=updated,
                content=content,
            )
            geo = _geo_from_frontmatter(metadata)
            if geo:
                existing_geo = session.get(NoteGeoTagModel, note_id)
                moved = existing_geo is None or (
                    abs(existing_geo.lat - geo.lat) > 1e-7 or abs(existing_geo.lon - geo.lon) > 1e-7
                )
                if moved:
                    # frontmatter only carries position; keep accuracy/heading recorded at capture
                    if existing_geo is not None:
                        geo.accuracy_m, geo.heading_deg = existing_geo.accuracy_m, existing_geo.heading_deg
                    self._upsert_geo(session, note_id, geo)
                note.geo = self._geo_map(session).get(note_id) if not moved else geo
            tags_str = ",".join(tags)
            model = (
                session.query(NoteModel).filter(NoteModel.id == note_id).first() or existing_by_path
            )
            if model:
                model.id = note_id
                model.title = title
                model.path = relative_path
                model.tags = tags_str
                model.updated_at = updated.replace(tzinfo=None)
            else:
                session.add(
                    NoteModel(
                        id=note_id,
                        title=title,
                        path=relative_path,
                        tags=tags_str,
                        created_at=created.replace(tzinfo=None),
                        updated_at=updated.replace(tzinfo=None),
                    )
                )
            session.commit()
            return note

    def search(self, query: str) -> list[Note]:
        q = query.lower()
        with self.db.get_session() as session:
            models = session.query(NoteModel).all()
            results: list[Note] = []
            for m in models:
                tags_list = [t.strip() for t in m.tags.split(",") if t.strip()]
                match_title = q in m.title.lower()
                match_tags = any(q in t.lower() for t in tags_list)
                content = ""
                match_content = False
                try:
                    _, content = self.vault.read_note_content(str(m.path))
                    match_content = q in content.lower()
                except Exception:
                    pass

                if match_title or match_tags or match_content:
                    results.append(self._to_domain(m, content))
            return results


class SQLiteStudyRepository:
    def __init__(self, db: DatabaseManager):
        self.db = db

    def _to_domain(self, model: StudySessionModel) -> StudySession:
        return StudySession(
            id=str(model.id),
            subject=str(model.subject),
            duration_minutes=int(model.duration_minutes),
            started_at=model.started_at.replace(tzinfo=UTC),
            ended_at=model.ended_at.replace(tzinfo=UTC) if model.ended_at else None,
            notes=model.notes,
        )

    def save(self, session_data: StudySession) -> StudySession:
        with self.db.get_session() as session:
            existing = (
                session.query(StudySessionModel)
                .filter(StudySessionModel.id == session_data.id)
                .first()
            )
            if existing:
                existing.subject = session_data.subject
                existing.duration_minutes = session_data.duration_minutes
                existing.ended_at = (
                    session_data.ended_at.replace(tzinfo=None) if session_data.ended_at else None
                )
                existing.notes = session_data.notes
                session.commit()
                return self._to_domain(existing)
            else:
                model = StudySessionModel(
                    id=session_data.id,
                    subject=session_data.subject,
                    duration_minutes=session_data.duration_minutes,
                    started_at=session_data.started_at.replace(tzinfo=None),
                    ended_at=(
                        session_data.ended_at.replace(tzinfo=None)
                        if session_data.ended_at
                        else None
                    ),
                    notes=session_data.notes,
                )
                session.add(model)
                session.commit()
                return self._to_domain(model)

    def get_active(self) -> StudySession | None:
        with self.db.get_session() as session:
            model = (
                session.query(StudySessionModel)
                .filter(StudySessionModel.ended_at.is_(None))
                .order_by(StudySessionModel.started_at.desc())
                .first()
            )
            return self._to_domain(model) if model else None

    def list_all(self) -> list[StudySession]:
        with self.db.get_session() as session:
            models = (
                session.query(StudySessionModel).order_by(StudySessionModel.started_at.desc()).all()
            )
            return [self._to_domain(m) for m in models]

    def get_today_minutes(self) -> int:
        now = datetime.now(UTC)
        today_start = datetime(now.year, now.month, now.day)
        with self.db.get_session() as session:
            models = (
                session.query(StudySessionModel)
                .filter(StudySessionModel.started_at >= today_start)
                .all()
            )
            total = 0
            for m in models:
                total += int(m.duration_minutes)
            return total


class SQLiteCalendarRepository:
    def __init__(self, db: DatabaseManager):
        self.db = db

    def _to_domain(self, model: CalendarEventModel) -> CalendarEvent:
        tags_list = [t.strip() for t in model.tags.split(",") if t.strip()] if model.tags else []
        return CalendarEvent(
            id=str(model.id),
            summary=str(model.summary),
            description=model.description,
            start_time=model.start_time.replace(tzinfo=UTC),
            end_time=model.end_time.replace(tzinfo=UTC),
            location=model.location,
            all_day=bool(model.all_day),
            recurrence=model.recurrence,
            timezone=str(model.timezone),
            tags=tags_list,
            calendar_id=str(model.calendar_id),
            account_id=model.account_id,
            source=str(model.source),
            created_at=model.created_at.replace(tzinfo=UTC),
            updated_at=model.updated_at.replace(tzinfo=UTC),
        )

    def add(self, event: CalendarEvent) -> CalendarEvent:
        tags_str = ",".join(event.tags)
        with self.db.get_session() as session:
            model = CalendarEventModel(
                id=event.id,
                summary=event.summary,
                description=event.description,
                start_time=event.start_time.replace(tzinfo=None),
                end_time=event.end_time.replace(tzinfo=None),
                location=event.location,
                all_day=event.all_day,
                recurrence=event.recurrence,
                timezone=event.timezone,
                tags=tags_str,
                calendar_id=event.calendar_id,
                account_id=event.account_id,
                source=event.source,
                created_at=event.created_at.replace(tzinfo=None),
                updated_at=event.updated_at.replace(tzinfo=None),
            )
            session.add(model)
            session.commit()
            return self._to_domain(model)

    def get(self, event_id: str) -> CalendarEvent | None:
        with self.db.get_session() as session:
            model = (
                session.query(CalendarEventModel).filter(CalendarEventModel.id == event_id).first()
            )
            return self._to_domain(model) if model else None

    def list_all(self) -> list[CalendarEvent]:
        with self.db.get_session() as session:
            models = (
                session.query(CalendarEventModel)
                .order_by(CalendarEventModel.start_time.asc())
                .all()
            )
            return [self._to_domain(m) for m in models]


class SQLiteFileRepository:
    def __init__(self, db: DatabaseManager):
        self.db = db

    def _to_domain(self, model: FileModel) -> FileArtifact:
        return FileArtifact(
            id=str(model.id),
            path=str(model.path),
            filename=str(model.filename),
            extension=str(model.extension),
            size_bytes=int(model.size_bytes),
            content_hash=model.content_hash,
            mime_type=str(model.mime_type),
            last_modified=model.last_modified.replace(tzinfo=UTC),
            created_at=model.created_at.replace(tzinfo=UTC),
        )

    def save(self, artifact: FileArtifact) -> FileArtifact:
        with self.db.get_session() as session:
            existing = session.query(FileModel).filter(FileModel.path == artifact.path).first()
            if existing:
                existing.filename = artifact.filename
                existing.extension = artifact.extension
                existing.size_bytes = artifact.size_bytes
                existing.content_hash = artifact.content_hash
                existing.mime_type = artifact.mime_type
                existing.last_modified = artifact.last_modified.replace(tzinfo=None)
                session.commit()
                return self._to_domain(existing)
            else:
                model = FileModel(
                    id=artifact.id,
                    path=artifact.path,
                    filename=artifact.filename,
                    extension=artifact.extension,
                    size_bytes=artifact.size_bytes,
                    content_hash=artifact.content_hash,
                    mime_type=artifact.mime_type,
                    last_modified=artifact.last_modified.replace(tzinfo=None),
                    created_at=artifact.created_at.replace(tzinfo=None),
                )
                session.add(model)
                session.commit()
                return self._to_domain(model)

    def list_all(self) -> list[FileArtifact]:
        with self.db.get_session() as session:
            models = session.query(FileModel).order_by(FileModel.filename.asc()).all()
            return [self._to_domain(m) for m in models]

    def search(self, query: str) -> list[FileArtifact]:
        q = f"%{query.lower()}%"
        with self.db.get_session() as session:
            models = (
                session.query(FileModel)
                .filter(
                    (FileModel.filename.ilike(q))
                    | (FileModel.path.ilike(q))
                    | (FileModel.extension.ilike(q))
                )
                .all()
            )
            return [self._to_domain(m) for m in models]


class SQLiteIngestionRepository:
    def __init__(self, db: DatabaseManager):
        self.db = db

    def _to_domain(self, model: IngestionJobModel) -> IngestionJob:
        return IngestionJob(
            id=str(model.id),
            source_path=str(model.source_path),
            job_type=str(model.job_type),
            status=IngestionJobStatus(model.status),
            progress_percent=int(model.progress_percent),
            extracted_text=model.extracted_text,
            metadata_json=model.metadata_json,
            error_message=model.error_message,
            created_at=model.created_at.replace(tzinfo=UTC),
            updated_at=model.updated_at.replace(tzinfo=UTC),
        )

    def save(self, job: IngestionJob) -> IngestionJob:
        with self.db.get_session() as session:
            existing = (
                session.query(IngestionJobModel).filter(IngestionJobModel.id == job.id).first()
            )
            if existing:
                existing.status = job.status.value
                existing.progress_percent = job.progress_percent
                existing.extracted_text = job.extracted_text
                existing.metadata_json = job.metadata_json
                existing.error_message = job.error_message
                existing.updated_at = datetime.now(UTC).replace(tzinfo=None)
                session.commit()
                return self._to_domain(existing)
            else:
                model = IngestionJobModel(
                    id=job.id,
                    source_path=job.source_path,
                    job_type=job.job_type,
                    status=job.status.value,
                    progress_percent=job.progress_percent,
                    extracted_text=job.extracted_text,
                    metadata_json=job.metadata_json,
                    error_message=job.error_message,
                    created_at=job.created_at.replace(tzinfo=None),
                    updated_at=job.updated_at.replace(tzinfo=None),
                )
                session.add(model)
                session.commit()
                return self._to_domain(model)

    def get(self, job_id: str) -> IngestionJob | None:
        with self.db.get_session() as session:
            model = session.query(IngestionJobModel).filter(IngestionJobModel.id == job_id).first()
            return self._to_domain(model) if model else None

    def list_all(self) -> list[IngestionJob]:
        with self.db.get_session() as session:
            models = (
                session.query(IngestionJobModel).order_by(IngestionJobModel.created_at.desc()).all()
            )
            return [self._to_domain(m) for m in models]

    def list_pending(self) -> list[IngestionJob]:
        with self.db.get_session() as session:
            models = (
                session.query(IngestionJobModel)
                .filter(IngestionJobModel.status == IngestionJobStatus.PENDING.value)
                .order_by(IngestionJobModel.created_at.asc())
                .all()
            )
            return [self._to_domain(m) for m in models]


class SQLiteSnippetRepository:
    def __init__(self, db: DatabaseManager):
        self.db = db

    def _to_domain(self, model: SnippetModel) -> Snippet:
        tags = [t.strip() for t in model.tags.split(",") if t.strip()] if model.tags else []
        return Snippet(
            id=model.id,
            title=model.title,
            command=model.command,
            description=model.description,
            tags=tags,
            created_at=model.created_at.replace(tzinfo=UTC),
        )

    def save(self, snippet: Snippet) -> Snippet:
        tag_str = ",".join(snippet.tags)
        with self.db.get_session() as session:
            existing = session.query(SnippetModel).filter(SnippetModel.id == snippet.id).first()
            if existing:
                existing.title = snippet.title
                existing.command = snippet.command
                existing.description = snippet.description
                existing.tags = tag_str
                session.commit()
                return self._to_domain(existing)
            else:
                model = SnippetModel(
                    id=snippet.id,
                    title=snippet.title,
                    command=snippet.command,
                    description=snippet.description,
                    tags=tag_str,
                    created_at=snippet.created_at.replace(tzinfo=None),
                )
                session.add(model)
                session.commit()
                return self._to_domain(model)

    def list_all(self) -> list[Snippet]:
        with self.db.get_session() as session:
            models = session.query(SnippetModel).order_by(SnippetModel.created_at.desc()).all()
            return [self._to_domain(m) for m in models]


def _geo_from_frontmatter(metadata: dict[str, Any]) -> GeoTag | None:
    """Read Obsidian Map View style `location: [lat, lon]` (list or "[lat, lon]" string)."""
    raw = metadata.get("location")
    if isinstance(raw, str):
        raw = [part for part in raw.strip("[] ").split(",") if part.strip()]
    if not isinstance(raw, list) or len(raw) != 2:
        return None
    try:
        lat, lon = float(raw[0]), float(raw[1])
        alt = metadata.get("altitude_m")
        return GeoTag(lat=lat, lon=lon, alt_m=float(alt) if alt not in (None, "", "None") else None)
    except (TypeError, ValueError):
        return None
