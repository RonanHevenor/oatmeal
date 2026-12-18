package dev.oatmeal.android

import dev.oatmeal.android.logic.formatElapsed
import org.junit.Assert.assertEquals
import org.junit.Test

class TimeFormatTest {
    @Test fun minutesAndSeconds() {
        assertEquals("00:00", formatElapsed(0))
        assertEquals("00:09", formatElapsed(9))
        assertEquals("01:05", formatElapsed(65))
        assertEquals("59:59", formatElapsed(3599))
    }

    @Test fun hoursDropTheLeadingZero() {
        assertEquals("1:00:00", formatElapsed(3600))
        assertEquals("2:03:04", formatElapsed(2 * 3600 + 3 * 60 + 4))
    }

    @Test fun negativeIsZero() {
        assertEquals("00:00", formatElapsed(-5))
    }
}
