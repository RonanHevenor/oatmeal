package dev.oatmeal.android.logic

import java.time.LocalDate
import java.time.OffsetDateTime
import java.time.ZoneId
import java.time.ZonedDateTime
import java.time.format.DateTimeFormatter
import java.time.temporal.ChronoUnit
import java.util.Locale

object NoteDates {
    private val weekday = DateTimeFormatter.ofPattern("EEEE", Locale.US)
    private val sameYear = DateTimeFormatter.ofPattern("EEE MMM d", Locale.US)
    private val otherYear = DateTimeFormatter.ofPattern("MMM d yyyy", Locale.US)
    private val clock = DateTimeFormatter.ofPattern("h:mm a", Locale.US)
    private val month = DateTimeFormatter.ofPattern("MMM", Locale.US)

    fun parse(s: String, zone: ZoneId = ZoneId.systemDefault()): ZonedDateTime? = try {
        OffsetDateTime.parse(s).atZoneSameInstant(zone)
    } catch (e: Exception) {
        null
    }

    /** `Today`, `Yesterday`, the weekday within a week, `Mon Dec 8` this year, else `Dec 8 2025`. */
    fun dayLabel(day: LocalDate, today: LocalDate): String {
        val days = ChronoUnit.DAYS.between(day, today)
        return when {
            days == 0L -> "Today"
            days == 1L -> "Yesterday"
            days == -1L -> "Tomorrow"
            days in -6..6 -> weekday.format(day)
            day.year == today.year -> sameYear.format(day)
            else -> otherYear.format(day)
        }
    }

    fun time(d: ZonedDateTime): String = clock.format(d)

    /** `Today, 3:43 PM`. */
    fun dayAndTime(d: ZonedDateTime, today: LocalDate): String = "${dayLabel(d.toLocalDate(), today)}, ${time(d)}"

    fun monthShort(d: ZonedDateTime): String = month.format(d).uppercase(Locale.US)

    fun length(seconds: Double): String {
        val m = (seconds / 60).toInt()
        return when {
            m < 1 -> "1 min"
            m < 60 -> "$m min"
            else -> "${m / 60} hr ${m % 60} min"
        }
    }
}

/** `Ana`, `Ana, Ben`, or `Ana +2`. */
fun attendeeText(people: List<String>): String = when (people.size) {
    0 -> ""
    1 -> people[0]
    2 -> "${people[0]}, ${people[1]}"
    else -> "${people[0]} +${people.size - 1}"
}
