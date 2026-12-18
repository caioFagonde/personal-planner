package io.ascend.app.data

import io.ascend.app.BuildConfig
import org.json.JSONArray
import org.json.JSONObject
import java.net.HttpURLConnection
import java.net.URL

class AscendApiClient(
    private val baseUrl: String = BuildConfig.ASCEND_API_BASE_URL.trimEnd('/')
) {
    fun fetchWorkspace(day: String): WorkspaceSnapshot = WorkspaceSnapshot(
        today = fetchToday(),
        tasks = fetchTasks(),
        notes = fetchNotes(),
        events = fetchCalendarEvents(),
        sessions = fetchAgenda(day),
        outside = runCatching { fetchBrief() }.getOrNull()
    )

    fun reportLocation(lat: Double, lon: Double) {
        httpRequest(
            "POST", "/api/v1/location",
            JSONObject().put("lat", lat).put("lon", lon).put("source", "phone").toString()
        )
    }

    fun fetchBrief(): OutsideBrief {
        val json = JSONObject(httpRequest("GET", "/api/v1/brief"))
        val lines = mutableListOf<String>()
        val weather = json.optJSONObject("weather")
        var place = json.optJSONObject("location")?.optString("name").orEmpty()
        if (weather != null && weather.optString("status") == "ok") {
            place = weather.optString("place", place)
            val now = weather.getJSONObject("now")
            val today = weather.getJSONObject("today")
            lines += "%.0f°C now · %s".format(now.getDouble("temp_c"), now.getString("condition"))
            lines += "Today %.0f–%.0f°C · rain %d%% · UV %.0f".format(
                today.getDouble("min_c"), today.getDouble("max_c"),
                today.optInt("rain_pct"), today.optDouble("uv_max", 0.0)
            )
            lines += "Sun ${today.getString("sunrise")}–${today.getString("sunset")}"
            val hours = weather.getJSONArray("hours")
            val rainy = List(hours.length()) { hours.getJSONObject(it) }
                .filter { it.optInt("rain_pct") >= 60 }.map { it.getString("time") }
            if (rainy.isNotEmpty()) lines += "Rain likely ${rainy.take(5).joinToString(", ")}"
        } else {
            lines += "Weather unavailable: ${weather?.optString("error").orEmpty()}"
        }
        json.optJSONObject("air")?.takeIf { it.optString("status") == "ok" }?.let {
            lines += "Air: AQI ${it.optInt("us_aqi")} (${it.optString("band")})"
        }
        if (!json.isNull("holiday_today")) lines += "Holiday: ${json.getString("holiday_today")}"
        json.optJSONObject("fx")?.takeIf { it.optString("status") == "ok" }?.let { fx ->
            val rates = fx.getJSONObject("per_unit")
            lines += rates.keys().asSequence().joinToString("  ") { cur ->
                "1 $cur = %.2f ${fx.getString("base")}".format(rates.getDouble(cur))
            }
        }
        return OutsideBrief(place, lines)
    }

    fun fetchAgenda(day: String): List<PlanSession> =
        JSONArray(httpRequest("GET", "/api/v1/agenda?day=$day")).mapObjects { json ->
            PlanSession(
                id = json.getString("id"),
                title = json.getString("title"),
                start = json.getString("start"),
                end = json.getString("end"),
                status = json.getString("status")
            )
        }

    fun postTripPosition(fix: JSONObject): JSONObject =
        JSONObject(httpRequest("POST", "/api/v1/trip/position", fix.toString()))

    fun fetchTripStatus(): JSONObject? = runCatching { JSONObject(httpRequest("GET", "/api/v1/trip/status")) }.getOrNull()

    fun setSessionStatus(id: String, status: String) {
        httpRequest("POST", "/api/v1/agenda/$id/status", JSONObject().put("status", status).toString())
    }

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

    fun fetchNotes(): List<NoteData> = JSONArray(httpGet("/api/v1/notes")).mapObjects(::noteFrom)

    fun fetchNearbyNotes(lat: Double, lon: Double, radiusM: Int): List<NearbyNote> =
        JSONArray(httpGet("/api/v1/notes/nearby?lat=$lat&lon=$lon&radius_m=$radiusM")).mapObjects { json ->
            NearbyNote(noteFrom(json), json.getDouble("distance_m"), json.getDouble("bearing_deg"))
        }

    fun createNote(title: String, content: String, tags: List<String>, geo: JSONObject?): NoteData {
        val body = JSONObject()
            .put("title", title)
            .put("content", content)
            .put("tags", JSONArray(tags))
        if (geo != null) body.put("geo", geo)
        return noteFrom(JSONObject(httpRequest("POST", "/api/v1/notes", body.toString())))
    }

    private fun noteFrom(json: JSONObject): NoteData {
        val geo = json.optJSONObject("geo")
        return NoteData(
            id = json.getString("id"),
            title = json.getString("title"),
            path = json.getString("path"),
            tags = json.optJSONArray("tags").stringList(),
            content = json.optString("content", ""),
            lat = geo?.getDouble("lat"),
            lon = geo?.getDouble("lon"),
            altM = geo?.takeIf { !it.isNull("alt_m") }?.getDouble("alt_m")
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

    private fun httpGet(path: String): String = httpRequest("GET", path)

    private fun httpRequest(method: String, path: String, body: String? = null): String {
        val connection = URL("$baseUrl$path").openConnection() as HttpURLConnection
        connection.requestMethod = method
        connection.connectTimeout = 5000
        connection.readTimeout = 15000
        connection.setRequestProperty("Accept", "application/json")
        if (body != null) {
            connection.doOutput = true
            connection.setRequestProperty("Content-Type", "application/json")
            connection.outputStream.use { it.write(body.toByteArray()) }
        }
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
