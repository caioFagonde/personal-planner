package io.ascend.app.geo

import kotlin.math.cos
import kotlin.math.sin

/** Pure math for placing world points on the camera preview; unit-tested on the JVM. */
object ArProjection {
    data class ScreenPoint(val x: Float, val y: Float, val inFront: Boolean)

    /** East/north/up offset in metres from one WGS84 point to another (flat earth, < few km). */
    fun enu(fromLat: Double, fromLon: Double, fromAlt: Double, toLat: Double, toLon: Double, toAlt: Double): DoubleArray {
        val north = (toLat - fromLat) * PositionKalmanFilter.METRES_PER_DEG_LAT
        val east = (toLon - fromLon) * PositionKalmanFilter.METRES_PER_DEG_LAT * cos(Math.toRadians(fromLat))
        return doubleArrayOf(east, north, toAlt - fromAlt)
    }

    /**
     * Project a true-north ENU vector onto the screen.
     *
     * @param rotation Android rotation matrix (row-major 3x3, device -> world, world = east,
     *   magnetic north, up) from SensorManager.getRotationMatrixFromVector.
     * @param declinationDeg magnetic declination (east positive) at the user's position.
     * @param focalPx camera focal length in preview pixels.
     */
    fun project(enu: DoubleArray, rotation: FloatArray, declinationDeg: Float, focalPx: Float, cx: Float, cy: Float): ScreenPoint {
        // true-north ENU -> magnetic-north ENU: bearings shrink by the declination
        val d = Math.toRadians(declinationDeg.toDouble())
        val wx = enu[0] * cos(d) - enu[1] * sin(d)
        val wy = enu[0] * sin(d) + enu[1] * cos(d)
        val wz = enu[2]
        // device = R^T * world
        val dx = rotation[0] * wx + rotation[3] * wy + rotation[6] * wz
        val dy = rotation[1] * wx + rotation[4] * wy + rotation[7] * wz
        val dz = rotation[2] * wx + rotation[5] * wy + rotation[8] * wz
        val depth = -dz // back camera looks along device -Z
        if (depth <= 0.1) {
            // behind the camera: report the direction so the UI can draw an edge hint
            return ScreenPoint((cx + dx.toFloat() * 1e4f), (cy - dy.toFloat() * 1e4f), inFront = false)
        }
        return ScreenPoint(
            x = (cx + focalPx * dx / depth).toFloat(),
            y = (cy - focalPx * dy / depth).toFloat(),
            inFront = true,
        )
    }
}
