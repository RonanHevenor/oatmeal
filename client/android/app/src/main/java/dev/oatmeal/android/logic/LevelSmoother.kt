package dev.oatmeal.android.logic

import kotlin.math.exp
import kotlin.math.log10

/** One-pole envelope follower with separate attack and release time constants. */
class LevelSmoother(private val attackSec: Float = 0.060f, private val releaseSec: Float = 0.300f) {
    var value: Float = 0f
        private set

    fun update(target: Float, dtSec: Float): Float {
        if (dtSec <= 0f) return value
        val tau = if (target > value) attackSec else releaseSec
        val k = 1f - exp(-dtSec / tau)
        value += (target - value) * k
        return value
    }

    fun reset() {
        value = 0f
    }
}

/** Maps a MediaRecorder max amplitude (0..32767) onto 0..1 over a [floorDb]..0 dBFS window. */
fun amplitudeToLevel(amplitude: Int, floorDb: Float = -50f): Float {
    if (amplitude <= 0) return 0f
    val db = 20f * log10(amplitude / 32767f)
    return ((db - floorDb) / -floorDb).coerceIn(0f, 1f)
}
