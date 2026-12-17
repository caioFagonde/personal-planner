from datetime import UTC, datetime
from enum import StrEnum
from typing import Any
from uuid import uuid4

from pydantic import BaseModel, Field


def utc_now() -> datetime:
    return datetime.now(UTC)


def generate_id() -> str:
    return str(uuid4())


class TaskStatus(StrEnum):
    TODO = "todo"
    IN_PROGRESS = "in_progress"
    DONE = "done"


class TaskPriority(StrEnum):
    LOW = "low"
    MED = "med"
    HIGH = "high"


class IngestionJobStatus(StrEnum):
    PENDING = "pending"
    PROCESSING = "processing"
    COMPLETED = "completed"
    FAILED = "failed"


class Task(BaseModel):
    id: str = Field(default_factory=generate_id)
    title: str
    status: TaskStatus = TaskStatus.TODO
    priority: TaskPriority = TaskPriority.MED
    due_date: str | None = None
    annotations: list[str] = Field(default_factory=list)
    tags: list[str] = Field(default_factory=list)
    communication_intent: str = "none"
    delegate_to: str | None = None
    created_at: datetime = Field(default_factory=utc_now)
    updated_at: datetime = Field(default_factory=utc_now)


class GeoTag(BaseModel):
    """Where a note was written: WGS84 position, optional altitude/accuracy/heading."""

    lat: float = Field(ge=-90, le=90)
    lon: float = Field(ge=-180, le=180)
    alt_m: float | None = None
    accuracy_m: float | None = None
    heading_deg: float | None = None


class Note(BaseModel):
    id: str = Field(default_factory=generate_id)
    title: str
    path: str
    tags: list[str] = Field(default_factory=list)
    created_at: datetime = Field(default_factory=utc_now)
    updated_at: datetime = Field(default_factory=utc_now)
    content: str = ""
    geo: GeoTag | None = None


class NoteLink(BaseModel):
    source_note_id: str
    target_note_title: str
    target_note_id: str | None = None
    link_type: str = "wikilink"


class VaultGraphNode(BaseModel):
    id: str
    title: str
    tags: list[str] = Field(default_factory=list)


class VaultGraphEdge(BaseModel):
    source: str
    target: str
    label: str = "wikilink"


class VaultGraph(BaseModel):
    nodes: list[VaultGraphNode] = Field(default_factory=list)
    edges: list[VaultGraphEdge] = Field(default_factory=list)


class StudySession(BaseModel):
    id: str = Field(default_factory=generate_id)
    subject: str
    duration_minutes: int = 0
    started_at: datetime = Field(default_factory=utc_now)
    ended_at: datetime | None = None
    notes: str | None = None


class CalendarProvider(StrEnum):
    LOCAL = "local"
    GOOGLE = "google"
    MICROSOFT = "microsoft"


class CalendarAccount(BaseModel):
    id: str = Field(default_factory=generate_id)
    provider: CalendarProvider = CalendarProvider.LOCAL
    email: str = ""
    display_name: str = "Local"
    is_active: bool = True
    created_at: datetime = Field(default_factory=utc_now)
    updated_at: datetime = Field(default_factory=utc_now)


class CalendarEvent(BaseModel):
    id: str = Field(default_factory=generate_id)
    summary: str
    description: str | None = None
    start_time: datetime
    end_time: datetime
    location: str | None = None
    all_day: bool = False
    recurrence: str | None = None
    timezone: str = "UTC"
    tags: list[str] = Field(default_factory=list)
    calendar_id: str = "primary"
    account_id: str | None = None
    source: str = "local"
    created_at: datetime = Field(default_factory=utc_now)
    updated_at: datetime = Field(default_factory=utc_now)


class CalendarEventLink(BaseModel):
    id: str = Field(default_factory=generate_id)
    local_event_id: str
    provider: CalendarProvider
    account_id: str
    remote_calendar_id: str = "primary"
    remote_event_id: str
    etag: str | None = None
    remote_updated_at: datetime | None = None
    local_updated_at: datetime | None = None
    sync_state: str = "synced"


class CalendarSyncCursor(BaseModel):
    account_id: str
    calendar_id: str = "primary"
    sync_token: str | None = None
    page_token: str | None = None
    last_sync_at: datetime | None = None


class TaskCommunicationIntent(StrEnum):
    NONE = "none"
    NOTIFY = "notify"
    DELEGATE = "delegate"


class OutboxStatus(StrEnum):
    PENDING = "pending"
    SENT = "sent"
    FAILED = "failed"
    RETRY = "retry"


class OutboxMessage(BaseModel):
    id: str = Field(default_factory=generate_id)
    task_id: str | None = None
    channel: str = "email"
    recipient: str = ""
    template_id: str = ""
    rendered_payload_hash: str | None = None
    status: OutboxStatus = OutboxStatus.PENDING
    attempt_count: int = 0
    next_attempt_at: datetime | None = None
    provider_message_id: str | None = None
    created_at: datetime = Field(default_factory=utc_now)
    sent_at: datetime | None = None
    last_error: str | None = None


class ContactProfile(BaseModel):
    key: str
    name: str
    email: str = ""
    phone: str = ""


class FileArtifact(BaseModel):
    id: str = Field(default_factory=generate_id)
    path: str
    filename: str
    extension: str
    size_bytes: int
    content_hash: str | None = None
    mime_type: str = "application/octet-stream"
    last_modified: datetime = Field(default_factory=utc_now)
    created_at: datetime = Field(default_factory=utc_now)
    updated_at: datetime = Field(default_factory=utc_now)


class IngestionJob(BaseModel):
    id: str = Field(default_factory=generate_id)
    source_path: str
    job_type: str
    status: IngestionJobStatus = IngestionJobStatus.PENDING
    progress_percent: int = 0
    extracted_text: str | None = None
    metadata_json: str | None = None
    error_message: str | None = None
    created_at: datetime = Field(default_factory=utc_now)
    updated_at: datetime = Field(default_factory=utc_now)


class SystemResources(BaseModel):
    cpu_percent: float
    memory_used_mb: float
    memory_total_mb: float
    memory_percent: float
    disk_used_gb: float
    disk_total_gb: float
    disk_percent: float
    process_count: int
    timestamp: datetime = Field(default_factory=utc_now)


class Snippet(BaseModel):
    id: str = Field(default_factory=generate_id)
    title: str
    command: str
    description: str = ""
    tags: list[str] = Field(default_factory=list)
    created_at: datetime = Field(default_factory=utc_now)


class TLDRPage(BaseModel):
    command: str
    summary: str
    examples: list[dict[str, str]] = Field(default_factory=list)


class TerminalSession(BaseModel):
    id: str = Field(default_factory=generate_id)
    name: str
    active: bool = True
    created_at: datetime = Field(default_factory=utc_now)


class SyncState(BaseModel):
    adapter_name: str
    status: str
    details: str
    last_sync: datetime | None = None


class SyncMapping(BaseModel):
    id: str = Field(default_factory=generate_id)
    adapter_name: str = "default"
    local_path: str
    remote_id: str
    local_hash: str | None = None
    remote_hash: str | None = None
    sync_token: str | None = None
    last_synced_at: datetime | None = None


class SyncConflict(BaseModel):
    id: str = Field(default_factory=generate_id)
    local_path: str
    remote_id: str
    conflict_path: str
    detected_at: datetime = Field(default_factory=utc_now)
    resolved: bool = False
    resolution_notes: str | None = None


class ReconciliationAction(BaseModel):
    action_type: str
    entity_path: str
    remote_id: str | None = None
    details: str


class ReconciliationPlan(BaseModel):
    adapter_name: str
    dry_run: bool = True
    actions: list[ReconciliationAction] = Field(default_factory=list)
    timestamp: datetime = Field(default_factory=utc_now)


class TodayDashboard(BaseModel):
    date: str
    openTaskCount: int
    recentNotes: list[str]
    studyMinutes: int
    syncStatus: str = "IDLE"
    healthStatus: str = "OK"
    activeStudySubject: str | None = None


class HealthReport(BaseModel):
    status: str = "ok"
    version: str
    capabilities: list[str]
    adapters: dict[str, Any]


class SpacecraftSignal(BaseModel):
    spacecraft: str
    dish: str
    up_freq_ghz: float
    down_freq_ghz: float
    data_rate_kbps: float
    range_km: float


class WeatherReport(BaseModel):
    location: str
    temperature_c: float
    condition: str
    humidity_pct: int
    wind_kmh: float
    updated_at: datetime = Field(default_factory=utc_now)


class NetworkDevice(BaseModel):
    ip: str
    mac: str
    hostname: str = "unknown"
    vendor: str = "unknown"
    active_ports: list[int] = Field(default_factory=list)


class ParallelAgent(BaseModel):
    id: str = Field(default_factory=generate_id)
    name: str
    status: str = "idle"
    current_task: str | None = None
    model_endpoint: str = "http://127.0.0.1:8080"


class RSSFeed(BaseModel):
    id: str = Field(default_factory=generate_id)
    title: str
    url: str
    unread_count: int = 0


class RSSItem(BaseModel):
    title: str
    link: str
    published: str
    summary: str


class MediaPlayerStatus(BaseModel):
    status: str = "idle"
    track_title: str = "None"
    artist: str = "None"
    album: str = "None"
    duration_sec: int = 0
    position_sec: int = 0


class WatsonTimeEntry(BaseModel):
    id: str = Field(default_factory=generate_id)
    project: str
    duration_minutes: int
    tags: list[str] = Field(default_factory=list)
    started_at: datetime = Field(default_factory=utc_now)


class MathCalculationResult(BaseModel):
    expression: str
    result: str
    unit: str | None = None


class BibliographyDocument(BaseModel):
    id: str = Field(default_factory=generate_id)
    title: str
    author: str
    year: int
    doi: str | None = None
    tags: list[str] = Field(default_factory=list)


class NasaApod(BaseModel):
    title: str
    date: str
    explanation: str
    url: str
    media_type: str = "image"


class ChemicalElement(BaseModel):
    number: int
    symbol: str
    name: str
    mass: float
    category: str


class SkyConstellation(BaseModel):
    name: str
    visible_stars: int
    phase_moon: str
    brightest_star: str


class SpeciesIdentification(BaseModel):
    audio_file: str
    species_name: str
    confidence_pct: float
    family: str


class VisidataSheetInfo(BaseModel):
    source_name: str
    row_count: int
    column_names: list[str] = Field(default_factory=list)


class ColorAnalysis(BaseModel):
    hex_code: str
    rgb: tuple[int, int, int]
    hsl: tuple[int, int, int]
    name: str = "Phosphor Green"


class GuidedSetupStatus(BaseModel):
    google_oauth: bool
    drive_folder: str
    obsidian_vault: str
    llama_cpp_online: bool
