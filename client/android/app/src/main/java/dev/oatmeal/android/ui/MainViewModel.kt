package dev.oatmeal.android.ui

import android.app.Application
import androidx.lifecycle.AndroidViewModel
import androidx.lifecycle.viewModelScope
import dev.oatmeal.android.OatmealApp
import dev.oatmeal.android.calendar.CalendarAccess
import dev.oatmeal.android.calendar.UpcomingEvent
import dev.oatmeal.android.data.ServerSettings
import dev.oatmeal.android.net.AskResult
import dev.oatmeal.android.net.ChatDetail
import dev.oatmeal.android.net.ChatSummary
import dev.oatmeal.android.net.ChatTurn
import dev.oatmeal.android.net.Folder
import dev.oatmeal.android.net.LivePage
import dev.oatmeal.android.net.NoteTemplate
import dev.oatmeal.android.net.Recipe
import dev.oatmeal.android.net.SearchHit
import dev.oatmeal.android.net.TemplateSection
import dev.oatmeal.android.nudge.Nudges
import dev.oatmeal.android.net.OatmealApi
import dev.oatmeal.android.notes.NoteDetail
import dev.oatmeal.android.notes.NoteSummary
import dev.oatmeal.android.record.Draft
import dev.oatmeal.android.record.LiveSession
import dev.oatmeal.android.record.RecorderState
import dev.oatmeal.android.upload.Uploads
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.Job
import kotlinx.coroutines.delay
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.SharingStarted
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.flow.collectLatest
import kotlinx.coroutines.flow.map
import kotlinx.coroutines.flow.stateIn
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext

sealed interface Screen {
    data object Home : Screen
    data object Live : Screen
    data class Note(val id: String) : Screen
    data object Chats : Screen
    data object Templates : Screen

    /** A template to edit, or a new one when [id] is null. */
    data class TemplateEdit(val id: String?) : Screen
}

/** The server connection as last seen. */
data class Connection(
    val host: String,
    val reachable: Boolean = false,
    val checked: Boolean = false,
    val lastCheckedAt: Long? = null,
    val latencyMs: Long? = null,
    val model: String? = null,
    val checking: Boolean = false,
)

/** What an Ask conversation is about. */
sealed interface AskTarget {
    data object All : AskTarget
    data class Note(val id: String) : AskTarget
    data class Live(val id: String) : AskTarget
}

class MainViewModel(application: Application) : AndroidViewModel(application) {
    private val app = application as OatmealApp

    private val _stack = MutableStateFlow<List<Screen>>(listOf(Screen.Home))
    val stack: StateFlow<List<Screen>> = _stack.asStateFlow()

    private val _reachable = MutableStateFlow(false)
    val reachable: StateFlow<Boolean> = _reachable.asStateFlow()

    val settings: StateFlow<ServerSettings> = app.settings.settings
    val session: StateFlow<LiveSession?> = RecorderState.session
    val draft: StateFlow<Draft> = RecorderState.draft

    val notes = app.notes
    val items: StateFlow<List<NoteSummary>> = notes.items
    val details: StateFlow<Map<String, NoteDetail>> = notes.details
    val refreshing: StateFlow<Boolean> = notes.refreshing
    val waiting: StateFlow<List<NoteSummary>> = app.store.items
        .map { list -> list.filterNot { it.isUploaded }.map(NoteSummary::fromPending) }
        .stateIn(viewModelScope, SharingStarted.Eagerly, emptyList())

    /** Notes just ended here, shown until the recorder files them. */
    private val _ended = MutableStateFlow<Map<String, NoteSummary>>(emptyMap())
    val ended: StateFlow<Map<String, NoteSummary>> = _ended.asStateFlow()

    val events: StateFlow<List<UpcomingEvent>> = app.calendar.events
    val calendarAccess: StateFlow<CalendarAccess> = app.calendar.accessState

    private var polling: Job? = null

    val library = app.library
    val templates: StateFlow<List<NoteTemplate>> = library.templates
    val recipes: StateFlow<List<Recipe>> = library.recipes
    val folders: StateFlow<List<Folder>> = library.folders
    val chats: StateFlow<List<ChatSummary>> = library.chats

    private val _connection = MutableStateFlow(Connection(hostOf(app.settings.current())))
    val connection: StateFlow<Connection> = _connection.asStateFlow()
    private var pinging: Job? = null

    private val _folder = MutableStateFlow<String?>(null)
    val folder: StateFlow<String?> = _folder.asStateFlow()

    init {
        viewModelScope.launch {
            app.settings.settings.collectLatest { s ->
                _connection.value = Connection(hostOf(s))
                if (pinging != null) checkNow()
            }
        }
        viewModelScope.launch {
            app.calendar.events.collectLatest { Nudges.schedule(app, it) }
        }
        viewModelScope.launch {
            while (true) {
                delay(RETRY_EVERY_MS)
                Uploads.kick(app)
            }
        }
        if (session.value != null) _stack.value = listOf(Screen.Home, Screen.Live)
    }

    // region Navigation

    fun open(screen: Screen) {
        if (_stack.value.last() == screen) return
        _stack.value = _stack.value + screen
        if (screen is Screen.Note) viewModelScope.launch { notes.load(screen.id) }
    }

    fun back() {
        if (_stack.value.size > 1) _stack.value = _stack.value.dropLast(1)
    }

    private fun replaceTop(screen: Screen) {
        _stack.value = _stack.value.dropLast(1) + screen
    }

    // endregion

    // region Notes

    /** Polls every 6 s while anything is processing, else every 60 s, while the app is in front. */
    fun setVisible(visible: Boolean) {
        pinging?.cancel()
        pinging = if (visible) {
            viewModelScope.launch {
                while (true) {
                    ping()
                    delay(PING_EVERY_MS)
                }
            }
        } else {
            null
        }
        if (visible) viewModelScope.launch { library.refreshAll() }
        polling?.cancel()
        polling = if (!visible) {
            null
        } else {
            viewModelScope.launch {
                app.calendar.reload()
                while (true) {
                    notes.refresh()
                    delay(if (notes.busy) NOTES_BUSY_MS else NOTES_IDLE_MS)
                }
            }
        }
    }

    fun refresh() {
        viewModelScope.launch {
            app.calendar.reload()
            notes.refresh()
            library.refreshAll()
        }
    }

    fun checkNow() {
        viewModelScope.launch { ping() }
    }

    private suspend fun ping() {
        val s = app.settings.current()
        _connection.value = _connection.value.copy(checking = true)
        val h = withContext(Dispatchers.IO) { OatmealApi.health(s) }
        _reachable.value = h.ok
        _connection.value = Connection(
            host = hostOf(s),
            reachable = h.ok,
            checked = true,
            lastCheckedAt = System.currentTimeMillis(),
            latencyMs = h.latencyMs,
            model = h.model ?: _connection.value.model.takeIf { h.ok },
        )
        if (h.ok) Uploads.kick(app)
    }

    fun rename(id: String, title: String) {
        viewModelScope.launch { notes.rename(id, title) }
    }

    fun regenerate(id: String) {
        viewModelScope.launch {
            if (notes.regenerate(id)) {
                setVisible(true)
            }
        }
    }

    fun delete(id: String) {
        viewModelScope.launch {
            if (notes.delete(id)) {
                _stack.value = _stack.value.filterNot { it == Screen.Note(id) }.ifEmpty { listOf(Screen.Home) }
                notes.refresh()
            }
        }
    }

    suspend fun ask(target: AskTarget, question: String, history: List<ChatTurn>, chatId: String?): AskResult? {
        val r = when (target) {
            AskTarget.All -> notes.ask(null, question, history, chatId)
            is AskTarget.Note -> notes.ask(target.id, question, history, chatId)
            is AskTarget.Live -> {
                val d = draft.value
                library.liveAsk(target.id, question, chatId, d.notes, d.title)
            }
        }
        if (r != null) viewModelScope.launch { library.refreshChats() }
        return r
    }

    fun saveNotes(id: String, markdown: String) {
        viewModelScope.launch { notes.saveNotes(id, markdown) }
    }

    fun moveToFolder(id: String, folder: String?) {
        viewModelScope.launch {
            notes.moveToFolder(id, folder)
            library.refreshFolders()
        }
    }

    fun useTemplate(id: String, template: String) {
        viewModelScope.launch {
            if (notes.useTemplate(id, template)) setVisible(true)
        }
    }

    fun selectFolder(id: String?) {
        _folder.value = id
    }

    fun createFolder(name: String) = launch { library.createFolder(name) }

    fun renameFolder(id: String, name: String) = launch { library.renameFolder(id, name) }

    fun deleteFolder(id: String) = launch {
        if (library.deleteFolder(id) && _folder.value == id) _folder.value = null
        notes.refresh()
    }

    fun saveTemplate(id: String?, name: String, sections: List<TemplateSection>) = launch { if (library.saveTemplate(id, name, sections)) back() }

    fun deleteTemplate(id: String) = launch { if (library.deleteTemplate(id)) back() }

    fun saveRecipe(id: String?, label: String, prompt: String) = launch { library.saveRecipe(id, label, prompt) }

    fun deleteRecipe(id: String) = launch { library.deleteRecipe(id) }

    fun deleteChat(id: String) = launch { library.deleteChat(id) }

    suspend fun chat(id: String): ChatDetail? = library.chat(id)

    suspend fun chatsFor(noteId: String): List<ChatSummary> = library.chatsFor(noteId)

    suspend fun search(q: String): List<SearchHit>? = library.search(q)

    suspend fun live(id: String, since: Int): LivePage? = library.live(id, since)

    private fun launch(f: suspend () -> Unit) {
        viewModelScope.launch { f() }
    }

    // endregion

    // region Recording

    /** Call only with the mic permission granted. */
    fun startNote(title: String = "", attendees: List<String> = emptyList()) {
        RecorderState.start(app, title, attendees)
        open(Screen.Live)
    }

    /** From a meeting notification: starts its note unless one is already recording. */
    fun startFromNudge(key: Int, title: String, attendees: List<String>) {
        Nudges.dismiss(app, key)
        if (session.value != null) open(Screen.Live) else startNote(title, attendees)
    }

    fun togglePause() = RecorderState.togglePause(app)

    fun updateDraft(f: (Draft) -> Draft) = RecorderState.updateDraft(f)

    fun endNote() {
        val e = RecorderState.stop(app)
        if (e == null || (e.durationSec < 1 && e.draft.notes.isEmpty())) {
            back()
            return
        }
        _ended.value = _ended.value + (
            e.id to NoteSummary(
                e.id,
                e.draft.title.ifEmpty { null },
                NoteSummary.PENDING,
                e.startedAt,
                e.durationSec,
                android.os.Build.MODEL,
                e.draft.attendees,
                e.draft.notes.ifEmpty { null },
                template = e.draft.template,
            )
            )
        replaceTop(Screen.Note(e.id))
    }

    // endregion

    // region Calendar and settings

    fun calendarAsked() {
        app.calendar.markAsked()
        viewModelScope.launch { app.calendar.reload() }
    }

    fun saveSettings(s: ServerSettings) {
        app.settings.save(s)
        Uploads.kick(app)
        refresh()
    }

    // endregion

    private companion object {
        fun hostOf(s: ServerSettings): String = OatmealApi.baseUrl(s.url)?.host ?: s.url.ifBlank { "No server" }

        const val PING_EVERY_MS = 10_000L
        const val RETRY_EVERY_MS = 60_000L
        const val NOTES_BUSY_MS = 6_000L
        const val NOTES_IDLE_MS = 60_000L
    }
}
