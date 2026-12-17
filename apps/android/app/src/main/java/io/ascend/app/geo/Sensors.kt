package io.ascend.app.geo

import android.annotation.SuppressLint
import android.content.Context
import android.hardware.GeomagneticField
import android.hardware.Sensor
import android.hardware.SensorEvent
import android.hardware.SensorEventListener
import android.hardware.SensorManager
import android.location.Location
import android.location.LocationListener
import android.location.LocationManager
import android.os.Looper
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow

/** GNSS + network fixes smoothed by [PositionKalmanFilter]. Call start/stop with the screen. */
class LocationTracker(context: Context) : LocationListener {
    private val manager = context.getSystemService(Context.LOCATION_SERVICE) as LocationManager
    private val filter = PositionKalmanFilter()
    private val _estimate = MutableStateFlow<PositionKalmanFilter.Estimate?>(null)
    val estimate: StateFlow<PositionKalmanFilter.Estimate?> = _estimate.asStateFlow()
    /** Unfiltered fixes, for consumers that do their own estimation (AR geo-registration). */
    private val _raw = MutableStateFlow<Location?>(null)
    val raw: StateFlow<Location?> = _raw.asStateFlow()

    @SuppressLint("MissingPermission")
    fun start() {
        filter.reset()
        for (provider in listOf(LocationManager.GPS_PROVIDER, LocationManager.NETWORK_PROVIDER)) {
            if (manager.isProviderEnabled(provider)) {
                runCatching { manager.requestLocationUpdates(provider, 1000L, 0f, this, Looper.getMainLooper()) }
            }
        }
        manager.getProviders(true)
            .mapNotNull { runCatching { manager.getLastKnownLocation(it) }.getOrNull() }
            .filter { System.currentTimeMillis() - it.time < 120_000 }
            .maxByOrNull { it.time }
            ?.let(::onLocationChanged)
    }

    fun stop() = manager.removeUpdates(this)

    override fun onLocationChanged(location: Location) {
        _raw.value = location
        val verticalAccuracy = if (location.hasVerticalAccuracy()) location.verticalAccuracyMeters.toDouble() else null
        _estimate.value = filter.update(
            location.latitude,
            location.longitude,
            if (location.hasAccuracy()) location.accuracy.toDouble() else 30.0,
            location.time,
            if (location.hasAltitude()) location.altitude else null,
            verticalAccuracy,
        )
    }

    @Deprecated("Deprecated in Java")
    override fun onStatusChanged(provider: String?, status: Int, extras: android.os.Bundle?) = Unit
    override fun onProviderEnabled(provider: String) = Unit
    override fun onProviderDisabled(provider: String) = Unit
}

/** Fused rotation-vector orientation, lightly low-passed, plus true-north declination. */
class OrientationTracker(context: Context) : SensorEventListener {
    private val sensors = context.getSystemService(Context.SENSOR_SERVICE) as SensorManager
    private val raw = FloatArray(9)
    private val smoothed = FloatArray(9)
    private var primed = false
    private val _rotation = MutableStateFlow<FloatArray?>(null)
    val rotation: StateFlow<FloatArray?> = _rotation.asStateFlow()
    var accuracy = SensorManager.SENSOR_STATUS_UNRELIABLE
        private set

    val available: Boolean get() = sensors.getDefaultSensor(Sensor.TYPE_ROTATION_VECTOR) != null

    fun start() {
        sensors.getDefaultSensor(Sensor.TYPE_ROTATION_VECTOR)?.let {
            sensors.registerListener(this, it, SensorManager.SENSOR_DELAY_GAME)
        }
    }

    fun stop() = sensors.unregisterListener(this)

    override fun onSensorChanged(event: SensorEvent) {
        SensorManager.getRotationMatrixFromVector(raw, event.values)
        val alpha = if (primed) 0.2f else 1f
        for (i in 0 until 9) smoothed[i] += alpha * (raw[i] - smoothed[i])
        primed = true
        _rotation.value = smoothed.copyOf()
    }

    override fun onAccuracyChanged(sensor: Sensor, accuracy: Int) {
        this.accuracy = accuracy
    }

    /** Heading of the back camera in degrees from true north. */
    fun cameraHeadingDeg(rotation: FloatArray, declination: Float): Float {
        // camera direction in world = R * (0, 0, -1) = -(third column)
        val east = -rotation[2]
        val north = -rotation[5]
        val magnetic = Math.toDegrees(kotlin.math.atan2(east.toDouble(), north.toDouble())).toFloat()
        return (magnetic + declination + 360f) % 360f
    }

    companion object {
        fun declination(lat: Double, lon: Double, altM: Double?): Float =
            GeomagneticField(lat.toFloat(), lon.toFloat(), (altM ?: 0.0).toFloat(), System.currentTimeMillis()).declination
    }
}
