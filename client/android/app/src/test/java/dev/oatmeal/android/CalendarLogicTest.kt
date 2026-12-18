package dev.oatmeal.android

import dev.oatmeal.android.calendar.UpcomingEvent
import dev.oatmeal.android.calendar.attendeeName
import dev.oatmeal.android.calendar.upcoming
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Test
import java.time.ZoneId
import java.time.ZonedDateTime

class CalendarLogicTest {
    @Test fun attendeeNames() {
        assertEquals("Priya Shah", attendeeName("Priya Shah", "priya@x.com"))
        assertEquals("priya", attendeeName("priya@x.com", "priya@x.com"))
        assertEquals("ben", attendeeName("", "ben@x.com"))
        assertNull(attendeeName(null, null))
    }

    @Test fun upcomingDropsAllDayAndEndedAndSorts() {
        val zone = ZoneId.of("America/New_York")
        val now = ZonedDateTime.of(2026, 12, 18, 12, 0, 0, 0, zone)
        fun e(id: Long, startH: Int, endH: Int) = UpcomingEvent(id, "E$id", now.withHour(startH), now.withHour(endH), emptyList())
        val list = listOf(
            e(1, 15, 16) to false,
            e(2, 9, 10) to false, // over
            e(3, 11, 13) to false, // in progress
            e(4, 0, 23) to true, // all day
        )
        assertEquals(listOf(3L, 1L), upcoming(list, now).map { it.id })
        assertEquals(listOf(3L), upcoming(list, now, limit = 1).map { it.id })
    }
}
