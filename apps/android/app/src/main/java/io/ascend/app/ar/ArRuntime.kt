package io.ascend.app.ar

import android.content.Context
import com.google.ar.core.Session
import kotlinx.coroutines.flow.MutableStateFlow

/**
 * One ARCore session for the whole app. Switching tabs only pauses it, so the tracked
 * world frame, its anchors and the geo-registration survive; a note dropped on a surface
 * stays exactly on that surface for as long as the app runs.
 */
class ArRuntime private constructor(context: Context) {
    val session = Session(context)
    val engine = ArEngine(context, session)
    val registration = GeoRegistration()
    val solution = MutableStateFlow<GeoRegistration.Solution?>(null)
    /** note id -> AR position we anchored it at (from the registration). */
    val placed = HashMap<String, FloatArray>()
    /** note id -> AR y fixed at first placement for notes without altitude. */
    val noteHeight = HashMap<String, Float>()
    /** note id -> exact AR position from a surface hit; never re-placed from GNSS. */
    val exact = HashMap<String, FloatArray>()
    /** A surface hit waiting for its note to be saved: (lat, lon) -> AR position. */
    var pendingExact: Pair<DoubleArray, FloatArray>? = null

    companion object {
        @Volatile private var instance: ArRuntime? = null

        fun obtain(context: Context): ArRuntime =
            instance ?: synchronized(this) { instance ?: ArRuntime(context.applicationContext).also { instance = it } }

        fun close() {
            instance?.session?.close()
            instance = null
        }
    }
}
