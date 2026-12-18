package dev.oatmeal.android.net

import dev.oatmeal.android.data.PendingRecording
import dev.oatmeal.android.data.ServerSettings
import okhttp3.HttpUrl
import okhttp3.HttpUrl.Companion.toHttpUrlOrNull
import okhttp3.MediaType.Companion.toMediaType
import okhttp3.MultipartBody
import okhttp3.OkHttpClient
import okhttp3.Request
import okhttp3.RequestBody.Companion.asRequestBody
import okhttp3.RequestBody.Companion.toRequestBody
import org.json.JSONArray
import org.json.JSONObject
import java.io.File
import java.io.IOException
import java.util.Locale
import java.util.concurrent.TimeUnit

/** One message in an Ask conversation. [role] is "user" or "assistant". */
data class ChatTurn(val role: String, val content: String)

object OatmealApi {
    val client: OkHttpClient by lazy {
        OkHttpClient.Builder()
            .connectTimeout(10, TimeUnit.SECONDS)
            .writeTimeout(5, TimeUnit.MINUTES)
            .readTimeout(60, TimeUnit.SECONDS)
            .build()
    }

    /** Answers can take minutes on the Mac. */
    val askClient: OkHttpClient by lazy {
        client.newBuilder().readTimeout(300, TimeUnit.SECONDS).callTimeout(300, TimeUnit.SECONDS).build()
    }

    private val healthClient: OkHttpClient by lazy {
        client.newBuilder().callTimeout(5, TimeUnit.SECONDS).build()
    }

    fun baseUrl(raw: String): HttpUrl? {
        val s = raw.trim().trimEnd('/')
        if (s.isEmpty()) return null
        val withScheme = if (s.startsWith("http://") || s.startsWith("https://")) s else "http://$s"
        return withScheme.toHttpUrlOrNull()
    }

    private fun Request.Builder.auth(token: String) = apply {
        if (token.isNotBlank()) header("Authorization", "Bearer ${token.trim()}")
    }

    private fun request(settings: ServerSettings, vararg path: String): Request.Builder? {
        val base = baseUrl(settings.url) ?: return null
        val url = base.newBuilder().apply { path.forEach { addPathSegment(it) } }.build()
        return Request.Builder().url(url).auth(settings.token)
    }

    fun healthRequest(settings: ServerSettings): Request? = request(settings, "health")?.get()?.build()

    fun uploadRequest(settings: ServerSettings, rec: PendingRecording, audio: File): Request? {
        val builder = request(settings, "recordings") ?: return null
        val body = MultipartBody.Builder()
            .setType(MultipartBody.FORM)
            .addFormDataPart("id", rec.id)
            .addFormDataPart("started_at", rec.startedAt)
            .addFormDataPart("duration", "%.3f".format(Locale.US, rec.durationSec))
            .addFormDataPart("device", rec.device)
            .apply {
                rec.title?.trim()?.takeIf { it.isNotEmpty() }?.let { addFormDataPart("title", it) }
                rec.attendees.map { it.trim() }.filter { it.isNotEmpty() }.takeIf { it.isNotEmpty() }
                    ?.let { addFormDataPart("attendees", it.joinToString(", ")) }
                rec.userNotes?.takeIf { it.isNotBlank() }?.let { addFormDataPart("user_notes", it.trim()) }
                addFormDataPart("template", rec.template.ifBlank { "auto" })
                addFormDataPart("language", rec.language.ifBlank { "auto" })
            }
            .addFormDataPart("mic", audio.name, audio.asRequestBody(M4A))
            .build()
        return builder.post(body).build()
    }

    /** One rolling segment of a note that's still recording. */
    fun chunkRequest(settings: ServerSettings, id: String, seq: Int, offsetSec: Double, language: String, audio: File): Request? {
        val builder = request(settings, "live", id, "chunks") ?: return null
        val body = MultipartBody.Builder()
            .setType(MultipartBody.FORM)
            .addFormDataPart("seq", seq.toString())
            .addFormDataPart("offset", "%.3f".format(Locale.US, offsetSec))
            .addFormDataPart("track", "mic")
            .addFormDataPart("language", language.ifBlank { "auto" })
            .addFormDataPart("audio", audio.name, audio.asRequestBody(M4A))
            .build()
        return builder.post(body).build()
    }

    fun liveRequest(settings: ServerSettings, id: String, since: Int): Request? {
        val base = baseUrl(settings.url) ?: return null
        val url = base.newBuilder().addPathSegment("live").addPathSegment(id).addQueryParameter("since", since.toString()).build()
        return Request.Builder().url(url).auth(settings.token).get().build()
    }

    fun recordingsRequest(settings: ServerSettings): Request? = request(settings, "recordings")?.get()?.build()

    fun recordingRequest(settings: ServerSettings, id: String): Request? = request(settings, "recordings", id)?.get()?.build()

    fun patchRequest(settings: ServerSettings, id: String, title: String? = null, userNotes: String? = null): Request? =
        patchRequest(
            settings,
            id,
            JSONObject().apply {
                title?.let { put("title", it) }
                userNotes?.let { put("user_notes", it) }
            },
        )

    fun patchRequest(settings: ServerSettings, id: String, body: JSONObject): Request? =
        request(settings, "recordings", id)?.patch(body.toString().toRequestBody(JSON))?.build()

    fun regenerateRequest(settings: ServerSettings, id: String): Request? =
        request(settings, "recordings", id, "regenerate")?.post(ByteArray(0).toRequestBody(null))?.build()

    fun deleteRequest(settings: ServerSettings, id: String): Request? = request(settings, "recordings", id)?.delete()?.build()

    private fun history(turns: List<ChatTurn>) =
        JSONArray().apply { turns.forEach { put(JSONObject().put("role", it.role).put("content", it.content)) } }

    /** About one note when [id] is set, else across all of them. With [chatId] the server continues its stored chat. */
    fun askRequest(settings: ServerSettings, id: String?, question: String, history: List<ChatTurn>, chatId: String? = null): Request? {
        val body = JSONObject().put("question", question).put("history", history(history))
        chatId?.let { body.put("chat_id", Wire.id(it)) }
        val builder = if (id != null) request(settings, "recordings", id, "ask") else request(settings, "ask")
        return builder?.post(body.toString().toRequestBody(JSON))?.build()
    }

    fun liveAskRequest(settings: ServerSettings, id: String, question: String, chatId: String?, userNotes: String?, title: String?): Request? {
        val body = JSONObject().put("question", question)
        chatId?.let { body.put("chat_id", Wire.id(it)) }
        userNotes?.takeIf { it.isNotBlank() }?.let { body.put("user_notes", it) }
        title?.takeIf { it.isNotBlank() }?.let { body.put("title", it) }
        return request(settings, "live", id, "ask")?.post(body.toString().toRequestBody(JSON))?.build()
    }

    fun searchRequest(settings: ServerSettings, q: String, limit: Int = 30): Request? {
        val base = baseUrl(settings.url) ?: return null
        val url = base.newBuilder().addPathSegment("search").addQueryParameter("q", q).addQueryParameter("limit", limit.toString()).build()
        return Request.Builder().url(url).auth(settings.token).get().build()
    }

    fun getRequest(settings: ServerSettings, vararg path: String): Request? = request(settings, *path)?.get()?.build()

    fun deleteAt(settings: ServerSettings, vararg path: String): Request? = request(settings, *path)?.delete()?.build()

    fun postJson(settings: ServerSettings, body: JSONObject, vararg path: String): Request? =
        request(settings, *path)?.post(body.toString().toRequestBody(JSON))?.build()

    fun putJson(settings: ServerSettings, body: JSONObject, vararg path: String): Request? =
        request(settings, *path)?.put(body.toString().toRequestBody(JSON))?.build()

    fun patchJson(settings: ServerSettings, body: JSONObject, vararg path: String): Request? =
        request(settings, *path)?.patch(body.toString().toRequestBody(JSON))?.build()

    fun chatsRequest(settings: ServerSettings, noteId: String?): Request? {
        val base = baseUrl(settings.url) ?: return null
        val url = base.newBuilder().addPathSegment("chats").apply { noteId?.let { addQueryParameter("note_id", it) } }.build()
        return Request.Builder().url(url).auth(settings.token).get().build()
    }

    /** True when the server answered `/health` with a 2xx. */
    fun isHealthy(settings: ServerSettings, http: OkHttpClient = healthClient): Boolean = health(settings, http).ok

    /** Pings `/health`, timing the round trip and reading the notes model. */
    fun health(settings: ServerSettings, http: OkHttpClient = healthClient): HealthResult {
        val req = healthRequest(settings) ?: return HealthResult(false, null, null)
        val start = System.nanoTime()
        return try {
            http.newCall(req).execute().use { r ->
                val ms = (System.nanoTime() - start) / 1_000_000
                val body = r.body?.string().orEmpty()
                val model = runCatching { JSONObject(body) }.getOrNull()?.let { Wire.str(it, "llm_model") }
                HealthResult(r.isSuccessful, ms, model)
            }
        } catch (e: IOException) {
            HealthResult(false, null, null)
        }
    }

    /** Returns true on 2xx. */
    fun upload(settings: ServerSettings, rec: PendingRecording, audio: File, http: OkHttpClient = client): Boolean = ok(uploadRequest(settings, rec, audio), http)

    fun ok(req: Request?, http: OkHttpClient = client): Boolean {
        req ?: return false
        return try {
            http.newCall(req).execute().use { it.isSuccessful }
        } catch (e: IOException) {
            false
        }
    }

    /** Status code and body, or null when the server couldn't be reached. */
    fun send(req: Request?, http: OkHttpClient = client): Pair<Int, String>? {
        req ?: return null
        return try {
            http.newCall(req).execute().use { it.code to (it.body?.string() ?: "") }
        } catch (e: IOException) {
            null
        }
    }

    /** The body of a 2xx, or null. */
    fun body(req: Request?, http: OkHttpClient = client): String? = send(req, http)?.takeIf { it.first in 200..299 }?.second

    /** The answer, or null on any failure. */
    fun ask(
        settings: ServerSettings,
        id: String?,
        question: String,
        history: List<ChatTurn>,
        http: OkHttpClient = askClient,
        chatId: String? = null,
    ): AskResult? = body(askRequest(settings, id, question, history, chatId), http)?.let { Wire.ask(it) }

    fun liveAsk(settings: ServerSettings, id: String, question: String, chatId: String?, userNotes: String?, title: String?, http: OkHttpClient = askClient): AskResult? =
        body(liveAskRequest(settings, id, question, chatId, userNotes, title), http)?.let { Wire.ask(it) }

    private val M4A = "audio/mp4".toMediaType()
    private val JSON = "application/json".toMediaType()
}
