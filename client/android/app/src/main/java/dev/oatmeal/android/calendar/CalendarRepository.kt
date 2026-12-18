package dev.oatmeal.android.calendar

import android.Manifest
import android.content.ContentUris
import android.content.Context
import android.content.pm.PackageManager
import android.database.ContentObserver
import android.os.Handler
import android.os.Looper
import android.provider.CalendarContract
import androidx.core.content.ContextCompat
import androidx.core.content.edit
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.withContext
import java.time.Instant
import java.time.LocalDate
import java.time.ZoneId
import java.time.ZonedDateTime

data class UpcomingEvent(
    val id: Long,
    val title: String,
    val start: ZonedDateTime,
    val end: ZonedDateTime,
    val attendees: List<String>,
)

enum class CalendarAccess { Granted, NotAsked, Denied }

/** A display name for an attendee: their name, or the part of the address before the @. */
fun attendeeName(name: String?, email: String?): String? {
    val n = name?.trim().orEmpty()
    if (n.isNotEmpty() && '@' !in n) return n
    val e = email?.trim().orEmpty()
    return e.substringBefore('@').takeIf { it.isNotEmpty() }
}

/** Timed events that haven't ended yet, soonest first, at most [limit]. */
fun upcoming(events: List<Pair<UpcomingEvent, Boolean>>, now: ZonedDateTime, limit: Int = 8): List<UpcomingEvent> =
    events.filter { (e, allDay) -> !allDay && e.end.isAfter(now) }
        .map { it.first }
        .sortedBy { it.start }
        .take(limit)

/** Today's and tomorrow's meetings from the device calendar, for "Coming up". */
class CalendarRepository(private val context: Context) {
    private val prefs = context.getSharedPreferences("oatmeal", Context.MODE_PRIVATE)
    private val _events = MutableStateFlow<List<UpcomingEvent>>(emptyList())
    val events: StateFlow<List<UpcomingEvent>> = _events.asStateFlow()
    private val _access = MutableStateFlow(access())
    val accessState: StateFlow<CalendarAccess> = _access.asStateFlow()
    private var observing = false

    fun access(): CalendarAccess = when {
        ContextCompat.checkSelfPermission(context, Manifest.permission.READ_CALENDAR) == PackageManager.PERMISSION_GRANTED -> CalendarAccess.Granted
        prefs.getBoolean(KEY_ASKED, false) -> CalendarAccess.Denied
        else -> CalendarAccess.NotAsked
    }

    fun markAsked() {
        prefs.edit { putBoolean(KEY_ASKED, true) }
        _access.value = access()
    }

    suspend fun reload() {
        _access.value = access()
        if (_access.value != CalendarAccess.Granted) {
            _events.value = emptyList()
            return
        }
        observe()
        _events.value = withContext(Dispatchers.IO) { runCatching { query() }.getOrDefault(emptyList()) }
    }

    private fun observe() {
        if (observing) return
        observing = true
        context.contentResolver.registerContentObserver(
            CalendarContract.Events.CONTENT_URI,
            true,
            object : ContentObserver(Handler(Looper.getMainLooper())) {
                override fun onChange(selfChange: Boolean) {
                    Thread { runCatching { query() }.onSuccess { _events.value = it } }.start()
                }
            },
        )
    }

    private fun query(): List<UpcomingEvent> {
        val zone = ZoneId.systemDefault()
        val now = ZonedDateTime.now(zone)
        val from = now.minusHours(1).toInstant().toEpochMilli()
        val until = LocalDate.now(zone).plusDays(2).atStartOfDay(zone).toInstant().toEpochMilli()
        val uri = CalendarContract.Instances.CONTENT_URI.buildUpon().also {
            ContentUris.appendId(it, from)
            ContentUris.appendId(it, until)
        }.build()
        val projection = arrayOf(
            CalendarContract.Instances.EVENT_ID,
            CalendarContract.Instances.TITLE,
            CalendarContract.Instances.BEGIN,
            CalendarContract.Instances.END,
            CalendarContract.Instances.ALL_DAY,
            CalendarContract.Instances.OWNER_ACCOUNT,
        )
        val rows = ArrayList<Pair<UpcomingEvent, Boolean>>()
        context.contentResolver.query(uri, projection, null, null, "${CalendarContract.Instances.BEGIN} ASC")?.use { c ->
            while (c.moveToNext()) {
                val id = c.getLong(0)
                val event = UpcomingEvent(
                    id = id,
                    title = c.getString(1)?.takeIf { it.isNotBlank() } ?: "Meeting",
                    start = Instant.ofEpochMilli(c.getLong(2)).atZone(zone),
                    end = Instant.ofEpochMilli(c.getLong(3)).atZone(zone),
                    attendees = emptyList(),
                )
                rows += event.copy(attendees = attendees(id, c.getString(5))) to (c.getInt(4) == 1)
            }
        }
        return upcoming(rows, now)
    }

    private fun attendees(eventId: Long, owner: String?): List<String> {
        val out = ArrayList<String>()
        context.contentResolver.query(
            CalendarContract.Attendees.CONTENT_URI,
            arrayOf(CalendarContract.Attendees.ATTENDEE_NAME, CalendarContract.Attendees.ATTENDEE_EMAIL),
            "${CalendarContract.Attendees.EVENT_ID} = ?",
            arrayOf(eventId.toString()),
            null,
        )?.use { c ->
            while (c.moveToNext()) {
                val email = c.getString(1)
                if (owner != null && email != null && email.equals(owner, ignoreCase = true)) continue
                attendeeName(c.getString(0), email)?.let { if (it !in out) out += it }
            }
        }
        return out
    }

    private companion object {
        const val KEY_ASKED = "calendar_asked"
    }
}
