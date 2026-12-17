package io.ascend.app.ar

import android.app.Activity
import android.opengl.GLSurfaceView
import androidx.compose.foundation.Canvas
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.gestures.detectTapGestures
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.Text
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.RectangleShape
import androidx.compose.ui.input.pointer.pointerInput
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.platform.LocalLifecycleOwner
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.IntOffset
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.compose.ui.viewinterop.AndroidView
import androidx.lifecycle.Lifecycle
import androidx.lifecycle.LifecycleEventObserver
import com.google.ar.core.ArCoreApk
import com.google.ar.core.Session
import io.ascend.app.data.AscendApiClient
import io.ascend.app.data.NearbyNote
import io.ascend.app.geo.LocationTracker
import io.ascend.app.geo.OrientationTracker
import io.ascend.app.ui.SensorArNotesScreen
import io.ascend.app.ui.theme.Amber
import io.ascend.app.ui.theme.MutedGreen
import io.ascend.app.ui.theme.PhosphorGreen
import io.ascend.app.ui.theme.SurfaceBg
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.delay
import kotlinx.coroutines.withContext
import org.json.JSONObject
import kotlin.math.atan2
import kotlin.math.max
import kotlin.math.roundToInt
import kotlin.math.sqrt

private const val RADIUS_M = 500
private const val NEW_NOTE_ANCHOR = "__new_note__"

private sealed interface ArAvailability {
    data object Checking : ArAvailability
    data class Ready(val runtime: ArRuntime) : ArAvailability
    data class Unsupported(val reason: String) : ArAvailability
}

/**
 * AR notes on ARCore motion tracking (on-device VIO) with our own geo-registration.
 * Falls back to the sensor-only view on phones without ARCore.
 */
@Composable
fun ArNotesScreen(onCreateNoteAt: (JSONObject) -> Unit) {
    val context = LocalContext.current
    val activity = context as Activity
    val lifecycle = LocalLifecycleOwner.current.lifecycle
    var availability by remember { mutableStateOf<ArAvailability>(ArAvailability.Checking) }
    var installRequested by remember { mutableStateOf(false) }
    var resumeTick by remember { mutableIntStateOf(0) }

    DisposableEffect(lifecycle) {
        val observer = LifecycleEventObserver { _, event -> if (event == Lifecycle.Event.ON_RESUME) resumeTick++ }
        lifecycle.addObserver(observer)
        onDispose { lifecycle.removeObserver(observer) }
    }

    LaunchedEffect(resumeTick) {
        if (availability is ArAvailability.Ready) return@LaunchedEffect
        var check = ArCoreApk.getInstance().checkAvailability(context)
        while (check.isTransient) {
            delay(200)
            check = ArCoreApk.getInstance().checkAvailability(context)
        }
        availability = try {
            when {
                check == ArCoreApk.Availability.SUPPORTED_INSTALLED -> ArAvailability.Ready(ArRuntime.obtain(context))
                check.isSupported -> {
                    val status = ArCoreApk.getInstance().requestInstall(activity, !installRequested)
                    installRequested = true
                    if (status == ArCoreApk.InstallStatus.INSTALLED) ArAvailability.Ready(ArRuntime.obtain(context))
                    else ArAvailability.Checking // returns here on resume after the Play Store
                }
                else -> ArAvailability.Unsupported("ARCore is not supported on this phone")
            }
        } catch (e: Exception) {
            ArAvailability.Unsupported(e.message ?: e::class.java.simpleName)
        }
    }

    when (val a = availability) {
        ArAvailability.Checking -> Box(Modifier.fillMaxSize(), contentAlignment = Alignment.Center) {
            Text("Starting AR…", color = MutedGreen, fontFamily = FontFamily.Monospace)
        }
        is ArAvailability.Unsupported -> Column {
            Text("ARCore unavailable (${a.reason}); using sensor-only AR.", color = Amber,
                fontFamily = FontFamily.Monospace, fontSize = 11.sp, modifier = Modifier.padding(4.dp))
            SensorArNotesScreen()
        }
        is ArAvailability.Ready -> ArCoreNotes(a.runtime, onCreateNoteAt)
    }
}

@Composable
private fun ArCoreNotes(runtime: ArRuntime, onCreateNoteAt: (JSONObject) -> Unit) {
    val context = LocalContext.current
    val lifecycle = LocalLifecycleOwner.current.lifecycle
    val session = runtime.session
    val engine = runtime.engine
    val tracker = remember { LocationTracker(context) }
    val orientation = remember { OrientationTracker(context) }
    val registration = runtime.registration
    val solutionState by runtime.solution.collectAsState()
    var notes by remember { mutableStateOf<List<NearbyNote>>(emptyList()) }
    var error by remember { mutableStateOf<String?>(null) }
    var expanded by remember { mutableStateOf<NearbyNote?>(null) }
    val placed = runtime.placed
    val noteHeight = runtime.noteHeight
    val smoothers = remember { HashMap<String, Pair<OneEuroFilter, OneEuroFilter>>() }
    val layout = remember { LabelLayout() }
    var glView by remember { mutableStateOf<GLSurfaceView?>(null) }

    DisposableEffect(lifecycle) {
        tracker.start()
        orientation.start()
        val observer = LifecycleEventObserver { _, event ->
            when (event) {
                Lifecycle.Event.ON_RESUME -> { runCatching { session.resume() }; glView?.onResume() }
                Lifecycle.Event.ON_PAUSE -> { glView?.onPause(); session.pause() }
                else -> Unit
            }
        }
        lifecycle.addObserver(observer)
        runCatching { session.resume() }
        onDispose {
            lifecycle.removeObserver(observer)
            tracker.stop()
            orientation.stop()
            glView?.onPause()
            session.pause() // paused, not closed: the world frame and anchors survive tab switches
        }
    }

    val frame by engine.state.collectAsState()
    val rawFix by tracker.raw.collectAsState()

    // every GNSS fix becomes an (AR position, earth position) pair while tracking
    LaunchedEffect(rawFix) {
        val fix = rawFix ?: return@LaunchedEffect
        val f = engine.state.value ?: return@LaunchedEffect
        if (!f.tracking) return@LaunchedEffect
        registration.addFix(
            f.cameraPos[0].toDouble(), f.cameraPos[1].toDouble(), f.cameraPos[2].toDouble(),
            fix.latitude, fix.longitude, if (fix.hasAltitude()) fix.altitude else null,
            if (fix.hasAccuracy()) fix.accuracy.toDouble() else 30.0, fix.time,
        )
    }

    // compass prior + rate-limited solution updates + anchor maintenance, at 2 Hz
    LaunchedEffect(Unit) {
        var last = System.nanoTime()
        while (true) {
            delay(500)
            val f = engine.state.value
            val rot = orientation.rotation.value
            if (f != null && f.tracking && rot != null && registration.hasOrigin && kotlin.math.abs(f.cameraForward[1]) < 0.8f) {
                val decl = OrientationTracker.declination(registration.originLat, registration.originLon, null)
                registration.addCompass(
                    GeoRegistration.bearingAr(f.cameraForward[0].toDouble(), f.cameraForward[2].toDouble()),
                    orientation.cameraHeadingDeg(rot, decl).toDouble(),
                )
            }
            val now = System.nanoTime()
            registration.solve()?.let { target -> runtime.solution.value = GeoRegistration.approach(runtime.solution.value, target, (now - last) / 1e9) }
            last = now

            runtime.pendingExact?.let { (ll, pos) ->
                notes.firstOrNull { n -> n.note.lat != null && kotlin.math.abs(n.note.lat - ll[0]) < 1e-9 && kotlin.math.abs(n.note.lon!! - ll[1]) < 1e-9 }
                    ?.let { n ->
                        runtime.exact[n.note.id] = pos
                        engine.removeAnchor(NEW_NOTE_ANCHOR)
                        engine.placeAnchor(n.note.id, pos)
                        placed[n.note.id] = pos
                        runtime.pendingExact = null
                    }
            }
            val sol = runtime.solution.value ?: continue
            if (f == null || !f.tracking) continue
            for (nearby in notes) {
                val note = nearby.note
                if (note.id in runtime.exact) {
                    if (!engine.hasAnchor(note.id)) engine.placeAnchor(note.id, runtime.exact.getValue(note.id))
                    continue
                }
                val lat = note.lat ?: continue
                val lon = note.lon ?: continue
                val enu = registration.toEnu(lat, lon, note.altM)
                val y = noteHeight.getOrPut(note.id) {
                    // stored altitude when we have it; otherwise just above eye level, fixed once
                    if (note.altM != null) (enu[2] - sol.upOffset).toFloat() else f.cameraPos[1] + 0.4f
                }
                val target = GeoRegistration.enuToAr(sol, enu[0], enu[1], 0.0).let { floatArrayOf(it[0].toFloat(), y, it[2].toFloat()) }
                val current = placed[note.id]
                // re-anchor only when the estimate moved clearly beyond its own uncertainty
                val threshold = max(1.5, 2 * sol.sigmaPosM).toFloat()
                if (current == null || dist(current, target) > threshold || !engine.hasAnchor(note.id)) {
                    engine.placeAnchor(note.id, target)
                    placed[note.id] = target
                }
            }
            val wanted = notes.map { it.note.id }.toSet()
            for (id in placed.keys.toList()) if (id !in wanted) { engine.removeAnchor(id); placed.remove(id) }
        }
    }

    // nearby notes around the registered position (or the raw fix before registration)
    LaunchedEffect(Unit) {
        while (true) {
            val sol = runtime.solution.value
            val f = engine.state.value
            val here = if (sol != null && f != null && registration.hasOrigin) {
                val enu = GeoRegistration.arToEnu(sol, f.cameraPos[0].toDouble(), f.cameraPos[1].toDouble(), f.cameraPos[2].toDouble())
                registration.toLatLon(enu[0], enu[1])
            } else tracker.raw.value?.let { doubleArrayOf(it.latitude, it.longitude) }
            if (here != null) {
                val result = withContext(Dispatchers.IO) { runCatching { AscendApiClient().fetchNearbyNotes(here[0], here[1], RADIUS_M) } }
                result.onSuccess { notes = it; error = null }.onFailure { error = it.message }
                delay(if (runtime.pendingExact != null) 2_000 else 20_000)
            } else delay(1_000)
        }
    }

    // long-press on a surface: place a new note exactly there
    LaunchedEffect(Unit) {
        engine.hits.collect { hit ->
            val sol = runtime.solution.value ?: run { error = "Walk a few metres first so AR can find north"; return@collect }
            val enu = GeoRegistration.arToEnu(sol, hit[0].toDouble(), hit[1].toDouble(), hit[2].toDouble())
            val ll = registration.toLatLon(enu[0], enu[1], enu[2])
            engine.placeAnchor(NEW_NOTE_ANCHOR, hit)
            runtime.pendingExact = ll to hit
            onCreateNoteAt(
                JSONObject().put("lat", ll[0]).put("lon", ll[1])
                    .put("alt_m", ll[2])
                    .put("accuracy_m", sol.sigmaPosM)
            )
        }
    }

    Box(Modifier.fillMaxSize()) {
        AndroidView(
            modifier = Modifier.fillMaxSize(),
            factory = { ctx ->
                GLSurfaceView(ctx).apply {
                    preserveEGLContextOnPause = true
                    setEGLContextClientVersion(2)
                    setEGLConfigChooser(8, 8, 8, 8, 16, 0)
                    setRenderer(engine)
                    renderMode = GLSurfaceView.RENDERMODE_CONTINUOUSLY
                    glView = this
                }
            },
        )

        val f = frame
        val density = LocalDensity.current
        val cardW = with(density) { 190.dp.toPx() }
        val cardH = with(density) { 58.dp.toPx() }
        val topReserved = with(density) { 56.dp.toPx() }

        Box(
            Modifier.fillMaxSize().pointerInput(Unit) {
                detectTapGestures(onLongPress = { engine.requestHit(it.x, it.y) })
            }
        ) {
            if (f != null && f.tracking && f.width > 0) {
                val t = f.timestampNs / 1e9
                val byId = notes.associateBy { it.note.id }
                data class Visible(val note: NearbyNote, val x: Float, val y: Float, val distance: Float, val occluded: Boolean)
                val visible = ArrayList<Visible>()
                val offscreen = ArrayList<Pair<NearbyNote, Float>>() // note, signed horizontal angle (deg)
                for ((id, pos) in f.anchors) {
                    val nearby = byId[id] ?: continue
                    val distance = dist(pos, f.cameraPos)
                    val screen = ArMath.project(f.viewProj, pos, f.width, f.height)
                    if (screen == null || screen[0] < -cardW || screen[0] > f.width + cardW || screen[1] < 0 || screen[1] > f.height + cardH) {
                        offscreen += nearby to horizontalAngle(f.cameraForward, pos, f.cameraPos)
                        smoothers.remove(id)
                        continue
                    }
                    val (fx, fy) = smoothers.getOrPut(id) { OneEuroFilter() to OneEuroFilter() }
                    val sx = fx.filter(screen[0].toDouble(), t).toFloat()
                    val sy = fy.filter(screen[1].toDouble(), t).toFloat()
                    // depth image says something solid is clearly in front of the note
                    val occluded = f.sceneDepth[id]?.let { it < distance - 0.75f && distance < 8f } ?: false
                    visible += Visible(nearby, sx, sy, distance, occluded)
                }
                val placements = layout.layout(
                    visible.map { LabelLayout.Request(it.note.note.id, it.x, it.y, cardW, cardH, it.distance.toDouble()) },
                    f.width.toFloat(), f.height.toFloat(), reservedTop = topReserved,
                )

                Canvas(Modifier.fillMaxSize()) {
                    for (v in visible) {
                        val color = if (v.occluded) MutedGreen else PhosphorGreen
                        drawCircle(color, radius = 7f, center = Offset(v.x, v.y))
                        placements[v.note.note.id]?.let { p ->
                            drawLine(color, Offset(v.x, v.y), Offset(p.left + p.width / 2, p.top + p.height), strokeWidth = 2f)
                        }
                    }
                }
                for (v in visible) {
                    val p = placements[v.note.note.id] ?: continue
                    val alpha = if (v.occluded) 0.55f else 0.88f
                    Column(
                        Modifier
                            .offset { IntOffset(p.left.roundToInt(), p.top.roundToInt()) }
                            .size(with(density) { p.width.toDp() }, with(density) { p.height.toDp() })
                            .background(SurfaceBg.copy(alpha = alpha))
                            .border(1.dp, if (v.occluded) MutedGreen else PhosphorGreen, RectangleShape)
                            .clickable { expanded = v.note }
                            .padding(horizontal = 8.dp, vertical = 5.dp)
                    ) {
                        Text(v.note.note.title, color = if (v.occluded) MutedGreen else PhosphorGreen,
                            fontFamily = FontFamily.Monospace, fontWeight = FontWeight.Bold, fontSize = 13.sp,
                            maxLines = 1, overflow = TextOverflow.Ellipsis)
                        Text("%.0f m%s".format(v.distance, if (v.occluded) " · behind" else ""),
                            color = MutedGreen, fontFamily = FontFamily.Monospace, fontSize = 11.sp)
                    }
                }
                // off-screen notes: one stacked hint per side
                offscreen.groupBy { it.second > 0 }.forEach { (right, list) ->
                    val label = list.sortedBy { dist(f.anchors[it.first.note.id]!!, f.cameraPos) }
                        .take(3).joinToString("\n") { (n, _) -> "%s %.0f m".format(if (right) "▶" else "◀", n.distanceM) }
                    Text(label, color = Amber, fontFamily = FontFamily.Monospace, fontSize = 11.sp,
                        modifier = Modifier.align(if (right) Alignment.CenterEnd else Alignment.CenterStart)
                            .background(SurfaceBg.copy(alpha = 0.7f)).padding(4.dp))
                }
            }
        }

        val status = buildString {
            when {
                f == null -> append("Starting camera…")
                !f.tracking -> append(f.failure ?: "Tracking…")
                solutionState == null -> append("Tracking · walk a few metres to find north")
                else -> solutionState?.let { append("heading ±%.0f° · position ±%.0f m · %d notes".format(it.sigmaThetaDeg, it.sigmaPosM, notes.size)) }
            }
            f?.let { append(" · anchors ${it.anchors.size}/${placed.size}") }
            append(" · long-press a surface to add a note")
            error?.let { append("\n$it") }
        }
        val good = solutionState?.let { it.sigmaThetaDeg < 6 && it.sigmaPosM < 8 } ?: false
        Text(status, color = if (good) PhosphorGreen else Amber, fontFamily = FontFamily.Monospace, fontSize = 11.sp,
            modifier = Modifier.align(Alignment.TopStart).fillMaxWidth().background(SurfaceBg.copy(alpha = 0.75f)).padding(8.dp))

        expanded?.let { nearby ->
            Box(Modifier.fillMaxSize().background(Color.Black.copy(alpha = 0.6f)).clickable { expanded = null }) {
                Column(
                    Modifier.align(Alignment.Center).fillMaxWidth(0.9f).fillMaxHeight(0.7f)
                        .background(SurfaceBg).border(1.dp, PhosphorGreen, RectangleShape).padding(14.dp)
                        .verticalScroll(rememberScrollState())
                ) {
                    Text(nearby.note.title, color = PhosphorGreen, fontFamily = FontFamily.Monospace, fontWeight = FontWeight.Bold, fontSize = 16.sp)
                    Text("%.0f m away".format(nearby.distanceM) + if (nearby.note.tags.isEmpty()) "" else " · #" + nearby.note.tags.joinToString(" #"),
                        color = MutedGreen, fontFamily = FontFamily.Monospace, fontSize = 11.sp)
                    Spacer(Modifier.height(10.dp))
                    Text(nearby.note.content.ifBlank { "(empty note)" }, color = PhosphorGreen, fontFamily = FontFamily.Monospace, fontSize = 13.sp)
                    Spacer(Modifier.height(10.dp))
                    Text("tap anywhere to close", color = MutedGreen, fontFamily = FontFamily.Monospace, fontSize = 10.sp)
                }
            }
        }
    }
}

private fun dist(a: FloatArray, b: FloatArray): Float {
    val dx = a[0] - b[0]; val dy = a[1] - b[1]; val dz = a[2] - b[2]
    return sqrt(dx * dx + dy * dy + dz * dz)
}

/** Signed horizontal angle (deg) from camera forward to the point; positive = to the right. */
private fun horizontalAngle(forward: FloatArray, p: FloatArray, cam: FloatArray): Float {
    val dx = p[0] - cam[0]; val dz = p[2] - cam[2]
    val cross = forward[0] * dz - forward[2] * dx
    val dot = forward[0] * dx + forward[2] * dz
    return -Math.toDegrees(atan2(cross.toDouble(), dot.toDouble())).toFloat()
}
