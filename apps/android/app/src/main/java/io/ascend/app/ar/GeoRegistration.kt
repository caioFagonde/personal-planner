package io.ascend.app.ar

import io.ascend.app.geo.Geodesy
import kotlin.math.PI
import kotlin.math.atan2
import kotlin.math.cos
import kotlin.math.hypot
import kotlin.math.max
import kotlin.math.min
import kotlin.math.sin
import kotlin.math.sqrt

/**
 * Aligns the AR session's local frame with the earth (east/north/up).
 *
 * ARCore gives a gravity-aligned frame (y up) whose yaw and origin are arbitrary, so the
 * map from AR to ENU has four unknowns: yaw θ, translation (tE, tN) and a vertical offset.
 * Each GNSS fix paired with the camera's AR position at that moment is one observation;
 * the compass gives a weak, bias-prone prior on θ. We solve a weighted 2D Procrustes
 * problem over a sliding window and fuse it with the compass prior by inverse variance.
 * As the walked path grows, the trajectory shape pins θ far better than the magnetometer.
 *
 * Horizontal AR coordinates use a = (x, -z), so with θ = 0 the AR "forward" (-z) is north:
 *   ENU = R(θ) a + t,  R(θ) counter-clockwise; bearings in ENU = bearings in a - θ.
 */
class GeoRegistration(
    private val windowMs: Long = 300_000,
    private val maxPairs: Int = 400,
    private val compassSigmaDeg: Double = 20.0,
    private val minCompassSigmaDeg: Double = 8.0,
) {
    data class Pair(val ax: Double, val ay: Double, val arY: Double, val e: Double, val n: Double, val alt: Double?, val sigma: Double, val timeMs: Long)

    data class Solution(
        val thetaRad: Double,
        val tE: Double,
        val tN: Double,
        /** ENU up = AR y + upOffset. */
        val upOffset: Double,
        val sigmaThetaDeg: Double,
        val sigmaPosM: Double,
        val pairs: Int,
    )

    private val pairs = ArrayDeque<Pair>()
    private var compassSin = 0.0
    private var compassCos = 0.0
    private var compassCount = 0

    var originLat = Double.NaN
        private set
    var originLon = Double.NaN
        private set
    var originAlt = 0.0
        private set

    val hasOrigin: Boolean get() = !originLat.isNaN()

    /** Exact ellipsoidal ENU metres relative to the registration origin (set by the first fix). */
    fun toEnu(lat: Double, lon: Double, alt: Double?): DoubleArray =
        Geodesy.enu(originLat, originLon, originAlt, lat, lon, alt ?: originAlt)

    /** Geodetic (lat, lon, h) of an ENU offset from the origin. */
    fun toLatLon(e: Double, n: Double, u: Double = 0.0): DoubleArray = Geodesy.fromEnu(originLat, originLon, originAlt, e, n, u)

    fun addFix(arX: Double, arY: Double, arZ: Double, lat: Double, lon: Double, alt: Double?, accuracyM: Double, timeMs: Long) {
        if (!hasOrigin) {
            originLat = lat
            originLon = lon
            originAlt = alt ?: 0.0
        }
        val (e, n) = toEnu(lat, lon, alt).let { it[0] to it[1] }
        val last = pairs.lastOrNull()
        // skip near-duplicates while standing still; they add correlated GNSS error, not information
        if (last != null && timeMs - last.timeMs < 2000 && hypot(arX - last.ax, -arZ - last.ay) < 0.5) return
        pairs.addLast(Pair(arX, -arZ, arY, e, n, alt, max(accuracyM, 2.0), timeMs))
        while (pairs.size > maxPairs || (pairs.isNotEmpty() && timeMs - pairs.first().timeMs > windowMs)) pairs.removeFirst()
    }

    /** cameraBearingArDeg: bearing of the camera forward in the a-frame; headingTrueDeg: compass. */
    fun addCompass(cameraBearingArDeg: Double, headingTrueDeg: Double) {
        val theta = Math.toRadians(cameraBearingArDeg - headingTrueDeg)
        compassSin += sin(theta)
        compassCos += cos(theta)
        compassCount++
    }

    fun solve(): Solution? {
        if (pairs.isEmpty()) return null
        var sw = 0.0
        var aX = 0.0; var aY = 0.0; var qE = 0.0; var qN = 0.0
        for (p in pairs) {
            val w = 1.0 / (p.sigma * p.sigma)
            sw += w; aX += w * p.ax; aY += w * p.ay; qE += w * p.e; qN += w * p.n
        }
        aX /= sw; aY /= sw; qE /= sw; qN /= sw

        var cross = 0.0
        var dot = 0.0
        var info = 0.0 // Fisher information for θ ≈ Σ |a - ā|² / σ²
        for (p in pairs) {
            val w = 1.0 / (p.sigma * p.sigma)
            val dx = p.ax - aX; val dy = p.ay - aY
            val de = p.e - qE; val dn = p.n - qN
            cross += w * (dn * dx - de * dy)
            dot += w * (de * dx + dn * dy)
            info += w * (dx * dx + dy * dy)
        }
        val thetaTrack = atan2(cross, dot)
        val varTrack = if (info > 1e-9) 1.0 / info else Double.POSITIVE_INFINITY

        val theta: Double
        val varTheta: Double
        if (compassCount > 0) {
            val thetaCompass = atan2(compassSin, compassCos)
            // magnetometer errors are correlated, so averaging many samples does not shrink them below a floor
            val sigmaC = Math.toRadians(max(minCompassSigmaDeg, compassSigmaDeg / sqrt(compassCount.toDouble())))
            val varCompass = sigmaC * sigmaC
            if (varTrack.isInfinite()) {
                theta = thetaCompass; varTheta = varCompass
            } else {
                val wT = 1 / varTrack; val wC = 1 / varCompass
                theta = atan2(wT * sin(thetaTrack) + wC * sin(thetaCompass), wT * cos(thetaTrack) + wC * cos(thetaCompass))
                varTheta = 1 / (wT + wC)
            }
        } else if (varTrack.isFinite()) {
            theta = thetaTrack; varTheta = varTrack
        } else {
            return null
        }

        val c = cos(theta); val s = sin(theta)
        val tE = qE - (c * aX - s * aY)
        val tN = qN - (s * aX + c * aY)

        var upW = 0.0; var up = 0.0
        for (p in pairs) p.alt?.let { alt ->
            val w = 1.0 / (p.sigma * p.sigma * 4) // GNSS altitude is ~2x worse than horizontal
            up += w * ((alt - originAlt) - p.arY); upW += w
        }
        val sigmaTheta = sqrt(varTheta)
        // GNSS errors are strongly correlated in time (multipath, especially indoors), so fixes taken
        // standing still are not independent. Count roughly independent samples as distinct 8 m cells
        // walked through plus one per five minutes, and never claim better than that.
        val cells = pairs.map { Math.floorDiv(it.ax.toLong(), 8L) to Math.floorDiv(it.ay.toLong(), 8L) }.toSet().size
        val minutes = (pairs.last().timeMs - pairs.first().timeMs) / 300_000.0
        val nEff = max(1.0, cells + minutes)
        val medianSigma = pairs.map { it.sigma }.sorted()[pairs.size / 2]
        val extent = sqrt(info / sw)
        val sigmaPos = sqrt((medianSigma * medianSigma) / nEff + (sigmaTheta * extent).let { it * it })
        return Solution(theta, tE, tN, if (upW > 0) up / upW else 0.0, Math.toDegrees(sigmaTheta), sigmaPos, pairs.size)
    }

    companion object {
        /** ENU (relative to origin) -> AR world (x, y, z) under a solution. */
        fun enuToAr(sol: Solution, e: Double, n: Double, u: Double): DoubleArray {
            val c = cos(sol.thetaRad); val s = sin(sol.thetaRad)
            val de = e - sol.tE; val dn = n - sol.tN
            val ax = c * de + s * dn // R^T
            val ay = -s * de + c * dn
            return doubleArrayOf(ax, u - sol.upOffset, -ay)
        }

        fun arToEnu(sol: Solution, x: Double, y: Double, z: Double): DoubleArray {
            val c = cos(sol.thetaRad); val s = sin(sol.thetaRad)
            val ax = x; val ay = -z
            return doubleArrayOf(c * ax - s * ay + sol.tE, s * ax + c * ay + sol.tN, y + sol.upOffset)
        }

        /** Bearing (deg, clockwise from the a-frame's +y) of an AR-frame forward vector (fx, fz). */
        fun bearingAr(fx: Double, fz: Double): Double = (Math.toDegrees(atan2(fx, -fz)) + 360) % 360

        /** Rate-limit a published solution toward a new one so updates never jump on screen. */
        fun approach(current: Solution?, target: Solution, dtS: Double, maxDegPerS: Double = 2.0, maxMPerS: Double = 0.5): Solution {
            if (current == null) return target
            var dTheta = target.thetaRad - current.thetaRad
            while (dTheta > PI) dTheta -= 2 * PI
            while (dTheta < -PI) dTheta += 2 * PI
            val maxT = Math.toRadians(maxDegPerS) * dtS
            val theta = current.thetaRad + dTheta.coerceIn(-maxT, maxT)
            val dE = target.tE - current.tE; val dN = target.tN - current.tN
            val d = hypot(dE, dN)
            val k = if (d > 1e-9) min(1.0, maxMPerS * dtS / d) else 1.0
            val dUp = (target.upOffset - current.upOffset).coerceIn(-maxMPerS * dtS, maxMPerS * dtS)
            return target.copy(thetaRad = theta, tE = current.tE + k * dE, tN = current.tN + k * dN, upOffset = current.upOffset + dUp)
        }
    }
}
