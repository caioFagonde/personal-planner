package io.ascend.app.data

data class TodayDashboardData(
    val date: String,
    val openTaskCount: Int,
    val recentNotes: List<String>,
    val studyMinutes: Int,
    val syncStatus: String,
    val healthStatus: String,
    val activeStudySubject: String? = null
)

data class TaskData(
    val id: String,
    val title: String,
    val status: String,
    val priority: String,
    val dueDate: String?,
    val tags: List<String>
)

data class NoteData(
    val id: String,
    val title: String,
    val path: String,
    val tags: List<String>,
    val content: String,
    val lat: Double? = null,
    val lon: Double? = null,
    val altM: Double? = null
)

data class NearbyNote(
    val note: NoteData,
    val distanceM: Double,
    val bearingDeg: Double
)

data class CalendarEventData(
    val id: String,
    val summary: String,
    val startTime: String,
    val endTime: String,
    val location: String?
)

data class PlanSession(
    val id: String,
    val title: String,
    val start: String,
    val end: String,
    val status: String
)

data class OutsideBrief(
    val place: String,
    val lines: List<String>
)

data class WorkspaceSnapshot(
    val today: TodayDashboardData,
    val tasks: List<TaskData>,
    val notes: List<NoteData>,
    val events: List<CalendarEventData>,
    val sessions: List<PlanSession>,
    val outside: OutsideBrief?
)
