package dev.oatmeal.android.record

import android.app.Notification
import android.app.PendingIntent
import android.app.Service
import android.content.Context
import android.content.Intent
import android.content.pm.ServiceInfo
import android.os.Build
import android.os.IBinder
import android.os.SystemClock
import dev.oatmeal.android.MainActivity
import dev.oatmeal.android.OatmealApp
import dev.oatmeal.android.R
import dev.oatmeal.android.data.PendingRecording
import dev.oatmeal.android.logic.PauseClock
import dev.oatmeal.android.upload.Uploads
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.cancel
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import java.io.File
import java.time.OffsetDateTime
import java.time.format.DateTimeFormatter
import java.time.temporal.ChronoUnit
import java.util.UUID

/** The note being recorded: what the user typed while it runs. */
data class Draft(val title: String = "", val attendees: List<String> = emptyList(), val notes: String = "", val template: String = "auto")

/** A recording in progress. [clock] runs on elapsedRealtime. */
data class LiveSession(val id: String, val startedAt: String, val clock: PauseClock)

/** What [RecorderState.stop] hands back, so the UI can show the note before it reaches the server. */
data class EndedNote(val id: String, val startedAt: String, val durationSec: Double, val draft: Draft)

/** Process-wide recording state, observed by the UI. */
object RecorderState {
    private val _session = MutableStateFlow<LiveSession?>(null)
    val session: StateFlow<LiveSession?> = _session.asStateFlow()

    private val _draft = MutableStateFlow(Draft())
    val draft: StateFlow<Draft> = _draft.asStateFlow()

    /** Instantaneous input level 0..1, ~30 Hz. */
    private val _level = MutableStateFlow(0f)
    val level: StateFlow<Float> = _level.asStateFlow()

    internal fun setLevel(v: Float) {
        _level.value = v
    }

    internal fun failed(id: String) {
        if (_session.value?.id == id) _session.value = null
        _level.value = 0f
    }

    fun updateDraft(f: (Draft) -> Draft) {
        _draft.value = f(_draft.value)
    }

    /** Starts a new note, or returns the one already recording. */
    fun start(context: Context, title: String = "", attendees: List<String> = emptyList()): String {
        _session.value?.let { return it.id }
        val id = UUID.randomUUID().toString()
        val startedAt = OffsetDateTime.now().truncatedTo(ChronoUnit.MILLIS).format(STARTED_AT)
        _draft.value = Draft(title, attendees, "")
        _session.value = LiveSession(id, startedAt, PauseClock(SystemClock.elapsedRealtime()))
        context.startForegroundService(
            Intent(context, RecorderService::class.java)
                .setAction(RecorderService.ACTION_START)
                .putExtra(RecorderService.EXTRA_ID, id)
                .putExtra(RecorderService.EXTRA_STARTED_AT, startedAt),
        )
        return id
    }

    fun togglePause(context: Context) {
        val s = _session.value ?: return
        val now = SystemClock.elapsedRealtime()
        val paused = !s.clock.isPaused
        _session.value = s.copy(clock = if (paused) s.clock.pause(now) else s.clock.resume(now))
        if (paused) _level.value = 0f
        context.startService(
            Intent(context, RecorderService::class.java).setAction(if (paused) RecorderService.ACTION_PAUSE else RecorderService.ACTION_RESUME),
        )
    }

    /** Ends the note and queues it for upload. */
    fun stop(context: Context): EndedNote? {
        val s = _session.value ?: return null
        val duration = s.clock.elapsedMillis(SystemClock.elapsedRealtime()) / 1000.0
        val d = _draft.value.let { it.copy(title = it.title.trim(), notes = it.notes.trim()) }
        _session.value = null
        _level.value = 0f
        _draft.value = Draft()
        context.startService(
            Intent(context, RecorderService::class.java)
                .setAction(RecorderService.ACTION_STOP)
                .putExtra(RecorderService.EXTRA_DURATION, duration)
                .putExtra(RecorderService.EXTRA_TITLE, d.title)
                .putExtra(RecorderService.EXTRA_ATTENDEES, d.attendees.toTypedArray())
                .putExtra(RecorderService.EXTRA_NOTES, d.notes)
                .putExtra(RecorderService.EXTRA_TEMPLATE, d.template),
        )
        return EndedNote(s.id, s.startedAt, duration, d)
    }

    private val STARTED_AT: DateTimeFormatter = DateTimeFormatter.ofPattern("yyyy-MM-dd'T'HH:mm:ss.SSSXXX")
}

class RecorderService : Service() {
    private val scope = CoroutineScope(SupervisorJob() + Dispatchers.Main.immediate)
    private var capture: AacCapture? = null
    private var chunks: LiveChunks? = null
    private var current: Session? = null

    private class Session(val id: String, val file: File, val startedAt: String)

    override fun onBind(intent: Intent?): IBinder? = null

    override fun onStartCommand(intent: Intent?, flags: Int, startId: Int): Int {
        when (intent?.action) {
            ACTION_START -> begin(intent.getStringExtra(EXTRA_ID), intent.getStringExtra(EXTRA_STARTED_AT))
            ACTION_PAUSE -> capture?.paused = true
            ACTION_RESUME -> capture?.paused = false
            ACTION_STOP -> finish(intent)
            else -> if (current == null) stopSelf()
        }
        return START_NOT_STICKY
    }

    private fun begin(id: String?, startedAt: String?) {
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.R) {
            startForeground(NOTIFICATION_ID, notification(), ServiceInfo.FOREGROUND_SERVICE_TYPE_MICROPHONE)
        } else {
            startForeground(NOTIFICATION_ID, notification())
        }
        if (current != null) return
        if (id == null || startedAt == null) {
            stopForeground(STOP_FOREGROUND_REMOVE)
            stopSelf()
            return
        }
        val app = application as OatmealApp
        val file = File(app.recordingsDir(), "$id.m4a")
        val live = LiveChunks(id, File(app.recordingsDir(), "live/$id"), settings = { app.settings.current() })
        val c = AacCapture(
            full = file,
            segmentDir = File(app.recordingsDir(), "live/$id"),
            onSegment = live::send,
            onLevel = RecorderState::setLevel,
        )
        if (!c.start()) {
            file.delete()
            RecorderState.failed(id)
            stopForeground(STOP_FOREGROUND_REMOVE)
            stopSelf()
            return
        }
        capture = c
        chunks = live
        current = Session(id, file, startedAt)
    }

    private fun finish(intent: Intent? = null) {
        val session = current
        val c = capture
        val live = chunks
        current = null
        capture = null
        chunks = null
        RecorderState.setLevel(0f)
        if (session == null || c == null) {
            stopForeground(STOP_FOREGROUND_REMOVE)
            stopSelf()
            return
        }
        val app = application as OatmealApp
        scope.launch {
            val ok = withContext(Dispatchers.IO) { c.stop() }
            live?.finish()
            val duration = intent?.getDoubleExtra(EXTRA_DURATION, 0.0) ?: 0.0
            val tooShort = intent != null && duration < 1.0 && intent.getStringExtra(EXTRA_NOTES).isNullOrBlank()
            if (ok && !tooShort && session.file.length() > 0) {
                app.store.add(
                    PendingRecording(
                        id = session.id,
                        fileName = session.file.name,
                        startedAt = session.startedAt,
                        durationSec = duration.coerceAtLeast(1.0),
                        device = Build.MODEL,
                        title = intent?.getStringExtra(EXTRA_TITLE)?.takeIf { it.isNotBlank() },
                        attendees = intent?.getStringArrayExtra(EXTRA_ATTENDEES)?.toList() ?: emptyList(),
                        userNotes = intent?.getStringExtra(EXTRA_NOTES)?.takeIf { it.isNotBlank() },
                        template = intent?.getStringExtra(EXTRA_TEMPLATE) ?: "auto",
                        language = app.settings.current().language,
                    ),
                )
                Uploads.kick(app)
            } else {
                session.file.delete()
            }
            stopForeground(STOP_FOREGROUND_REMOVE)
            stopSelf()
        }
    }

    private fun notification(): Notification {
        val open = PendingIntent.getActivity(
            this,
            0,
            Intent(this, MainActivity::class.java).addFlags(Intent.FLAG_ACTIVITY_SINGLE_TOP),
            PendingIntent.FLAG_IMMUTABLE,
        )
        return Notification.Builder(this, OatmealApp.CHANNEL_RECORDING)
            .setSmallIcon(R.drawable.ic_stat_recording)
            .setContentTitle(getString(R.string.notification_recording))
            .setColor(0xFFE24FD4.toInt())
            .setOngoing(true)
            .setUsesChronometer(true)
            .setWhen(System.currentTimeMillis())
            .setContentIntent(open)
            .setCategory(Notification.CATEGORY_SERVICE)
            .apply {
                if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.S) {
                    setForegroundServiceBehavior(Notification.FOREGROUND_SERVICE_IMMEDIATE)
                }
            }
            .build()
    }

    override fun onDestroy() {
        // Killed mid-note: keep what was captured.
        capture?.stop()
        scope.cancel()
        super.onDestroy()
    }

    companion object {
        const val ACTION_START = "dev.oatmeal.android.START"
        const val ACTION_STOP = "dev.oatmeal.android.STOP"
        const val ACTION_PAUSE = "dev.oatmeal.android.PAUSE"
        const val ACTION_RESUME = "dev.oatmeal.android.RESUME"
        const val EXTRA_ID = "id"
        const val EXTRA_STARTED_AT = "started_at"
        const val EXTRA_DURATION = "duration"
        const val EXTRA_TITLE = "title"
        const val EXTRA_ATTENDEES = "attendees"
        const val EXTRA_NOTES = "notes"
        const val EXTRA_TEMPLATE = "template"
        private const val NOTIFICATION_ID = 1
    }
}
