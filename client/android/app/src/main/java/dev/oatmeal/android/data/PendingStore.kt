package dev.oatmeal.android.data

import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import org.json.JSONArray
import org.json.JSONObject
import java.io.File

data class PendingRecording(
    val id: String,
    val fileName: String,
    val startedAt: String,
    val durationSec: Double,
    val device: String,
    val uploadedAtMillis: Long? = null,
    val title: String? = null,
    val attendees: List<String> = emptyList(),
    val userNotes: String? = null,
    val template: String = "auto",
    val language: String = "auto",
) {
    val isUploaded: Boolean get() = uploadedAtMillis != null
}

/** Small JSON index of local recordings, written atomically next to the audio. */
class PendingStore(private val dir: File, private val index: File = File(dir, "recordings.json")) {
    private val lock = Any()
    private val _items = MutableStateFlow(read())
    val items: StateFlow<List<PendingRecording>> = _items.asStateFlow()

    fun all(): List<PendingRecording> = _items.value

    fun pending(): List<PendingRecording> = _items.value.filterNot { it.isUploaded }

    fun fileFor(rec: PendingRecording): File = File(dir, rec.fileName)

    fun add(rec: PendingRecording) = mutate { list -> list.filterNot { it.id == rec.id } + rec }

    fun markUploaded(id: String, atMillis: Long) = mutate { list ->
        list.map { if (it.id == id) it.copy(uploadedAtMillis = atMillis) else it }
    }

    fun remove(id: String) = mutate { list -> list.filterNot { it.id == id } }

    /** Deletes audio uploaded more than [keepMillis] ago and drops entries whose file is gone. */
    fun prune(nowMillis: Long, keepMillis: Long = KEEP_MILLIS) = mutate { list ->
        list.filter { rec ->
            val file = fileFor(rec)
            val expired = rec.uploadedAtMillis != null && nowMillis - rec.uploadedAtMillis >= keepMillis
            if (expired) file.delete()
            !expired && file.exists()
        }
    }

    private fun mutate(block: (List<PendingRecording>) -> List<PendingRecording>) {
        synchronized(lock) {
            val next = block(_items.value)
            write(next)
            _items.value = next
        }
    }

    private fun read(): List<PendingRecording> {
        if (!index.exists()) return emptyList()
        return try {
            val arr = JSONArray(index.readText())
            List(arr.length()) { i -> fromJson(arr.getJSONObject(i)) }
        } catch (e: Exception) {
            emptyList()
        }
    }

    private fun write(list: List<PendingRecording>) {
        dir.mkdirs()
        val arr = JSONArray()
        list.forEach { arr.put(toJson(it)) }
        val tmp = File(dir, index.name + ".tmp")
        tmp.writeText(arr.toString())
        if (!tmp.renameTo(index)) {
            index.writeText(arr.toString())
            tmp.delete()
        }
    }

    companion object {
        const val KEEP_MILLIS = 7L * 24 * 60 * 60 * 1000

        fun toJson(r: PendingRecording): JSONObject = JSONObject().apply {
            put("id", r.id)
            put("file", r.fileName)
            put("started_at", r.startedAt)
            put("duration", r.durationSec)
            put("device", r.device)
            if (r.uploadedAtMillis != null) put("uploaded_at", r.uploadedAtMillis)
            if (!r.title.isNullOrBlank()) put("title", r.title)
            if (r.attendees.isNotEmpty()) put("attendees", JSONArray(r.attendees))
            if (!r.userNotes.isNullOrBlank()) put("user_notes", r.userNotes)
            put("template", r.template)
            put("language", r.language)
        }

        fun fromJson(o: JSONObject): PendingRecording = PendingRecording(
            id = o.getString("id"),
            fileName = o.getString("file"),
            startedAt = o.getString("started_at"),
            durationSec = o.getDouble("duration"),
            device = o.getString("device"),
            uploadedAtMillis = if (o.has("uploaded_at")) o.getLong("uploaded_at") else null,
            title = o.optString("title").takeIf { it.isNotBlank() },
            attendees = o.optJSONArray("attendees")?.let { a -> List(a.length()) { a.getString(it) } } ?: emptyList(),
            userNotes = o.optString("user_notes").takeIf { it.isNotBlank() },
            template = o.optString("template").ifBlank { "auto" },
            language = o.optString("language").ifBlank { "auto" },
        )
    }
}
