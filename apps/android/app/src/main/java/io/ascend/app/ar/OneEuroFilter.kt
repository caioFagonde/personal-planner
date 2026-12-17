package io.ascend.app.ar

import kotlin.math.PI
import kotlin.math.abs

/**
 * One Euro filter (Casiez, Roussel, Vogel, CHI 2012): a low-pass whose cutoff rises with
 * speed, so still labels stop jittering while fast pans still track without lag.
 */
class OneEuroFilter(private val minCutoff: Double = 0.6, private val beta: Double = 0.007, private val dCutoff: Double = 1.0) {
    private var x: Double = Double.NaN
    private var dx = 0.0
    private var lastS = 0.0

    fun filter(value: Double, timeS: Double): Double {
        if (x.isNaN()) {
            x = value; lastS = timeS
            return value
        }
        val dt = (timeS - lastS).coerceAtLeast(1e-3)
        lastS = timeS
        val rawDx = (value - x) / dt
        dx += alpha(dCutoff, dt) * (rawDx - dx)
        val cutoff = minCutoff + beta * abs(dx)
        x += alpha(cutoff, dt) * (value - x)
        return x
    }

    fun reset() { x = Double.NaN }

    private fun alpha(cutoff: Double, dt: Double): Double {
        val tau = 1.0 / (2 * PI * cutoff)
        return 1.0 / (1.0 + tau / dt)
    }
}
