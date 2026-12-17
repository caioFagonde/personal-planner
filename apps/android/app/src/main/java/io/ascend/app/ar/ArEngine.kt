package io.ascend.app.ar

import android.content.Context
import android.opengl.GLES20
import android.opengl.GLSurfaceView
import android.opengl.Matrix
import android.view.Surface
import android.view.WindowManager
import com.google.ar.core.Anchor
import com.google.ar.core.Config
import com.google.ar.core.Coordinates2d
import com.google.ar.core.DepthPoint
import com.google.ar.core.Plane
import com.google.ar.core.Point
import com.google.ar.core.Pose
import com.google.ar.core.Session
import com.google.ar.core.TrackingFailureReason
import com.google.ar.core.TrackingState
import kotlinx.coroutines.flow.MutableSharedFlow
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.SharedFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asSharedFlow
import kotlinx.coroutines.flow.asStateFlow
import java.nio.ByteOrder
import java.util.concurrent.ConcurrentHashMap
import java.util.concurrent.ConcurrentLinkedQueue
import javax.microedition.khronos.egl.EGLConfig
import javax.microedition.khronos.opengles.GL10

/** Everything the Compose overlay needs from one AR frame. Immutable snapshot. */
data class ArFrameState(
    val timestampNs: Long,
    val tracking: Boolean,
    val failure: String?,
    val viewProj: FloatArray,
    val cameraPos: FloatArray,
    /** Camera forward (-Z of the display-oriented pose) in AR world. */
    val cameraForward: FloatArray,
    /** id -> AR world position of every tracked anchor. */
    val anchors: Map<String, FloatArray>,
    /** id -> measured scene depth (m) along the ray to the anchor, if the depth API had it. */
    val sceneDepth: Map<String, Float>,
    val width: Int,
    val height: Int,
)

/**
 * Owns the ARCore session and the GL thread. ARCore runs on-device only (motion tracking
 * + optional depth); no cloud anchors, no Geospatial API. Anchors are requested by id
 * from the UI thread and created on the GL thread, where the current Frame lives.
 */
class ArEngine(private val context: Context, val session: Session) : GLSurfaceView.Renderer {
    private val background = BackgroundRenderer()
    private var width = 0
    private var height = 0
    private val anchors = ConcurrentHashMap<String, Anchor>()
    private val pendingAnchors = ConcurrentLinkedQueue<kotlin.Pair<String, FloatArray?>>() // null = detach
    private val pendingHits = ConcurrentLinkedQueue<FloatArray>()
    private val _state = MutableStateFlow<ArFrameState?>(null)
    val state: StateFlow<ArFrameState?> = _state.asStateFlow()
    private val _hits = MutableSharedFlow<FloatArray>(extraBufferCapacity = 4)
    /** World positions (x, y, z) of surfaces hit by long-press rays. */
    val hits: SharedFlow<FloatArray> = _hits.asSharedFlow()
    private var frameCount = 0L
    private var lastDepth: Map<String, Float> = emptyMap()

    init {
        val config = Config(session).apply {
            focusMode = Config.FocusMode.AUTO
            updateMode = Config.UpdateMode.LATEST_CAMERA_IMAGE
            planeFindingMode = Config.PlaneFindingMode.HORIZONTAL_AND_VERTICAL
            if (session.isDepthModeSupported(Config.DepthMode.AUTOMATIC)) depthMode = Config.DepthMode.AUTOMATIC
        }
        session.configure(config)
    }

    fun placeAnchor(id: String, worldPos: FloatArray) { pendingAnchors.add(id to worldPos) }
    fun removeAnchor(id: String) { pendingAnchors.add(id to null) }
    fun requestHit(x: Float, y: Float) { pendingHits.add(floatArrayOf(x, y)) }
    fun hasAnchor(id: String) = anchors.containsKey(id)

    override fun onSurfaceCreated(gl: GL10?, config: EGLConfig?) {
        GLES20.glClearColor(0f, 0f, 0f, 1f)
        background.createOnGlThread()
        session.setCameraTextureName(background.textureId)
    }

    override fun onSurfaceChanged(gl: GL10?, w: Int, h: Int) {
        GLES20.glViewport(0, 0, w, h)
        width = w; height = h
        @Suppress("DEPRECATION")
        val rotation = (context.getSystemService(Context.WINDOW_SERVICE) as WindowManager).defaultDisplay?.rotation ?: Surface.ROTATION_0
        session.setDisplayGeometry(rotation, w, h)
    }

    override fun onDrawFrame(gl: GL10?) {
        GLES20.glClear(GLES20.GL_COLOR_BUFFER_BIT or GLES20.GL_DEPTH_BUFFER_BIT)
        val frame = try { session.update() } catch (e: Exception) { return }
        background.draw(frame)
        val camera = frame.camera
        frameCount++

        while (true) {
            val (id, pos) = pendingAnchors.poll() ?: break
            anchors.remove(id)?.detach()
            if (pos != null && camera.trackingState == TrackingState.TRACKING) {
                anchors[id] = session.createAnchor(Pose.makeTranslation(pos[0], pos[1], pos[2]))
            }
        }
        while (true) {
            val xy = pendingHits.poll() ?: break
            if (camera.trackingState != TrackingState.TRACKING) continue
            frame.hitTest(xy[0], xy[1]).firstOrNull { hit ->
                when (val t = hit.trackable) {
                    is Plane -> t.isPoseInPolygon(hit.hitPose)
                    is DepthPoint -> true
                    is Point -> t.orientationMode == Point.OrientationMode.ESTIMATED_SURFACE_NORMAL
                    else -> false
                }
            }?.let { _hits.tryEmit(it.hitPose.translation) }
        }

        val tracking = camera.trackingState == TrackingState.TRACKING
        val view = FloatArray(16); val proj = FloatArray(16); val viewProj = FloatArray(16)
        camera.getViewMatrix(view, 0)
        camera.getProjectionMatrix(proj, 0, 0.1f, 3000f)
        Matrix.multiplyMM(viewProj, 0, proj, 0, view, 0)
        val pose = camera.displayOrientedPose
        val forward = pose.zAxis.let { floatArrayOf(-it[0], -it[1], -it[2]) }
        val positions = HashMap<String, FloatArray>()
        for ((id, anchor) in anchors) if (anchor.trackingState == TrackingState.TRACKING) positions[id] = anchor.pose.translation

        if (tracking && frameCount % 6 == 0L && positions.isNotEmpty()) {
            lastDepth = sampleDepth(frame, viewProj, positions)
        }

        _state.value = ArFrameState(
            timestampNs = frame.timestamp,
            tracking = tracking,
            failure = if (tracking) null else describe(camera.trackingFailureReason),
            viewProj = viewProj,
            cameraPos = pose.translation,
            cameraForward = forward,
            anchors = positions,
            sceneDepth = lastDepth,
            width = width,
            height = height,
        )
    }

    /** Scene depth at each anchor's pixel from the 16-bit depth image (millimetres). */
    private fun sampleDepth(frame: com.google.ar.core.Frame, viewProj: FloatArray, positions: Map<String, FloatArray>): Map<String, Float> {
        val image = try { frame.acquireDepthImage16Bits() } catch (e: Exception) { return emptyMap() }
        image.use { img ->
            val plane = img.planes[0]
            val buffer = plane.buffer.order(ByteOrder.nativeOrder())
            val out = HashMap<String, Float>()
            for ((id, p) in positions) {
                val screen = ArMath.project(viewProj, p, width, height) ?: continue
                val view = floatArrayOf(screen[0], screen[1])
                val imgCoords = FloatArray(2)
                frame.transformCoordinates2d(Coordinates2d.VIEW, view, Coordinates2d.IMAGE_NORMALIZED, imgCoords)
                val ix = (imgCoords[0] * img.width).toInt()
                val iy = (imgCoords[1] * img.height).toInt()
                if (ix !in 0 until img.width || iy !in 0 until img.height) continue
                val index = iy * plane.rowStride + ix * plane.pixelStride
                val mm = buffer.getShort(index).toInt() and 0xFFFF
                if (mm > 0) out[id] = mm / 1000f
            }
            return out
        }
    }

    private fun describe(reason: TrackingFailureReason): String = when (reason) {
        TrackingFailureReason.INSUFFICIENT_LIGHT -> "Too dark"
        TrackingFailureReason.EXCESSIVE_MOTION -> "Moving too fast"
        TrackingFailureReason.INSUFFICIENT_FEATURES -> "Point at something with texture"
        TrackingFailureReason.CAMERA_UNAVAILABLE -> "Camera unavailable"
        else -> "Move the phone slowly to start tracking"
    }
}

object ArMath {
    /** World point -> screen pixels (x right, y down), or null if behind the camera. */
    fun project(viewProj: FloatArray, p: FloatArray, width: Int, height: Int): FloatArray? {
        val v = floatArrayOf(p[0], p[1], p[2], 1f)
        val clip = FloatArray(4)
        Matrix.multiplyMV(clip, 0, viewProj, 0, v, 0)
        if (clip[3] <= 0.05f) return null
        val nx = clip[0] / clip[3]
        val ny = clip[1] / clip[3]
        return floatArrayOf((nx + 1f) / 2f * width, (1f - ny) / 2f * height, clip[3])
    }
}
