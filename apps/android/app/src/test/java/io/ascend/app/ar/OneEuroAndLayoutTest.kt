package io.ascend.app.ar

import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test
import kotlin.random.Random

class OneEuroAndLayoutTest {
    @Test
    fun oneEuroSuppressesJitterOnStillTarget() {
        val f = OneEuroFilter()
        val rng = Random(1)
        var sq = 0.0
        var n = 0
        for (i in 0 until 300) {
            val out = f.filter(500.0 + rng.nextDouble(-6.0, 6.0), i / 60.0)
            if (i > 60) { sq += (out - 500.0) * (out - 500.0); n++ }
        }
        val rms = kotlin.math.sqrt(sq / n)
        // raw uniform ±6 px noise has RMS 3.46 px
        assertTrue("rms $rms px", rms < 1.2)
    }

    @Test
    fun oneEuroFollowsFastMoves() {
        val f = OneEuroFilter()
        var out = 0.0
        for (i in 0 until 30) out = f.filter(i * 20.0, i / 60.0) // 1200 px/s pan
        assertTrue("lag ${580 - out}", 580 - out < 60)
    }

    @Test
    fun overlappingLabelsGetStackedAndKeepTheirSlots() {
        val layout = LabelLayout()
        val reqs = listOf(
            LabelLayout.Request("near", 500f, 1000f, 300f, 80f, priority = 10.0),
            LabelLayout.Request("far", 520f, 1005f, 300f, 80f, priority = 50.0),
        )
        val first = layout.layout(reqs, 1080f, 2200f)
        assertEquals(0, first["near"]!!.slot)
        assertTrue(first["far"]!!.slot >= 1)
        val a = first["near"]!!; val b = first["far"]!!
        assertTrue("cards overlap", b.top + b.height <= a.top || a.top + a.height <= b.top)
        // small motion: same slots, no hopping
        val second = layout.layout(reqs.map { it.copy(anchorX = it.anchorX + 4f, anchorY = it.anchorY + 3f) }, 1080f, 2200f)
        assertEquals(first["far"]!!.slot, second["far"]!!.slot)
    }
}
