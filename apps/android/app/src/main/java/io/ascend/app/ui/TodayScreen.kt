package io.ascend.app.ui

import androidx.compose.foundation.border
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.material3.Button
import androidx.compose.material3.ButtonDefaults
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.RectangleShape
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import io.ascend.app.data.*
import io.ascend.app.ui.theme.Amber
import io.ascend.app.ui.theme.MutedGreen
import io.ascend.app.ui.theme.PhosphorGreen
import io.ascend.app.ui.theme.SurfaceBg

private enum class MobileTab { TODAY, TASKS, CAL, NOTES, AR }

@Composable
fun TodayScreen(viewModel: TodayViewModel) {
    val state by viewModel.uiState.collectAsState()
    val day by viewModel.day.collectAsState()
    var tab by remember { mutableStateOf(MobileTab.TODAY) }
    var creatingNote by remember { mutableStateOf(false) }
    var presetGeo by remember { mutableStateOf<org.json.JSONObject?>(null) }

    Surface(modifier = Modifier.fillMaxSize(), color = SurfaceBg) {
        Column(Modifier.fillMaxSize().padding(16.dp)) {
            TerminalBanner()
            Spacer(Modifier.height(10.dp))
            Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(4.dp)) {
                MobileTab.entries.forEach { item ->
                    TerminalButton(
                        label = item.name,
                        selected = tab == item,
                        modifier = Modifier.weight(1f),
                        onClick = { tab = item }
                    )
                }
            }
            Spacer(Modifier.height(10.dp))

            when (val current = state) {
                TodayUiState.Loading -> Box(Modifier.fillMaxSize(), contentAlignment = Alignment.Center) {
                    CircularProgressIndicator(color = PhosphorGreen)
                }
                is TodayUiState.Error -> OfflinePanel(current.message, viewModel::refresh)
                is TodayUiState.Success -> when (tab) {
                    MobileTab.TODAY -> TodayContent(
                        current.snapshot.today,
                        current.snapshot.sessions,
                        current.snapshot.outside,
                        day,
                        viewModel::shiftDay,
                        viewModel::markSession,
                        viewModel::refresh
                    )
                    MobileTab.TASKS -> TaskList(current.snapshot.tasks)
                    MobileTab.CAL -> CalendarList(current.snapshot.events)
                    MobileTab.NOTES -> if (creatingNote) {
                        NoteCreateScreen(presetGeo) { saved ->
                            creatingNote = false
                            presetGeo = null
                            if (saved) viewModel.refresh()
                        }
                    } else {
                        NotesList(current.snapshot.notes) { creatingNote = true }
                    }
                    MobileTab.AR -> io.ascend.app.ar.ArNotesScreen { geo ->
                        presetGeo = geo
                        creatingNote = true
                        tab = MobileTab.NOTES
                    }
                }
            }
        }
    }
}

@Composable
private fun TerminalBanner() {
    Box(Modifier.fillMaxWidth().border(1.dp, PhosphorGreen, RectangleShape).padding(8.dp)) {
        Row(verticalAlignment = Alignment.CenterVertically) {
            Text(" /\\___/\\\n/  o o  \\\n( == ^ ==)", color = PhosphorGreen, fontSize = 11.sp, fontFamily = FontFamily.Monospace)
            Column(Modifier.padding(start = 12.dp)) {
                Text("ASCEND LYNX // MOBILE OPERATOR", color = PhosphorGreen, fontSize = 12.sp, fontWeight = FontWeight.Bold, fontFamily = FontFamily.Monospace)
                Text("MODE: LIVE CORE DATA", color = MutedGreen, fontSize = 10.sp, fontFamily = FontFamily.Monospace)
            }
        }
    }
}

@Composable
private fun TodayContent(
    data: TodayDashboardData,
    sessions: List<PlanSession>,
    outside: OutsideBrief?,
    day: java.time.LocalDate,
    shiftDay: (Long) -> Unit,
    mark: (String, String) -> Unit,
    refresh: () -> Unit
) {
    LazyColumn(verticalArrangement = Arrangement.spacedBy(10.dp)) {
        item { TripPanel() }
        item {
            Row(Modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically) {
                TerminalButton("◀", false, Modifier.width(56.dp)) { shiftDay(-1) }
                val done = sessions.count { it.status == "done" }
                Text(
                    "${day.dayOfWeek.name.take(3)} $day · $done/${sessions.size} DONE",
                    color = PhosphorGreen, fontFamily = FontFamily.Monospace, fontWeight = FontWeight.Bold,
                    fontSize = 12.sp, modifier = Modifier.weight(1f).padding(horizontal = 8.dp)
                )
                TerminalButton("▶", false, Modifier.width(56.dp)) { shiftDay(1) }
            }
        }
        if (sessions.isEmpty()) item { TerminalPanel("SESSIONS", "No plan sessions") }
        outside?.let { brief ->
            item { TerminalPanel("OUTSIDE · ${brief.place.uppercase()}", brief.lines.joinToString("\n")) }
        }
        items(sessions, key = { it.id }) { session -> SessionRow(session, mark) }
        item {
            Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                StatCard("OPEN TASKS", data.openTaskCount.toString(), Modifier.weight(1f))
                StatCard("STUDY TODAY", "${data.studyMinutes} MIN", Modifier.weight(1f))
            }
        }
        item {
            Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                StatCard("HEALTH", data.healthStatus, Modifier.weight(1f))
                StatCard("SYNC", data.syncStatus, Modifier.weight(1f))
            }
        }
        data.activeStudySubject?.let { subject -> item { TerminalPanel("ACTIVE STUDY", subject) } }
        item { TerminalPanel("RECENT NOTES", if (data.recentNotes.isEmpty()) "No notes" else data.recentNotes.joinToString("\n") { "• $it" }) }
        item { TerminalButton("REFRESH", false, Modifier.fillMaxWidth(), refresh) }
    }
}

@Composable
private fun SessionRow(session: PlanSession, mark: (String, String) -> Unit) {
    val (badge, color) = when (session.status) {
        "done" -> "✓" to PhosphorGreen
        "skipped" -> "✗" to Amber
        else -> "·" to MutedGreen
    }
    Column(Modifier.fillMaxWidth().border(1.dp, color, RectangleShape).padding(9.dp)) {
        Text(
            "$badge ${session.start.substring(11, 16)}–${session.end.substring(11, 16)}  ${session.title}",
            color = color, fontFamily = FontFamily.Monospace, fontSize = 12.sp
        )
        Spacer(Modifier.height(6.dp))
        Row(horizontalArrangement = Arrangement.spacedBy(6.dp)) {
            TerminalButton("DONE", session.status == "done", Modifier.weight(1f)) {
                mark(session.id, if (session.status == "done") "planned" else "done")
            }
            TerminalButton("SKIP", session.status == "skipped", Modifier.weight(1f)) {
                mark(session.id, if (session.status == "skipped") "planned" else "skipped")
            }
        }
    }
}

@Composable
private fun TaskList(tasks: List<TaskData>) {
    val grouped = tasks.groupBy { it.status }
    LazyColumn(verticalArrangement = Arrangement.spacedBy(8.dp)) {
        listOf("todo" to "TODO", "in_progress" to "IN PROGRESS", "done" to "DONE").forEach { (key, label) ->
            item { Text("$label (${grouped[key].orEmpty().size})", color = MutedGreen, fontFamily = FontFamily.Monospace, fontWeight = FontWeight.Bold) }
            items(grouped[key].orEmpty(), key = { it.id }) { task ->
                val tags = if (task.tags.isEmpty()) "" else " #${task.tags.joinToString(" #")}" 
                TerminalPanel(task.title, "[${task.priority.uppercase()}]$tags${task.dueDate?.let { "\nDUE: $it" } ?: ""}")
            }
        }
    }
}

@Composable
private fun CalendarList(events: List<CalendarEventData>) {
    LazyColumn(verticalArrangement = Arrangement.spacedBy(8.dp)) {
        if (events.isEmpty()) item { TerminalPanel("CALENDAR", "No local events") }
        items(events, key = { it.id }) { event ->
            TerminalPanel(event.summary, "${event.startTime} → ${event.endTime}${event.location?.let { "\n$it" } ?: ""}")
        }
    }
}

@Composable
private fun NotesList(notes: List<NoteData>, onNew: () -> Unit) {
    LazyColumn(verticalArrangement = Arrangement.spacedBy(8.dp)) {
        item { TerminalButton("+ NEW NOTE", true, Modifier.fillMaxWidth(), onNew) }
        if (notes.isEmpty()) item { TerminalPanel("VAULT", "No notes") }
        items(notes, key = { it.id }) { note ->
            val tags = if (note.tags.isEmpty()) "" else " #${note.tags.joinToString(" #")}"
            val pin = if (note.lat != null) "📍 " else ""
            TerminalPanel("$pin${note.title}", "${note.path}$tags\n${note.content.take(180)}")
        }
    }
}

@Composable
private fun OfflinePanel(message: String, retry: () -> Unit) {
    Column(Modifier.fillMaxWidth().border(1.dp, Amber, RectangleShape).padding(12.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
        Text("CORE API OFFLINE", color = Amber, fontFamily = FontFamily.Monospace, fontWeight = FontWeight.Bold)
        Text(message, color = Amber, fontFamily = FontFamily.Monospace, fontSize = 11.sp)
        Text("No demo data was substituted.", color = MutedGreen, fontFamily = FontFamily.Monospace, fontSize = 10.sp)
        TerminalButton("RETRY", false, Modifier.fillMaxWidth(), retry)
    }
}

@Composable
private fun TerminalPanel(title: String, body: String) {
    Column(Modifier.fillMaxWidth().border(1.dp, MutedGreen, RectangleShape).padding(9.dp)) {
        Text(title, color = PhosphorGreen, fontFamily = FontFamily.Monospace, fontWeight = FontWeight.Bold)
        if (body.isNotBlank()) Text(body, color = MutedGreen, fontFamily = FontFamily.Monospace, fontSize = 11.sp)
    }
}

@Composable
private fun StatCard(label: String, value: String, modifier: Modifier = Modifier) {
    Column(modifier.border(1.dp, MutedGreen, RectangleShape).padding(8.dp)) {
        Text(value, color = PhosphorGreen, fontSize = 18.sp, fontWeight = FontWeight.Bold, fontFamily = FontFamily.Monospace)
        Text(label, color = MutedGreen, fontSize = 10.sp, fontFamily = FontFamily.Monospace)
    }
}

@Composable
internal fun TerminalButton(label: String, selected: Boolean, modifier: Modifier = Modifier, onClick: () -> Unit) {
    Button(
        onClick = onClick,
        shape = RectangleShape,
        colors = ButtonDefaults.buttonColors(
            containerColor = if (selected) PhosphorGreen else SurfaceBg,
            contentColor = if (selected) SurfaceBg else PhosphorGreen
        ),
        modifier = modifier.border(1.dp, PhosphorGreen, RectangleShape)
    ) {
        Text(label, fontSize = 9.sp, fontWeight = FontWeight.Bold, fontFamily = FontFamily.Monospace, maxLines = 1, softWrap = false)
    }
}


@Composable
private fun TripPanel() {
    val context = androidx.compose.ui.platform.LocalContext.current
    val running by io.ascend.app.trip.TripTrackingService.running.collectAsState()
    val live by io.ascend.app.trip.TripTrackingService.status.collectAsState()
    var fetched by remember { mutableStateOf<org.json.JSONObject?>(null) }
    LaunchedEffect(Unit) {
        fetched = kotlinx.coroutines.withContext(kotlinx.coroutines.Dispatchers.IO) { AscendApiClient().fetchTripStatus() }
    }
    val s = live ?: fetched
    val body = buildString {
        if (s == null || !s.has("leg")) {
            append("Sem posições ainda. Ligue o compartilhamento ao sair.")
        } else {
            append("${s.optString("leg").replace("->", " → ")}\n")
            append("km ${s.optDouble("km_done").toInt()} de ${s.optDouble("km_total").toInt()} · faltam ${s.optDouble("to_destination_km").toInt()} km em linha reta\n")
            val delay = s.optInt("delay_min")
            append("chegada ~${s.optString("eta").drop(11).take(5)} (plano ${s.optString("planned_arrive").drop(11).take(5)}, ${if (delay >= 0) "+" else ""}$delay min)\n")
            s.optJSONArray("warnings")?.let { w ->
                for (i in 0 until minOf(w.length(), 3)) {
                    val o = w.getJSONObject(i)
                    append("⚠ ${o.optString("warning")} km ${o.optDouble("km").toInt()} por volta das ${o.optString("eta").drop(11).take(5)}\n")
                }
            }
        }
    }
    Column(Modifier.fillMaxWidth().border(1.dp, if (running) PhosphorGreen else MutedGreen, RectangleShape).padding(9.dp)) {
        Text(if (running) "VIAGEM · COMPARTILHANDO POSIÇÃO" else "VIAGEM SP → MONTEVIDÉU", color = PhosphorGreen,
            fontFamily = FontFamily.Monospace, fontWeight = FontWeight.Bold)
        Text(body.trim(), color = MutedGreen, fontFamily = FontFamily.Monospace, fontSize = 11.sp)
        Spacer(Modifier.height(6.dp))
        TerminalButton(if (running) "PARAR COMPARTILHAMENTO" else "COMPARTILHAR POSIÇÃO", !running, Modifier.fillMaxWidth()) {
            if (running) io.ascend.app.trip.TripTrackingService.stop(context) else io.ascend.app.trip.TripTrackingService.start(context)
        }
    }
}
