package io.ascend.app.geo

import kotlin.math.atan2
import kotlin.math.cos
import kotlin.math.hypot
import kotlin.math.sin
import kotlin.math.sqrt

/**
 * Exact local East-North-Up frames on the WGS84 ellipsoid (GRS80, used by SIRGAS 2000, differs
 * by < 0.1 mm), via Earth-centred Earth-fixed coordinates. AR needs ENU with *true* north;
 * map grids such as UTM have a scale factor and a grid-convergence angle (up to ~3° at a zone
 * edge), so they are for storage/exchange, not for the camera frame.
 */
object Geodesy {
    private const val A = 6_378_137.0
    private const val F = 1 / 298.257223563
    private const val E2 = F * (2 - F)

    fun toEcef(latDeg: Double, lonDeg: Double, h: Double): DoubleArray {
        val lat = Math.toRadians(latDeg); val lon = Math.toRadians(lonDeg)
        val n = A / sqrt(1 - E2 * sin(lat) * sin(lat))
        return doubleArrayOf((n + h) * cos(lat) * cos(lon), (n + h) * cos(lat) * sin(lon), (n * (1 - E2) + h) * sin(lat))
    }

    /** Bowring-style iteration; converges to < 1e-9 rad in a few steps for terrestrial heights. */
    fun fromEcef(x: Double, y: Double, z: Double): DoubleArray {
        val lon = atan2(y, x)
        val p = hypot(x, y)
        var lat = atan2(z, p * (1 - E2))
        var h = 0.0
        repeat(6) {
            val n = A / sqrt(1 - E2 * sin(lat) * sin(lat))
            h = p / cos(lat) - n
            lat = atan2(z, p * (1 - E2 * n / (n + h)))
        }
        return doubleArrayOf(Math.toDegrees(lat), Math.toDegrees(lon), h)
    }

    /** ENU (metres) of a point relative to an origin. */
    fun enu(lat0: Double, lon0: Double, h0: Double, lat: Double, lon: Double, h: Double): DoubleArray {
        val o = toEcef(lat0, lon0, h0); val p = toEcef(lat, lon, h)
        val dx = p[0] - o[0]; val dy = p[1] - o[1]; val dz = p[2] - o[2]
        val phi = Math.toRadians(lat0); val lam = Math.toRadians(lon0)
        val e = -sin(lam) * dx + cos(lam) * dy
        val n = -sin(phi) * cos(lam) * dx - sin(phi) * sin(lam) * dy + cos(phi) * dz
        val u = cos(phi) * cos(lam) * dx + cos(phi) * sin(lam) * dy + sin(phi) * dz
        return doubleArrayOf(e, n, u)
    }

    /** Inverse of [enu]: geodetic (lat, lon, h) of an ENU offset from the origin. */
    fun fromEnu(lat0: Double, lon0: Double, h0: Double, e: Double, n: Double, u: Double): DoubleArray {
        val o = toEcef(lat0, lon0, h0)
        val phi = Math.toRadians(lat0); val lam = Math.toRadians(lon0)
        val dx = -sin(lam) * e - sin(phi) * cos(lam) * n + cos(phi) * cos(lam) * u
        val dy = cos(lam) * e - sin(phi) * sin(lam) * n + cos(phi) * sin(lam) * u
        val dz = cos(phi) * n + sin(phi) * u
        return fromEcef(o[0] + dx, o[1] + dy, o[2] + dz)
    }

    /** Metres per degree of latitude / longitude at a latitude (meridional and prime-vertical radii). */
    fun metresPerDegree(latDeg: Double): DoubleArray {
        val lat = Math.toRadians(latDeg)
        val w = sqrt(1 - E2 * sin(lat) * sin(lat))
        val m = A * (1 - E2) / (w * w * w)
        val n = A / w
        return doubleArrayOf(Math.toRadians(1.0) * m, Math.toRadians(1.0) * n * cos(lat))
    }
}
