package io.ascend.app.geo

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

class ArProjectionTest {
    // Phone upright in portrait, back camera facing magnetic north:
    // device X = east, device Y = up, device Z = south.
    private val facingNorth = floatArrayOf(1f, 0f, 0f, 0f, 0f, -1f, 0f, 1f, 0f)

    @Test
    fun pointStraightAheadLandsAtCentre() {
        val p = ArProjection.project(doubleArrayOf(0.0, 10.0, 0.0), facingNorth, 0f, 1000f, 540f, 1200f)
        assertTrue(p.inFront)
        assertEquals(540f, p.x, 0.01f)
        assertEquals(1200f, p.y, 0.01f)
    }

    @Test
    fun pointToTheRightAndAboveProjectsRightAndUp() {
        val p = ArProjection.project(doubleArrayOf(1.0, 10.0, 1.0), facingNorth, 0f, 1000f, 540f, 1200f)
        assertEquals(640f, p.x, 0.01f) // 1000 * 1/10
        assertEquals(1100f, p.y, 0.01f)
    }

    @Test
    fun pointBehindIsFlagged() {
        val p = ArProjection.project(doubleArrayOf(0.0, -10.0, 0.0), facingNorth, 0f, 1000f, 540f, 1200f)
        assertFalse(p.inFront)
    }

    @Test
    fun declinationRotatesTrueNorthIntoMagneticFrame() {
        // 10 deg east declination: something due true-north appears 10 deg left of magnetic north
        val p = ArProjection.project(doubleArrayOf(0.0, 10.0, 0.0), facingNorth, 10f, 1000f, 540f, 1200f)
        assertTrue(p.x < 540f)
        assertEquals(540f - 1000f * Math.tan(Math.toRadians(10.0)).toFloat(), p.x, 0.5f)
    }

    @Test
    fun enuOffsets() {
        val v = ArProjection.enu(-23.66, -46.53, 760.0, -23.66 + 0.001, -46.53, 765.0)
        assertEquals(0.0, v[0], 1e-6)
        assertEquals(110.75, v[1], 0.05) // WGS84 meridional arc at 23.66 S
        assertEquals(5.0, v[2], 0.01)
    }
}
