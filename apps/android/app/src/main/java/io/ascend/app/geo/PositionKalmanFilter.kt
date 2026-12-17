package io.ascend.app.geo

import kotlin.math.cos
import kotlin.math.max

/**
 * Constant-velocity Kalman filter for GNSS fixes.
 *
 * State per horizontal axis is [position, velocity] in metres in a local tangent plane
 * (east/north) anchored at the first fix; the two axes are independent, so each is a 2x2
 * filter. Altitude gets its own random-walk filter because GNSS altitude noise is several
 * times the horizontal noise. Measurement variance comes from each fix's reported accuracy,
 * so a 3 m fix pulls hard and a 40 m network fix barely moves the estimate.
 */
class PositionKalmanFilter(
    /** Expected acceleration of a walking person (m/s^2); drives process noise. */
    private val accelerationNoise: Double = 1.0,
    /** Vertical drift allowance (m/s^2 equivalent) for the altitude filter. */
    private val altitudeNoise: Double = 0.5,
) {
    private var originLat = 0.0
    private var originLon = 0.0
    private var metresPerDegLat = METRES_PER_DEG_LAT
    private var metresPerDegLon = 0.0
    private var lastTimeMs = 0L
    private var initialised = false

    private val east = Axis()
    private val north = Axis()
    private var alt = 0.0
    private var altVar = 0.0
    private var hasAlt = false

    data class Estimate(
        val lat: Double,
        val lon: Double,
        val altM: Double?,
        /** 1-sigma horizontal uncertainty in metres. */
        val accuracyM: Double,
        val speedMps: Double,
    )

    fun reset() {
        initialised = false
        hasAlt = false
    }

    fun update(lat: Double, lon: Double, accuracyM: Double, timeMs: Long, altM: Double? = null, altAccuracyM: Double? = null): Estimate {
        val r = max(accuracyM, 1.0).let { it * it }
        if (!initialised) {
            originLat = lat
            originLon = lon
            Geodesy.metresPerDegree(lat).let { metresPerDegLat = it[0]; metresPerDegLon = it[1] }
            east.init(0.0, r)
            north.init(0.0, r)
            lastTimeMs = timeMs
            initialised = true
        } else {
            val dt = ((timeMs - lastTimeMs).coerceAtLeast(0)) / 1000.0
            lastTimeMs = timeMs
            east.predict(dt, accelerationNoise)
            north.predict(dt, accelerationNoise)
            east.correct((lon - originLon) * metresPerDegLon, r)
            north.correct((lat - originLat) * metresPerDegLat, r)
        }
        if (altM != null) {
            val ra = max(altAccuracyM ?: (accuracyM * 2), 2.0).let { it * it }
            if (!hasAlt) {
                alt = altM
                altVar = ra
                hasAlt = true
            } else {
                altVar += altitudeNoise * altitudeNoise
                val k = altVar / (altVar + ra)
                alt += k * (altM - alt)
                altVar *= (1 - k)
            }
        }
        return estimate()
    }

    fun estimate(): Estimate = Estimate(
        lat = originLat + north.x / metresPerDegLat,
        lon = originLon + east.x / metresPerDegLon,
        altM = if (hasAlt) alt else null,
        accuracyM = kotlin.math.sqrt((east.pxx + north.pxx) / 2),
        speedMps = kotlin.math.hypot(east.v, north.v),
    )

    /** One axis: x = position, v = velocity, P = [[pxx, pxv], [pxv, pvv]]. */
    private class Axis {
        var x = 0.0
        var v = 0.0
        var pxx = 0.0
        var pxv = 0.0
        var pvv = 0.0

        fun init(position: Double, variance: Double) {
            x = position
            v = 0.0
            pxx = variance
            pxv = 0.0
            pvv = 4.0 // up to ~2 m/s unknown walking speed
        }

        fun predict(dt: Double, accel: Double) {
            x += v * dt
            // P = F P F^T + Q, F = [[1, dt], [0, 1]], Q from white-noise acceleration
            val q = accel * accel
            val dt2 = dt * dt
            val newPxx = pxx + 2 * dt * pxv + dt2 * pvv + q * dt2 * dt2 / 4
            val newPxv = pxv + dt * pvv + q * dt2 * dt / 2
            val newPvv = pvv + q * dt2
            pxx = newPxx
            pxv = newPxv
            pvv = newPvv
        }

        fun correct(measured: Double, variance: Double) {
            val s = pxx + variance
            val kx = pxx / s
            val kv = pxv / s
            val innovation = measured - x
            x += kx * innovation
            v += kv * innovation
            val newPxx = (1 - kx) * pxx
            val newPxv = (1 - kx) * pxv
            val newPvv = pvv - kv * pxv
            pxx = newPxx
            pxv = newPxv
            pvv = newPvv
        }
    }

    companion object {
        const val METRES_PER_DEG_LAT = 111_320.0
    }
}
