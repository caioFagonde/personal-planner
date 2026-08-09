package io.ascend.app.data

import io.ascend.app.BuildConfig
import org.json.JSONArray
import org.json.JSONObject
import java.net.HttpURLConnection
import java.net.URL

class AscendApiClient(
    private val baseUrl: String = BuildConfig.ASCEND_API_BASE_URL.trimEnd('/')
) {
    fun fetchWorkspace(): WorkspaceSnapshot = WorkspaceSnapshot(
        today = fetchToday(),
        tasks = fetchTasks(),
        notes = fetchNotes(),
        events = fetchCalendarEvents()
    )

    fun fetchToday(): TodayDashboardData {
        val json = JSONObject(httpGet("/api/v1/today"))
        return TodayDashboardData(
            date = json.getString("date"),
            openTaskCount = json.getInt("openTaskCount"),
            recentNotes = json.optJSONArray("recentNotes").stringList(),
            studyMinutes = json.getInt("studyMinutes"),
            syncStatus = json.optString("syncStatus", "UNKNOWN"),
            healthStatus = json.optString("healthStatus", "UNKNOWN"),
            activeStudySubject = json.optNullableString("activeStudySubject")
        )
    }

    fun fetchTasks(): List<TaskData> = JSONArray(httpGet("/api/v1/tasks")).mapObjects { json ->
        TaskData(
            id = json.getString("id"),
            title = json.getString("title"),
            status = json.getString("status"),
            priority = json.getString("priority"),
            dueDate = json.optNullableString("due_date"),
            tags = json.optJSONArray("tags").stringList()
        )
    }

    fun fetchNotes(): List<NoteData> = JSONArray(httpGet("/api/v1/notes")).mapObjects { json ->
        NoteData(
            id = json.getString("id"),
            title = json.getString("title"),
            path = json.getString("path"),
            tags = json.optJSONArray("tags").stringList(),
            content = json.optString("content", "")
        )
    }

    fun fetchCalendarEvents(): List<CalendarEventData> =
        JSONArray(httpGet("/api/v1/calendar/events")).mapObjects { json ->
            CalendarEventData(
                id = json.getString("id"),
                summary = json.getString("summary"),
                startTime = json.getString("start_time"),
                endTime = json.getString("end_time"),
                location = json.optNullableString("location")
            )
        }

    private fun httpGet(path: String): String {
        val connection = URL("$baseUrl$path").openConnection() as HttpURLConnection
        connection.requestMethod = "GET"
        connection.connectTimeout = 3000
        connection.readTimeout = 5000
        connection.setRequestProperty("Accept", "application/json")
        return try {
            val code = connection.responseCode
            if (code !in 200..299) {
                val detail = connection.errorStream?.bufferedReader()?.use { it.readText() }.orEmpty()
                throw AscendApiException("HTTP $code for $path${if (detail.isBlank()) "" else ": $detail"}")
            }
            connection.inputStream.bufferedReader().use { it.readText() }
        } finally {
            connection.disconnect()
        }
    }
}

class AscendApiException(message: String) : RuntimeException(message)

private fun JSONObject.optNullableString(key: String): String? =
    if (has(key) && !isNull(key)) getString(key) else null

private fun JSONArray?.stringList(): List<String> {
    if (this == null) return emptyList()
    return List(length()) { index -> getString(index) }
}

private fun <T> JSONArray.mapObjects(transform: (JSONObject) -> T): List<T> =
    List(length()) { index -> transform(getJSONObject(index)) }
