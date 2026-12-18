package dev.oatmeal.android.notes

import dev.oatmeal.android.data.PendingRecording
import dev.oatmeal.android.data.ServerSettings
import dev.oatmeal.android.logic.NoteDates
import dev.oatmeal.android.net.ChatTurn
import dev.oatmeal.android.net.AskResult
import dev.oatmeal.android.net.OatmealApi
import dev.oatmeal.android.net.Wire
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.sync.Mutex
import kotlinx.coroutines.sync.withLock
import kotlinx.coroutines.withContext
import okhttp3.OkHttpClient
import okhttp3.Request
import org.json.JSONArray
import org.json.JSONObject
import java.io.File
import java.io.IOException
import java.time.LocalDate
import java.time.ZoneId
import java.time.ZonedDateTime

data class NoteSummary(
    val id: String,
    val title: String?,
    val status: String,
    val startedAt: String,
    val duration: Double,
    val device: String,
    val attendees: List<String> = emptyList(),
    val userNotes: String? = null,
    val folder: String? = null,
    val template: String = "auto",
    val templateUsed: String? = null,
) {
    val isFinished: Boolean get() = status == "done" || status == "error"
    val started: ZonedDateTime? get() = NoteDates.parse(startedAt)

    companion object {
        const val PENDING = "pending"

        fun fromJson(o: JSONObject) = NoteSummary(
            id = o.getString("id"),
            title = o.optStringOrNull("title"),
            status = o.optString("status", "queued"),
            startedAt = o.optString("started_at", ""),
            duration = o.optDouble("duration", 0.0).takeUnless { it.isNaN() } ?: 0.0,
            device = o.optString("device", ""),
            attendees = o.optJSONArray("attendees")?.let { a -> List(a.length()) { a.optString(it) }.filter { it.isNotBlank() } } ?: emptyList(),
            userNotes = o.optStringOrNull("user_notes"),
            folder = Wire.str(o, "folder"),
            template = Wire.str(o, "template") ?: "auto",
            templateUsed = Wire.str(o, "template_used"),
        )

        fun fromPending(p: PendingRecording) =
            NoteSummary(p.id, p.title, PENDING, p.startedAt, p.durationSec, p.device, p.attendees, p.userNotes, template = p.template)
    }
}

data class NoteDetail(
    val summary: NoteSummary,
    val error: String?,
    val transcript: String?,
    val notes: String?,
    val aiNotes: String? = null,
) {
    companion object {
        fun fromJson(o: JSONObject) = NoteDetail(
            summary = NoteSummary.fromJson(o),
            error = o.optStringOrNull("error"),
            transcript = o.optStringOrNull("transcript"),
            notes = o.optStringOrNull("notes"),
            aiNotes = o.optStringOrNull("ai_notes"),
        )
    }
}

private fun JSONObject.optStringOrNull(key: String): String? =
    if (!has(key) || isNull(key)) null else optString(key).takeIf { it.isNotEmpty() }

data class NoteDay(val label: String, val items: List<NoteSummary>)

/** Title or attendee names containing [query], case-insensitively; everything for a blank query. */
fun searchNotes(items: List<NoteSummary>, query: String): List<NoteSummary> {
    val q = query.trim().lowercase()
    if (q.isEmpty()) return items
    return items.filter { n -> (n.title ?: "").lowercase().contains(q) || n.attendees.joinToString(" ").lowercase().contains(q) }
}

/** Server notes, newest first, grouped by day; local recordings not yet uploaded go at the top of Today. */
fun groupNotes(
    items: List<NoteSummary>,
    pending: List<NoteSummary>,
    today: LocalDate,
    zone: ZoneId = ZoneId.systemDefault(),
): List<NoteDay> {
    val server = items.map { it.id }.toSet()
    val waiting = pending.filter { it.id !in server }.sortedByDescending { NoteDates.parse(it.startedAt, zone)?.toInstant() }
    val order = LinkedHashMap<String, MutableList<NoteSummary>>()
    if (waiting.isNotEmpty()) order["Today"] = waiting.toMutableList()
    for (n in items.sortedByDescending { NoteDates.parse(it.startedAt, zone)?.toInstant() }) {
        val day = NoteDates.parse(n.startedAt, zone)?.toLocalDate() ?: today
        order.getOrPut(NoteDates.dayLabel(day, today)) { mutableListOf() } += n
    }
    // Today always leads, even if it only exists because of waiting rows.
    return order.entries.sortedBy { if (it.key == "Today") 0 else 1 }.map { NoteDay(it.key, it.value) }
}

/** Fetches `/recordings` and each detail, caching the JSON in [cacheDir] for offline reading. */
class NotesRepository(private val cacheDir: File, private val settings: () -> ServerSettings) {
    private val _items = MutableStateFlow<List<NoteSummary>>(emptyList())
    val items: StateFlow<List<NoteSummary>> = _items.asStateFlow()
    private val _details = MutableStateFlow<Map<String, NoteDetail>>(emptyMap())
    val details: StateFlow<Map<String, NoteDetail>> = _details.asStateFlow()
    private val _refreshing = MutableStateFlow(false)
    val refreshing: StateFlow<Boolean> = _refreshing.asStateFlow()
    private val mutex = Mutex()

    init {
        loadCache()
    }

    val busy: Boolean get() = _items.value.any { !it.isFinished }

    suspend fun refresh(http: OkHttpClient = OatmealApi.client) = mutex.withLock {
        _refreshing.value = true
        try {
            withContext(Dispatchers.IO) {
                val text = get(OatmealApi.recordingsRequest(settings()), http) ?: return@withContext
                val list = try {
                    val arr = JSONArray(text)
                    List(arr.length()) { NoteSummary.fromJson(arr.getJSONObject(it)) }
                } catch (e: Exception) {
                    return@withContext
                }
                write("index.json", text)
                _items.value = list
                for (n in list) {
                    val have = _details.value[n.id]
                    if (have == null || have.summary.status != n.status || have.summary.title != n.title) loadNow(n.id, http)
                }
            }
        } finally {
            _refreshing.value = false
        }
    }

    suspend fun load(id: String, http: OkHttpClient = OatmealApi.client) = withContext(Dispatchers.IO) { loadNow(id, http) }

    private fun loadNow(id: String, http: OkHttpClient) {
        val text = get(OatmealApi.recordingRequest(settings(), id), http) ?: return
        val detail = try {
            NoteDetail.fromJson(JSONObject(text))
        } catch (e: Exception) {
            return
        }
        write(fileFor(id), text)
        _details.value = _details.value + (id to detail)
    }

    private fun replaceSummary(id: String, f: (NoteSummary) -> NoteSummary) {
        _items.value = _items.value.map { if (it.id == id) f(it) else it }
        _details.value[id]?.let { d -> _details.value = _details.value + (id to d.copy(summary = f(d.summary))) }
    }

    suspend fun rename(id: String, title: String, http: OkHttpClient = OatmealApi.client) {
        val t = title.trim()
        if (t.isEmpty()) return
        replaceSummary(id) { it.copy(title = t) }
        withContext(Dispatchers.IO) {
            val (code, body) = OatmealApi.send(OatmealApi.patchRequest(settings(), id, title = t), http) ?: return@withContext
            if (code == 200) storeDetail(id, body)
        }
    }

    /** False when the server couldn't be reached. */
    suspend fun delete(id: String, http: OkHttpClient = OatmealApi.client): Boolean = withContext(Dispatchers.IO) {
        val (code, _) = OatmealApi.send(OatmealApi.deleteRequest(settings(), id), http) ?: return@withContext false
        if (code != 204 && code != 404 && code != 200) return@withContext false
        _items.value = _items.value.filterNot { it.id == id }
        _details.value = _details.value - id
        File(cacheDir, fileFor(id)).delete()
        true
    }

    suspend fun regenerate(id: String, http: OkHttpClient = OatmealApi.client): Boolean = withContext(Dispatchers.IO) {
        val (code, _) = OatmealApi.send(OatmealApi.regenerateRequest(settings(), id), http) ?: return@withContext false
        if (code != 202 && code != 200) return@withContext false
        replaceSummary(id) { it.copy(status = "summarizing") }
        true
    }

    suspend fun ask(id: String?, question: String, history: List<ChatTurn>, chatId: String? = null, http: OkHttpClient = OatmealApi.askClient): AskResult? =
        withContext(Dispatchers.IO) { OatmealApi.ask(settings(), id, question, history, http, chatId) }

    /** Saves edited notes markdown. */
    suspend fun saveNotes(id: String, markdown: String, http: OkHttpClient = OatmealApi.client): Boolean {
        _details.value[id]?.let { d -> _details.value = _details.value + (id to d.copy(notes = markdown)) }
        return patch(id, JSONObject().put("notes", markdown), http)
    }

    suspend fun moveToFolder(id: String, folder: String?, http: OkHttpClient = OatmealApi.client): Boolean {
        replaceSummary(id) { it.copy(folder = folder) }
        return patch(id, JSONObject().put("folder", folder?.let { Wire.id(it) } ?: JSONObject.NULL), http)
    }

    /** Picks a template and writes the notes again with it. */
    suspend fun useTemplate(id: String, template: String, http: OkHttpClient = OatmealApi.client): Boolean {
        replaceSummary(id) { it.copy(template = template) }
        if (!patch(id, JSONObject().put("template", template), http)) return false
        return regenerate(id, http)
    }

    private suspend fun patch(id: String, body: JSONObject, http: OkHttpClient): Boolean = withContext(Dispatchers.IO) {
        val (code, text) = OatmealApi.send(OatmealApi.patchRequest(settings(), id, body), http) ?: return@withContext false
        if (code == 200) storeDetail(id, text)
        code in 200..299
    }

    private fun storeDetail(id: String, text: String) {
        val detail = try {
            NoteDetail.fromJson(JSONObject(text))
        } catch (e: Exception) {
            return
        }
        write(fileFor(id), text)
        _details.value = _details.value + (id to detail)
        _items.value = _items.value.map { if (it.id == id) detail.summary.copy(attendees = detail.summary.attendees.ifEmpty { it.attendees }) else it }
    }

    private fun get(req: Request?, http: OkHttpClient): String? {
        req ?: return null
        return try {
            http.newCall(req).execute().use { if (it.isSuccessful) it.body?.string() else null }
        } catch (e: IOException) {
            null
        }
    }

    private fun fileFor(id: String) = id.replace(Regex("[^A-Za-z0-9._-]"), "_") + ".json"

    private fun write(name: String, text: String) {
        cacheDir.mkdirs()
        val tmp = File(cacheDir, "$name.tmp")
        tmp.writeText(text)
        val dest = File(cacheDir, name)
        if (!tmp.renameTo(dest)) {
            dest.writeText(text)
            tmp.delete()
        }
    }

    private fun loadCache() {
        val index = File(cacheDir, "index.json")
        if (!index.exists()) return
        try {
            val arr = JSONArray(index.readText())
            val list = List(arr.length()) { NoteSummary.fromJson(arr.getJSONObject(it)) }
            val details = HashMap<String, NoteDetail>()
            for (n in list) {
                val f = File(cacheDir, fileFor(n.id))
                if (f.exists()) runCatching { details[n.id] = NoteDetail.fromJson(JSONObject(f.readText())) }
            }
            _items.value = list
            _details.value = details
        } catch (e: Exception) {
            // A bad cache is just an empty one.
        }
    }
}
