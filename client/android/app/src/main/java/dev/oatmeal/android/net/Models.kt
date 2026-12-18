package dev.oatmeal.android.net

import org.json.JSONArray
import org.json.JSONObject

data class TemplateSection(val heading: String, val guidance: String)

data class NoteTemplate(val id: String, val name: String, val builtin: Boolean, val sections: List<TemplateSection>)

data class Recipe(val id: String, val label: String, val prompt: String, val builtin: Boolean)

data class Folder(val id: String, val name: String, val count: Int)

data class SearchHit(
    val id: String,
    val title: String?,
    val startedAt: String,
    val status: String,
    val folder: String?,
    val match: String?,
    val snippet: String?,
)

data class ChatSummary(
    val id: String,
    val title: String?,
    val noteId: String?,
    val noteTitle: String?,
    val updatedAt: String?,
    val preview: String?,
)

data class ChatDetail(val id: String, val title: String?, val noteId: String?, val turns: List<ChatTurn>)

data class LiveLine(val i: Int, val t: Double, val speaker: String?, val text: String)

data class LivePage(val lines: List<LiveLine>, val next: Int, val pending: Boolean)

data class AskResult(val answer: String, val chatId: String?)

data class HealthResult(val ok: Boolean, val latencyMs: Long?, val model: String?)

/** The one-tap prompts that ship with the server, used when it can't be reached. */
val BUILTIN_RECIPES = listOf(
    Recipe("follow-up-email", "Write follow-up email", "Write a short follow-up email to the attendees recapping decisions and next steps.", true),
    Recipe("tldr", "TL;DR", "Give me a TL;DR of this meeting in 3 bullets.", true),
    Recipe("action-items", "Action items", "List every action item with its owner.", true),
    Recipe("blind-spots", "Blind spots", "What risks, open questions or blind spots came up or were missed?", true),
    Recipe("longer", "Make notes longer", "Rewrite the notes in more detail, keeping the same structure.", true),
)

const val WHAT_DID_I_MISS = "What did I miss? Summarize the last few minutes in 3 bullets."

/** JSON for the server's resources. Ids may be numbers or strings on the wire; here they're strings. */
object Wire {
    fun str(o: JSONObject, key: String): String? =
        if (!o.has(key) || o.isNull(key)) null else o.opt(key)?.toString()?.takeIf { it.isNotEmpty() }

    /** Sends numeric ids back as numbers. */
    fun id(s: String): Any = s.toLongOrNull() ?: s

    private inline fun <T> list(text: String, f: (JSONObject) -> T): List<T>? = try {
        val a = JSONArray(text)
        List(a.length()) { f(a.getJSONObject(it)) }
    } catch (e: Exception) {
        null
    }

    private inline fun <T> obj(text: String, f: (JSONObject) -> T): T? = try {
        f(JSONObject(text))
    } catch (e: Exception) {
        null
    }

    fun template(o: JSONObject) = NoteTemplate(
        id = str(o, "id") ?: "",
        name = o.optString("name", ""),
        builtin = o.optBoolean("builtin", false),
        sections = o.optJSONArray("sections")?.let { a ->
            List(a.length()) { a.getJSONObject(it).let { s -> TemplateSection(s.optString("heading", ""), s.optString("guidance", "")) } }
        } ?: emptyList(),
    )

    fun templates(text: String) = list(text, ::template)

    fun templateBody(name: String, sections: List<TemplateSection>): JSONObject = JSONObject()
        .put("name", name)
        .put("sections", JSONArray().apply { sections.forEach { put(JSONObject().put("heading", it.heading).put("guidance", it.guidance)) } })

    fun recipe(o: JSONObject) = Recipe(str(o, "id") ?: "", o.optString("label", ""), o.optString("prompt", ""), o.optBoolean("builtin", false))

    fun recipes(text: String) = list(text, ::recipe)

    fun folder(o: JSONObject) = Folder(str(o, "id") ?: "", o.optString("name", ""), o.optInt("count", 0))

    fun folders(text: String) = list(text, ::folder)

    fun searchHits(text: String) = list(text) { o ->
        SearchHit(
            id = str(o, "id") ?: "",
            title = str(o, "title"),
            startedAt = o.optString("started_at", ""),
            status = o.optString("status", "done"),
            folder = str(o, "folder"),
            match = str(o, "match"),
            snippet = str(o, "snippet"),
        )
    }

    fun chats(text: String) = list(text) { o ->
        ChatSummary(str(o, "id") ?: "", str(o, "title"), str(o, "note_id"), str(o, "note_title"), str(o, "updated_at"), str(o, "preview"))
    }

    fun chat(text: String) = obj(text) { o ->
        ChatDetail(
            id = str(o, "id") ?: "",
            title = str(o, "title"),
            noteId = str(o, "note_id"),
            turns = o.optJSONArray("turns")?.let { a ->
                List(a.length()) { a.getJSONObject(it).let { t -> ChatTurn(t.optString("role", "user"), t.optString("content", "")) } }
            } ?: emptyList(),
        )
    }

    fun live(text: String) = obj(text) { o ->
        val lines = o.optJSONArray("lines")?.let { a ->
            List(a.length()) {
                a.getJSONObject(it).let { l -> LiveLine(l.optInt("i", it), l.optDouble("t", 0.0), str(l, "speaker"), l.optString("text", "")) }
            }
        } ?: emptyList()
        LivePage(lines, o.optInt("next", (lines.maxOfOrNull { it.i } ?: -1) + 1), o.optBoolean("pending", false))
    }

    fun ask(text: String) = obj(text) { o -> o.optString("answer").takeIf { it.isNotBlank() }?.let { AskResult(it, str(o, "chat_id")) } }
}
