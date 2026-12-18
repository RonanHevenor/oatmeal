package dev.oatmeal.android

import dev.oatmeal.android.logic.PauseClock
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

class PauseClockTest {
    @Test fun runsWithoutPauses() {
        val c = PauseClock(startedAt = 1_000)
        assertEquals(0, c.elapsedMillis(1_000))
        assertEquals(5_000, c.elapsedMillis(6_000))
        assertFalse(c.isPaused)
    }

    @Test fun pausedTimeDoesNotCount() {
        var c = PauseClock(startedAt = 0)
        c = c.pause(10_000)
        assertTrue(c.isPaused)
        assertEquals(10_000, c.elapsedMillis(10_000))
        assertEquals(10_000, c.elapsedMillis(25_000)) // frozen while paused
        c = c.resume(25_000)
        assertFalse(c.isPaused)
        assertEquals(15_000, c.pausedTotal)
        assertEquals(12_000, c.elapsedMillis(27_000))
    }

    @Test fun severalPausesAddUp() {
        var c = PauseClock(startedAt = 0)
        c = c.pause(1_000).resume(3_000) // 2 s
        c = c.pause(5_000).resume(10_000) // 5 s
        assertEquals(13_000, c.elapsedMillis(20_000))
    }

    @Test fun doublePauseAndResumeAreNoOps() {
        val c = PauseClock(startedAt = 0).pause(1_000)
        assertEquals(c, c.pause(2_000))
        val r = c.resume(4_000)
        assertEquals(r, r.resume(9_000))
        assertEquals(3_000, r.pausedTotal)
    }

    @Test fun neverNegative() {
        assertEquals(0, PauseClock(startedAt = 5_000).elapsedMillis(1_000))
    }
}
