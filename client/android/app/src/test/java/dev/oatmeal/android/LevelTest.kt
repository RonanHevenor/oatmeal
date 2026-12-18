package dev.oatmeal.android

import dev.oatmeal.android.logic.LevelSmoother
import dev.oatmeal.android.logic.amplitudeToLevel
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test
import kotlin.math.exp

class LevelTest {
    @Test fun attackIsFasterThanRelease() {
        val s = LevelSmoother(0.060f, 0.300f)
        s.update(1f, 0.060f)
        assertEquals(1f - exp(-1f), s.value, 1e-4f)
        val up = s.value
        s.update(0f, 0.060f)
        val fell = up - s.value
        assertTrue("release should be slower than attack", fell < up * 0.25f)
    }

    @Test fun convergesAndIsFrameRateIndependent() {
        val a = LevelSmoother()
        val b = LevelSmoother()
        repeat(60) { a.update(0.8f, 1f / 60f) }
        repeat(120) { b.update(0.8f, 1f / 120f) }
        assertEquals(a.value, b.value, 1e-3f)
        repeat(600) { a.update(0.8f, 1f / 60f) }
        assertEquals(0.8f, a.value, 1e-3f)
    }

    @Test fun amplitudeMapsToUnitRange() {
        assertEquals(0f, amplitudeToLevel(0), 0f)
        assertEquals(1f, amplitudeToLevel(32767), 1e-4f)
        assertEquals(0.5f, amplitudeToLevel((32767 * 0.0562341).toInt()), 0.01f) // -25 dBFS
        assertEquals(0f, amplitudeToLevel(10), 0f)
    }
}
