package io.ascend.app.ar

import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test
import kotlin.math.cos
import kotlin.math.sin
import kotlin.random.Random

class GeoRegistrationTest {
    private val lat0 = -23.66
    private val lon0 = -46.53
    private val mLon = 111_320.0 * cos(Math.toRadians(lat0))

    /** Simulate walking an L-shaped path; AR frame yawed by trueTheta and offset from ENU. */
    private fun simulate(trueThetaDeg: Double, gnssNoise: Double, compassBiasDeg: Double?): GeoRegistration.Solution {
        val rng = Random(42)
        val reg = GeoRegistration()
        val th = Math.toRadians(trueThetaDeg)
        val t = doubleArrayOf(12.0, -7.0)
        var time = 0L
        val path = (0..40).map { it * 1.0 to 0.0 } + (1..30).map { 40.0 to it * 1.0 }
        for ((ax, ay) in path) {
            val e = cos(th) * ax - sin(th) * ay + t[0]
            val n = sin(th) * ax + cos(th) * ay + t[1]
            val noisyE = e + rng.nextDouble(-gnssNoise, gnssNoise)
            val noisyN = n + rng.nextDouble(-gnssNoise, gnssNoise)
            // the first fix defines the origin; express truth relative to the same origin later
            reg.addFix(ax, 1.5, -ay, lat0 + noisyN / 111_320.0, lon0 + noisyE / mLon, 760.0, gnssNoise, time)
            compassBiasDeg?.let { bias ->
                // camera faces along +ay (bearing 0 in the a-frame) => true heading = -θ + bias
                reg.addCompass(0.0, -trueThetaDeg + bias)
            }
            time += 2500
        }
        return reg.solve()!!
    }

    @Test
    fun trajectoryRecoversYawDespiteBiasedCompass() {
        val sol = simulate(trueThetaDeg = 37.0, gnssNoise = 4.0, compassBiasDeg = 25.0)
        assertEquals(37.0, Math.toDegrees(sol.thetaRad), 3.0)
        assertTrue("sigma ${sol.sigmaThetaDeg}", sol.sigmaThetaDeg < 4.0)
    }

    @Test
    fun compassAloneWhenStandingStill() {
        val reg = GeoRegistration()
        reg.addFix(0.0, 1.5, 0.0, lat0, lon0, 760.0, 5.0, 0)
        repeat(10) { reg.addCompass(90.0, 60.0) }
        val sol = reg.solve()!!
        assertEquals(30.0, Math.toDegrees(sol.thetaRad), 0.5)
        assertTrue(sol.sigmaThetaDeg >= 8.0)
    }

    @Test
    fun standingStillDoesNotClaimPrecision() {
        val reg = GeoRegistration()
        repeat(120) { i -> reg.addFix(0.01 * (i % 3), 1.5, 0.0, lat0, lon0, 760.0, 10.0, i * 3000L) }
        repeat(5) { reg.addCompass(0.0, 0.0) }
        val sol = reg.solve()!!
        assertTrue("sigmaPos ${sol.sigmaPosM}", sol.sigmaPosM > 4.0)
    }

    @Test
    fun roundTripArEnu() {
        val sol = GeoRegistration.Solution(0.6, 5.0, -3.0, 10.0, 1.0, 1.0, 10)
        val ar = GeoRegistration.enuToAr(sol, 20.0, 15.0, 12.0)
        val back = GeoRegistration.arToEnu(sol, ar[0], ar[1], ar[2])
        assertEquals(20.0, back[0], 1e-9)
        assertEquals(15.0, back[1], 1e-9)
        assertEquals(12.0, back[2], 1e-9)
    }

    @Test
    fun approachIsRateLimited() {
        val a = GeoRegistration.Solution(0.0, 0.0, 0.0, 0.0, 1.0, 1.0, 10)
        val b = a.copy(thetaRad = Math.toRadians(30.0), tE = 10.0)
        val c = GeoRegistration.approach(a, b, dtS = 1.0)
        assertEquals(2.0, Math.toDegrees(c.thetaRad), 1e-9)
        assertEquals(0.5, c.tE, 1e-9)
    }
}
