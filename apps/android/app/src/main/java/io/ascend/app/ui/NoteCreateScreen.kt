package io.ascend.app.ui

import androidx.compose.foundation.border
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.Checkbox
import androidx.compose.material3.CheckboxDefaults
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.OutlinedTextFieldDefaults
import androidx.compose.material3.Text
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.RectangleShape
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import io.ascend.app.data.AscendApiClient
import io.ascend.app.geo.LocationTracker
import io.ascend.app.geo.OrientationTracker
import io.ascend.app.ui.theme.Amber
import io.ascend.app.ui.theme.MutedGreen
import io.ascend.app.ui.theme.PhosphorGreen
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import org.json.JSONObject

/** New note form; geotags with the Kalman-smoothed fix and the camera heading at save time. */
@Composable
fun NoteCreateScreen(presetGeo: JSONObject? = null, onDone: (saved: Boolean) -> Unit) {
    val context = LocalContext.current
    val tracker = remember { LocationTracker(context) }
    val orientation = remember { OrientationTracker(context) }
    DisposableEffect(Unit) {
        tracker.start()
        orientation.start()
        onDispose {
            tracker.stop()
            orientation.stop()
        }
    }
    val fix by tracker.estimate.collectAsState()
    val rotation by orientation.rotation.collectAsState()
    val scope = rememberCoroutineScope()
    var title by remember { mutableStateOf("") }
    var body by remember { mutableStateOf("") }
    var tags by remember { mutableStateOf("") }
    var geotag by remember { mutableStateOf(true) }
    var saving by remember { mutableStateOf(false) }
    var error by remember { mutableStateOf<String?>(null) }

    val fieldColors = OutlinedTextFieldDefaults.colors(
        focusedTextColor = PhosphorGreen, unfocusedTextColor = PhosphorGreen,
        focusedBorderColor = PhosphorGreen, unfocusedBorderColor = MutedGreen,
        focusedLabelColor = PhosphorGreen, unfocusedLabelColor = MutedGreen, cursorColor = PhosphorGreen
    )

    Column(Modifier.fillMaxSize().imePadding().verticalScroll(rememberScrollState()), verticalArrangement = Arrangement.spacedBy(10.dp)) {
        Text("NEW NOTE", color = PhosphorGreen, fontFamily = FontFamily.Monospace, fontWeight = FontWeight.Bold)
        // actions on top so the keyboard never hides them
        Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            TerminalButton(if (saving) "SAVING…" else "SAVE", true, Modifier.weight(1f)) {
                if (saving || title.isBlank()) return@TerminalButton
                saving = true
                val current = fix
                val geo = if (geotag && presetGeo != null) presetGeo else if (geotag && current != null) {
                    JSONObject().put("lat", current.lat).put("lon", current.lon).put("accuracy_m", current.accuracyM).apply {
                        current.altM?.let { put("alt_m", it) }
                        rotation?.let { r ->
                            val decl = OrientationTracker.declination(current.lat, current.lon, current.altM)
                            put("heading_deg", orientation.cameraHeadingDeg(r, decl).toDouble())
                        }
                    }
                } else null
                scope.launch {
                    val result = withContext(Dispatchers.IO) {
                        runCatching {
                            AscendApiClient().createNote(
                                title.trim(), body, tags.split(",").map { it.trim() }.filter { it.isNotEmpty() }, geo
                            )
                        }
                    }
                    saving = false
                    result.onSuccess { onDone(true) }.onFailure { error = it.message ?: "Save failed" }
                }
            }
            TerminalButton("CANCEL", false, Modifier.weight(1f)) { onDone(false) }
        }
        OutlinedTextField(title, { title = it }, label = { Text("Title") }, singleLine = true,
            modifier = Modifier.fillMaxWidth(), colors = fieldColors, shape = RectangleShape)
        OutlinedTextField(body, { body = it }, label = { Text("Note") }, minLines = 5,
            modifier = Modifier.fillMaxWidth(), colors = fieldColors, shape = RectangleShape)
        OutlinedTextField(tags, { tags = it }, label = { Text("Tags (comma separated)") }, singleLine = true,
            modifier = Modifier.fillMaxWidth(), colors = fieldColors, shape = RectangleShape)

        Row(verticalAlignment = Alignment.CenterVertically) {
            Checkbox(geotag, { geotag = it }, colors = CheckboxDefaults.colors(checkedColor = PhosphorGreen, uncheckedColor = MutedGreen))
            val status = when {
                !geotag -> "Not geotagged"
                presetGeo != null -> "Placed in AR ± %.0f m".format(presetGeo.optDouble("accuracy_m", 0.0))
                fix == null -> "Waiting for a location fix…"
                else -> "Geotag ± %.0f m%s".format(fix!!.accuracyM, if (fix!!.accuracyM > 10) " (stand still to improve)" else "")
            }
            Text(status, color = if (geotag && (fix?.accuracyM ?: 99.0) > 15) Amber else MutedGreen,
                fontFamily = FontFamily.Monospace, fontSize = 11.sp)
        }

        error?.let { Text(it, color = Amber, fontFamily = FontFamily.Monospace, fontSize = 11.sp) }

    }
}
