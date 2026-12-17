package io.ascend.app.geo

import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test
import kotlin.math.abs
import kotlin.random.Random

class PositionKalmanFilterTest {
    private val lat0 = -23.66
    private val lon0 = -46.53
    private val mPerDegLon = PositionKalmanFilter.METRES_PER_DEG_LAT * kotlin.math.cos(Math.toRadians(lat0))

    @Test
    fun stationaryNoisyFixesConvergeBelowRawNoise() {
        val rng = Random(7)
        val filter = PositionKalmanFilter()
        var estimate: PositionKalmanFilter.Estimate? = null
        repeat(60) { i ->
            val noiseE = rng.nextDouble(-8.0, 8.0)
            val noiseN = rng.nextDouble(-8.0, 8.0)
            estimate = filter.update(
                lat0 + noiseN / PositionKalmanFilter.METRES_PER_DEG_LAT,
                lon0 + noiseE / mPerDegLon,
                accuracyM = 8.0,
                timeMs = i * 1000L,
            )
        }
        val e = estimate!!
        val errE = (e.lon - lon0) * mPerDegLon
        val errN = (e.lat - lat0) * PositionKalmanFilter.METRES_PER_DEG_LAT
        assertTrue("error ${kotlin.math.hypot(errE, errN)} m", kotlin.math.hypot(errE, errN) < 4.0)
        assertTrue("reported sigma ${e.accuracyM}", e.accuracyM < 8.0)
    }

    @Test
    fun walkingNorthTracksVelocity() {
        val filter = PositionKalmanFilter()
        var estimate: PositionKalmanFilter.Estimate? = null
        repeat(30) { i ->
            val north = 1.4 * i // 1.4 m/s
            estimate = filter.update(lat0 + north / PositionKalmanFilter.METRES_PER_DEG_LAT, lon0, 5.0, i * 1000L)
        }
        assertEquals(1.4, estimate!!.speedMps, 0.2)
    }

    @Test
    fun poorFixBarelyMovesGoodEstimate() {
        val filter = PositionKalmanFilter()
        repeat(20) { i -> filter.update(lat0, lon0, 3.0, i * 1000L) }
        val jumpMetres = 100.0
        val e = filter.update(lat0 + jumpMetres / PositionKalmanFilter.METRES_PER_DEG_LAT, lon0, 60.0, 20_000L)
        val moved = (e.lat - lat0) * PositionKalmanFilter.METRES_PER_DEG_LAT
        assertTrue("moved $moved m on a 60 m fix", abs(moved) < 15.0)
    }
}
