package dev.oatmeal.android.nudge

import android.app.AlarmManager
import android.app.Notification
import android.app.NotificationManager
import android.app.PendingIntent
import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import android.os.Build
import androidx.core.content.edit
import dev.oatmeal.android.MainActivity
import dev.oatmeal.android.OatmealApp
import dev.oatmeal.android.R
import dev.oatmeal.android.calendar.UpcomingEvent
import java.time.Duration
import java.time.ZonedDateTime

/** A meeting to nudge about: when, and what the note should start with. */
data class Nudge(val key: Int, val atMillis: Long, val title: String, val attendees: List<String>)

/** Upcoming events that start within [window] from [now], one nudge each at its start. */
fun nudgesFor(events: List<UpcomingEvent>, now: ZonedDateTime, window: Duration = Duration.ofHours(48)): List<Nudge> =
    events.filter { it.start.isAfter(now) && it.start.isBefore(now.plus(window)) }
        .map { e -> Nudge((e.id.toString() + "@" + e.start.toEpochSecond()).hashCode(), e.start.toInstant().toEpochMilli(), e.title, e.attendees) }

/** Notifications at the start of each upcoming meeting, with a "Start notes" action. */
object Nudges {
    const val ACTION_START_NOTE = "dev.oatmeal.android.START_NOTE"
    const val EXTRA_TITLE = "title"
    const val EXTRA_ATTENDEES = "attendees"
    const val EXTRA_KEY = "key"
    private const val PREF_KEYS = "nudge_keys"

    fun schedule(context: Context, events: List<UpcomingEvent>) {
        val alarms = context.getSystemService(AlarmManager::class.java)
        val prefs = context.getSharedPreferences("oatmeal", Context.MODE_PRIVATE)
        val wanted = nudgesFor(events, ZonedDateTime.now())
        val keep = wanted.map { it.key }.toSet()
        for (old in prefs.getStringSet(PREF_KEYS, emptySet()).orEmpty().mapNotNull { it.toIntOrNull() }) {
            if (old !in keep) alarms.cancel(alarmIntent(context, Nudge(old, 0, "", emptyList())))
        }
        for (n in wanted) {
            val pi = alarmIntent(context, n)
            val exact = Build.VERSION.SDK_INT < Build.VERSION_CODES.S || alarms.canScheduleExactAlarms()
            if (exact) {
                alarms.setExactAndAllowWhileIdle(AlarmManager.RTC_WAKEUP, n.atMillis, pi)
            } else {
                alarms.setAndAllowWhileIdle(AlarmManager.RTC_WAKEUP, n.atMillis, pi)
            }
        }
        prefs.edit { putStringSet(PREF_KEYS, keep.map { it.toString() }.toSet()) }
    }

    private fun alarmIntent(context: Context, n: Nudge): PendingIntent = PendingIntent.getBroadcast(
        context,
        n.key,
        Intent(context, NudgeReceiver::class.java)
            .putExtra(EXTRA_KEY, n.key)
            .putExtra(EXTRA_TITLE, n.title)
            .putExtra(EXTRA_ATTENDEES, n.attendees.toTypedArray()),
        PendingIntent.FLAG_IMMUTABLE or PendingIntent.FLAG_UPDATE_CURRENT,
    )

    /** Opens the app and starts a note for the meeting. */
    fun startIntent(context: Context, key: Int, title: String, attendees: Array<String>): PendingIntent = PendingIntent.getActivity(
        context,
        key,
        Intent(context, MainActivity::class.java)
            .setAction(ACTION_START_NOTE)
            .addFlags(Intent.FLAG_ACTIVITY_SINGLE_TOP or Intent.FLAG_ACTIVITY_CLEAR_TOP)
            .putExtra(EXTRA_KEY, key)
            .putExtra(EXTRA_TITLE, title)
            .putExtra(EXTRA_ATTENDEES, attendees),
        PendingIntent.FLAG_IMMUTABLE or PendingIntent.FLAG_UPDATE_CURRENT,
    )

    fun post(context: Context, key: Int, title: String, attendees: Array<String>) {
        val nm = context.getSystemService(NotificationManager::class.java)
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.TIRAMISU && !nm.areNotificationsEnabled()) return
        val start = startIntent(context, key, title, attendees)
        val n = Notification.Builder(context, OatmealApp.CHANNEL_MEETINGS)
            .setSmallIcon(R.drawable.ic_stat_recording)
            .setColor(0xFFE24FD4.toInt())
            .setContentTitle(title)
            .setContentText(context.getString(R.string.nudge_starting_now))
            .setCategory(Notification.CATEGORY_EVENT)
            .setAutoCancel(true)
            .setContentIntent(start)
            .addAction(Notification.Action.Builder(null, context.getString(R.string.nudge_start_notes), start).build())
            .build()
        nm.notify(key, n)
    }

    fun dismiss(context: Context, key: Int) {
        context.getSystemService(NotificationManager::class.java).cancel(key)
    }
}

class NudgeReceiver : BroadcastReceiver() {
    override fun onReceive(context: Context, intent: Intent) {
        Nudges.post(
            context,
            intent.getIntExtra(Nudges.EXTRA_KEY, 0),
            intent.getStringExtra(Nudges.EXTRA_TITLE) ?: return,
            intent.getStringArrayExtra(Nudges.EXTRA_ATTENDEES) ?: emptyArray(),
        )
    }
}
