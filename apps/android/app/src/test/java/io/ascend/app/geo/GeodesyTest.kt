package io.ascend.app.geo

import org.junit.Assert.assertEquals
import org.junit.Test

class GeodesyTest {
    @Test
    fun ecefRoundTrip() {
        val p = Geodesy.toEcef(-23.6904, -46.5161, 808.0)
        val back = Geodesy.fromEcef(p[0], p[1], p[2])
        assertEquals(-23.6904, back[0], 1e-9)
        assertEquals(-46.5161, back[1], 1e-9)
        assertEquals(808.0, back[2], 1e-4)
    }

    @Test
    fun enuMatchesKnownMeridianArc() {
        // 0.01 deg of latitude at 23.69 S on WGS84 is 1107.5 m (meridional radius), not 1113.2 m
        val v = Geodesy.enu(-23.6904, -46.5161, 0.0, -23.6804, -46.5161, 0.0)
        assertEquals(0.0, v[0], 1e-6)
        assertEquals(1107.5, v[1], 0.5)
        assertEquals(-0.1, v[2], 0.05) // earth curvature drop over ~1.1 km
    }

    @Test
    fun enuRoundTrip() {
        val g = Geodesy.fromEnu(-23.69, -46.52, 800.0, 312.4, -95.1, 3.0)
        val v = Geodesy.enu(-23.69, -46.52, 800.0, g[0], g[1], g[2])
        assertEquals(312.4, v[0], 1e-6)
        assertEquals(-95.1, v[1], 1e-6)
        assertEquals(3.0, v[2], 1e-6)
    }
}
