package dev.oatmeal.android.notes

import dev.oatmeal.android.data.ServerSettings
import dev.oatmeal.android.net.AskResult
import dev.oatmeal.android.net.BUILTIN_RECIPES
import dev.oatmeal.android.net.ChatDetail
import dev.oatmeal.android.net.ChatSummary
import dev.oatmeal.android.net.Folder
import dev.oatmeal.android.net.LivePage
import dev.oatmeal.android.net.NoteTemplate
import dev.oatmeal.android.net.OatmealApi
import dev.oatmeal.android.net.Recipe
import dev.oatmeal.android.net.SearchHit
import dev.oatmeal.android.net.TemplateSection
import dev.oatmeal.android.net.Wire
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.withContext
import okhttp3.OkHttpClient
import org.json.JSONObject

/** One search result row: from the server, or from the local title filter when it can't be reached. */
data class SearchRow(val id: String, val title: String?, val startedAt: String, val snippet: String?, val match: String?)

/** Server results when there are any answers at all, else the local title/attendee filter. */
fun searchRows(remote: List<SearchHit>?, local: List<NoteSummary>, query: String): List<SearchRow> =
    remote?.map { SearchRow(it.id, it.title, it.startedAt, it.snippet, it.match) }
        ?: searchNotes(local, query).map { SearchRow(it.id, it.title, it.startedAt, null, query.trim().ifEmpty { null }) }

/** Where [match] occurs in [text], case-insensitively, as index ranges. */
fun matchRanges(text: String, match: String?): List<IntRange> {
    val m = match?.trim().orEmpty()
    if (m.isEmpty()) return emptyList()
    val out = ArrayList<IntRange>()
    var i = text.indexOf(m, ignoreCase = true)
    while (i >= 0) {
        out += i until i + m.length
        i = text.indexOf(m, i + m.length, ignoreCase = true)
    }
    return out
}

/** Templates, recipes, folders, chats, search and live notes: the server's smaller resources. */
class LibraryRepository(private val settings: () -> ServerSettings) {
    private val _templates = MutableStateFlow<List<NoteTemplate>>(emptyList())
    val templates: StateFlow<List<NoteTemplate>> = _templates.asStateFlow()
    private val _recipes = MutableStateFlow(BUILTIN_RECIPES)
    val recipes: StateFlow<List<Recipe>> = _recipes.asStateFlow()
    private val _folders = MutableStateFlow<List<Folder>>(emptyList())
    val folders: StateFlow<List<Folder>> = _folders.asStateFlow()
    private val _chats = MutableStateFlow<List<ChatSummary>>(emptyList())
    val chats: StateFlow<List<ChatSummary>> = _chats.asStateFlow()

    private val http: OkHttpClient get() = OatmealApi.client

    private suspend fun <T> io(f: () -> T): T = withContext(Dispatchers.IO) { f() }

    private fun body(req: okhttp3.Request?) = OatmealApi.body(req, http)

    suspend fun refreshAll() {
        refreshTemplates()
        refreshRecipes()
        refreshFolders()
        refreshChats()
    }

    // region Templates

    suspend fun refreshTemplates() = io {
        body(OatmealApi.getRequest(settings(), "templates"))?.let { Wire.templates(it) }?.let { _templates.value = it }
    }

    suspend fun saveTemplate(id: String?, name: String, sections: List<TemplateSection>): Boolean {
        val b = Wire.templateBody(name, sections)
        val ok = io {
            OatmealApi.ok(if (id == null) OatmealApi.postJson(settings(), b, "templates") else OatmealApi.putJson(settings(), b, "templates", id), http)
        }
        refreshTemplates()
        return ok
    }

    suspend fun deleteTemplate(id: String): Boolean {
        val ok = io { OatmealApi.ok(OatmealApi.deleteAt(settings(), "templates", id), http) }
        refreshTemplates()
        return ok
    }

    // endregion

    // region Recipes

    suspend fun refreshRecipes() = io {
        body(OatmealApi.getRequest(settings(), "recipes"))?.let { Wire.recipes(it) }?.takeIf { it.isNotEmpty() }?.let { _recipes.value = it }
    }

    suspend fun saveRecipe(id: String?, label: String, prompt: String): Boolean {
        val b = JSONObject().put("label", label).put("prompt", prompt)
        val ok = io { OatmealApi.ok(if (id == null) OatmealApi.postJson(settings(), b, "recipes") else OatmealApi.putJson(settings(), b, "recipes", id), http) }
        refreshRecipes()
        return ok
    }

    suspend fun deleteRecipe(id: String): Boolean {
        val ok = io { OatmealApi.ok(OatmealApi.deleteAt(settings(), "recipes", id), http) }
        refreshRecipes()
        return ok
    }

    // endregion

    // region Folders

    suspend fun refreshFolders() = io {
        body(OatmealApi.getRequest(settings(), "folders"))?.let { Wire.folders(it) }?.let { _folders.value = it }
    }

    suspend fun createFolder(name: String): Boolean {
        val ok = io { OatmealApi.ok(OatmealApi.postJson(settings(), JSONObject().put("name", name), "folders"), http) }
        refreshFolders()
        return ok
    }

    suspend fun renameFolder(id: String, name: String): Boolean {
        val ok = io { OatmealApi.ok(OatmealApi.patchJson(settings(), JSONObject().put("name", name), "folders", id), http) }
        refreshFolders()
        return ok
    }

    suspend fun deleteFolder(id: String): Boolean {
        val ok = io { OatmealApi.ok(OatmealApi.deleteAt(settings(), "folders", id), http) }
        refreshFolders()
        return ok
    }

    // endregion

    // region Chats

    suspend fun refreshChats() = io {
        body(OatmealApi.chatsRequest(settings(), null))?.let { Wire.chats(it) }?.let { _chats.value = it }
    }

    suspend fun chatsFor(noteId: String): List<ChatSummary> = io {
        body(OatmealApi.chatsRequest(settings(), noteId))?.let { Wire.chats(it) } ?: emptyList()
    }

    suspend fun chat(id: String): ChatDetail? = io { body(OatmealApi.getRequest(settings(), "chats", id))?.let { Wire.chat(it) } }

    suspend fun deleteChat(id: String): Boolean {
        val ok = io { OatmealApi.ok(OatmealApi.deleteAt(settings(), "chats", id), http) }
        refreshChats()
        return ok
    }

    // endregion

    /** Null when the server couldn't answer, so the caller can fall back to local titles. */
    suspend fun search(q: String): List<SearchHit>? = io { body(OatmealApi.searchRequest(settings(), q))?.let { Wire.searchHits(it) } }

    suspend fun live(id: String, since: Int): LivePage? = io { body(OatmealApi.liveRequest(settings(), id, since))?.let { Wire.live(it) } }

    suspend fun liveAsk(id: String, question: String, chatId: String?, userNotes: String?, title: String?): AskResult? =
        io { OatmealApi.liveAsk(settings(), id, question, chatId, userNotes, title) }
}
