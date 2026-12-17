package io.ascend.app.ui

import android.content.Context
import android.hardware.camera2.CameraCharacteristics
import android.hardware.camera2.CameraManager
import androidx.camera.core.CameraSelector
import androidx.camera.core.Preview
import androidx.camera.lifecycle.ProcessCameraProvider
import androidx.camera.view.PreviewView
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.Text
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.RectangleShape
import androidx.compose.ui.graphics.graphicsLayer
import androidx.compose.ui.layout.onSizeChanged
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.platform.LocalLifecycleOwner
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.IntOffset
import androidx.compose.ui.unit.IntSize
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.compose.ui.viewinterop.AndroidView
import androidx.core.content.ContextCompat
import io.ascend.app.data.AscendApiClient
import io.ascend.app.data.NearbyNote
import io.ascend.app.geo.ArProjection
import io.ascend.app.geo.LocationTracker
import io.ascend.app.geo.OrientationTracker
import io.ascend.app.ui.theme.Amber
import io.ascend.app.ui.theme.MutedGreen
import io.ascend.app.ui.theme.PhosphorGreen
import io.ascend.app.ui.theme.SurfaceBg
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.delay
import kotlinx.coroutines.withContext
import kotlin.math.roundToInt

private const val RADIUS_M = 500
/** Notes without a stored altitude float this far above the user's eye line. */
private const val HOVER_M = 1.5

/**
 * Camera preview with geotagged notes drawn where they were written. Position is the
 * Kalman-smoothed GNSS fix, orientation the fused rotation vector corrected to true north.
 * Tapping a card expands the note.
 */
@Composable
fun SensorArNotesScreen() {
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
    var notes by remember { mutableStateOf<List<NearbyNote>>(emptyList()) }
    var error by remember { mutableStateOf<String?>(null) }
    var expanded by remember { mutableStateOf<NearbyNote?>(null) }
    var size by remember { mutableStateOf(IntSize.Zero) }
    val focalMm = remember { backCameraOptics(context) }

    // refresh nearby notes every 20 s (and as soon as the first fix arrives)
    val hasFix = fix != null
    LaunchedEffect(hasFix) {
        while (hasFix) {
            val f = tracker.estimate.value ?: break
            val result = withContext(Dispatchers.IO) {
                runCatching { AscendApiClient().fetchNearbyNotes(f.lat, f.lon, RADIUS_M) }
            }
            result.onSuccess { notes = it; error = null }.onFailure { error = it.message }
            delay(20_000)
        }
    }

    Box(Modifier.fillMaxSize().onSizeChanged { size = it }) {
        CameraPreview()

        val f = fix
        val r = rotation
        if (f != null && r != null && size.width > 0) {
            val declination = remember(f.lat.roundToInt(), f.lon.roundToInt()) {
                OrientationTracker.declination(f.lat, f.lon, f.altM)
            }
            // focal length in preview pixels for a FILL_CENTER preview of a portrait screen
            val focalPx = focalMm?.let { (fmm, sensorW, sensorH) ->
                maxOf(size.width * fmm / sensorH, size.height * fmm / sensorW)
            } ?: (size.width / (2 * 0.62f)) // ~64 deg horizontal fallback
            val cx = size.width / 2f
            val cy = size.height / 2f
            val density = LocalDensity.current

            notes.sortedByDescending { it.distanceM }.forEach { nearby ->
                val note = nearby.note
                val target = ArProjection.enu(
                    f.lat, f.lon, f.altM ?: 0.0,
                    note.lat ?: return@forEach, note.lon ?: return@forEach,
                    (note.altM ?: f.altM ?: 0.0) + HOVER_M,
                )
                val p = ArProjection.project(target, r, declination, focalPx, cx, cy)
                if (!p.inFront || p.x < -200 || p.x > size.width + 200 || p.y < -200 || p.y > size.height + 200) {
                    EdgeHint(nearby, p, size)
                    return@forEach
                }
                val scale = (25.0 / nearby.distanceM.coerceAtLeast(5.0)).coerceIn(0.55, 1.25).toFloat()
                val cardWidth = with(density) { 180.dp.toPx() }
                Column(
                    Modifier
                        .offset { IntOffset((p.x - cardWidth / 2).roundToInt(), p.y.roundToInt()) }
                        .graphicsLayer(scaleX = scale, scaleY = scale)
                        .width(180.dp)
                        .background(SurfaceBg.copy(alpha = 0.82f))
                        .border(1.dp, PhosphorGreen, RectangleShape)
                        .clickable { expanded = nearby }
                        .padding(8.dp)
                ) {
                    Text(note.title, color = PhosphorGreen, fontFamily = FontFamily.Monospace,
                        fontWeight = FontWeight.Bold, fontSize = 13.sp, maxLines = 2, overflow = TextOverflow.Ellipsis)
                    Text("%.0f m".format(nearby.distanceM), color = MutedGreen, fontFamily = FontFamily.Monospace, fontSize = 11.sp)
                }
            }
        }

        StatusBar(fix?.accuracyM, notes.size, rotation?.let { rr -> fix?.let { orientation.cameraHeadingDeg(rr, OrientationTracker.declination(it.lat, it.lon, it.altM)) } }, error,
            Modifier.align(Alignment.TopStart))

        expanded?.let { nearby ->
            Box(Modifier.fillMaxSize().background(Color.Black.copy(alpha = 0.6f)).clickable { expanded = null }) {
                Column(
                    Modifier.align(Alignment.Center).fillMaxWidth(0.9f).fillMaxHeight(0.7f)
                        .background(SurfaceBg).border(1.dp, PhosphorGreen, RectangleShape).padding(14.dp)
                        .verticalScroll(rememberScrollState())
                ) {
                    Text(nearby.note.title, color = PhosphorGreen, fontFamily = FontFamily.Monospace, fontWeight = FontWeight.Bold, fontSize = 16.sp)
                    Text("%.0f m away · bearing %.0f°".format(nearby.distanceM, nearby.bearingDeg) +
                        if (nearby.note.tags.isEmpty()) "" else " · #" + nearby.note.tags.joinToString(" #"),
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

@Composable
private fun CameraPreview() {
    val context = LocalContext.current
    val lifecycleOwner = LocalLifecycleOwner.current
    AndroidView(
        modifier = Modifier.fillMaxSize(),
        factory = { ctx ->
            val view = PreviewView(ctx).apply { scaleType = PreviewView.ScaleType.FILL_CENTER }
            val providerFuture = ProcessCameraProvider.getInstance(ctx)
            providerFuture.addListener({
                val provider = providerFuture.get()
                val preview = Preview.Builder().build().also { it.setSurfaceProvider(view.surfaceProvider) }
                runCatching {
                    provider.unbindAll()
                    provider.bindToLifecycle(lifecycleOwner, CameraSelector.DEFAULT_BACK_CAMERA, preview)
                }
            }, ContextCompat.getMainExecutor(context))
            view
        }
    )
}

@Composable
private fun EdgeHint(nearby: NearbyNote, p: ArProjection.ScreenPoint, size: IntSize) {
    // clamp the (possibly far off-screen) direction to the screen border
    val cx = size.width / 2f
    val cy = size.height / 2f
    val dx = p.x - cx
    val dy = p.y - cy
    val k = minOf(
        if (dx != 0f) (cx - 40) / kotlin.math.abs(dx) else Float.MAX_VALUE,
        if (dy != 0f) (cy - 120) / kotlin.math.abs(dy) else Float.MAX_VALUE,
    )
    val x = cx + dx * k
    val y = cy + dy * k
    val arrow = when {
        kotlin.math.abs(dx) > kotlin.math.abs(dy) -> if (dx > 0) "▶" else "◀"
        else -> if (dy > 0) "▼" else "▲"
    }
    Text(
        "$arrow %.0f m".format(nearby.distanceM),
        color = Amber, fontFamily = FontFamily.Monospace, fontSize = 11.sp,
        modifier = Modifier.offset { IntOffset(x.roundToInt() - 40, y.roundToInt()) }
            .background(SurfaceBg.copy(alpha = 0.7f)).padding(horizontal = 4.dp)
    )
}

@Composable
private fun StatusBar(accuracy: Double?, count: Int, heading: Float?, error: String?, modifier: Modifier) {
    val text = buildString {
        append(if (accuracy == null) "waiting for GPS" else "± %.0f m".format(accuracy))
        append(" · $count notes within $RADIUS_M m")
        heading?.let { append(" · %03.0f°".format(it)) }
        error?.let { append("\n$it") }
    }
    Text(text, color = if (accuracy == null || accuracy > 15) Amber else PhosphorGreen,
        fontFamily = FontFamily.Monospace, fontSize = 11.sp,
        modifier = modifier.fillMaxWidth().background(SurfaceBg.copy(alpha = 0.75f)).padding(8.dp))
}

/** (focal length mm, sensor width mm, sensor height mm) of the back camera, if reported. */
private fun backCameraOptics(context: Context): Triple<Float, Float, Float>? = runCatching {
    val manager = context.getSystemService(Context.CAMERA_SERVICE) as CameraManager
    val id = manager.cameraIdList.first {
        manager.getCameraCharacteristics(it).get(CameraCharacteristics.LENS_FACING) == CameraCharacteristics.LENS_FACING_BACK
    }
    val chars = manager.getCameraCharacteristics(id)
    val focal = chars.get(CameraCharacteristics.LENS_INFO_AVAILABLE_FOCAL_LENGTHS)!!.first()
    val sensor = chars.get(CameraCharacteristics.SENSOR_INFO_PHYSICAL_SIZE)!!
    Triple(focal, sensor.width, sensor.height)
}.getOrNull()
