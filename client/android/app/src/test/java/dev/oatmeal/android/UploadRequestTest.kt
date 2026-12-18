package dev.oatmeal.android

import dev.oatmeal.android.data.PendingRecording
import dev.oatmeal.android.data.ServerSettings
import dev.oatmeal.android.net.ChatTurn
import dev.oatmeal.android.net.OatmealApi
import dev.oatmeal.android.net.Wire
import org.json.JSONObject
import okhttp3.mockwebserver.MockResponse
import okhttp3.mockwebserver.MockWebServer
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Before
import org.junit.Rule
import org.junit.Test
import org.junit.rules.TemporaryFolder

class UploadRequestTest {
    @get:Rule val tmp = TemporaryFolder()
    private lateinit var server: MockWebServer

    @Before fun setUp() {
        server = MockWebServer()
        server.start()
    }

    @After fun tearDown() = server.shutdown()

    private val rec = PendingRecording(
        id = "6f1c2b9e-1d1a-4c2e-9a53-0a7c3e2a8b10",
        fileName = "a.m4a",
        startedAt = "2026-12-17T21:00:00.123-05:00",
        durationSec = 61.25,
        device = "Pixel 9",
    )

    private fun settings(token: String = "") = ServerSettings(server.url("/").toString(), token)

    @Test fun postsMultipartWithEveryField() {
        val audio = tmp.newFile("a.m4a").apply { writeBytes(byteArrayOf(1, 2, 3, 4)) }
        server.enqueue(MockResponse().setResponseCode(201).setBody("""{"id":"x","status":"queued"}"""))
        assertTrue(OatmealApi.upload(settings("s3cret"), rec, audio))
        val req = server.takeRequest()
        assertEquals("POST", req.method)
        assertEquals("/recordings", req.path)
        assertEquals("Bearer s3cret", req.getHeader("Authorization"))
        assertTrue(req.getHeader("Content-Type")!!.startsWith("multipart/form-data; boundary="))
        val body = req.body.readUtf8()
        assertTrue(body.contains("name=\"id\"\r\nContent-Length: 36\r\n\r\n${rec.id}"))
        assertTrue(body.contains("name=\"started_at\"\r\nContent-Length: 29\r\n\r\n2026-12-17T21:00:00.123-05:00"))
        assertTrue(body.contains("\r\n\r\n61.250\r\n"))
        assertTrue(body.contains("name=\"device\"\r\nContent-Length: 7\r\n\r\nPixel 9"))
        assertTrue(body.contains("name=\"mic\"; filename=\"a.m4a\"\r\nContent-Type: audio/mp4"))
    }

    @Test fun noTokenSendsNoAuthHeader() {
        val audio = tmp.newFile("a.m4a")
        server.enqueue(MockResponse().setResponseCode(200))
        assertTrue(OatmealApi.upload(settings(), rec, audio))
        assertNull(server.takeRequest().getHeader("Authorization"))
    }

    @Test fun serverErrorIsNotSuccess() {
        val audio = tmp.newFile("a.m4a")
        server.enqueue(MockResponse().setResponseCode(500))
        assertFalse(OatmealApi.upload(settings(), rec, audio))
    }

    @Test fun healthChecksTheHealthPath() {
        server.enqueue(MockResponse().setBody("""{"status":"ok"}"""))
        assertTrue(OatmealApi.isHealthy(settings(), OatmealApi.client))
        assertEquals("/health", server.takeRequest().path)
    }

    @Test fun unreachableIsNotHealthy() {
        server.shutdown()
        assertFalse(OatmealApi.isHealthy(settings(), OatmealApi.client))
    }

    @Test fun baseUrlAcceptsBareHostsAndTrailingSlashes() {
        assertEquals("http://fractal:8765/health", OatmealApi.healthRequest(ServerSettings("fractal:8765/", ""))!!.url.toString())
        assertEquals("https://x.ts.net/health", OatmealApi.healthRequest(ServerSettings("https://x.ts.net", ""))!!.url.toString())
        assertNull(OatmealApi.baseUrl("  "))
    }

    @Test fun sendsTitleAttendeesAndUserNotes() {
        val audio = tmp.newFile("a.m4a").apply { writeBytes(byteArrayOf(1)) }
        server.enqueue(MockResponse().setResponseCode(201))
        val withDraft = rec.copy(title = " Design review ", attendees = listOf("Ana", " ", "Ben Lee"), userNotes = "- pricing\n- hiring\n")
        assertTrue(OatmealApi.upload(settings(), withDraft, audio))
        val body = server.takeRequest().body.readUtf8()
        assertTrue(body.contains("name=\"title\"\r\nContent-Length: 13\r\n\r\nDesign review\r\n"))
        assertTrue(body.contains("name=\"attendees\"\r\nContent-Length: 12\r\n\r\nAna, Ben Lee\r\n"))
        assertTrue(body.contains("name=\"user_notes\"\r\nContent-Length: 18\r\n\r\n- pricing\n- hiring\r\n"))
    }

    @Test fun emptyDraftFieldsAreLeftOut() {
        val audio = tmp.newFile("a.m4a")
        server.enqueue(MockResponse().setResponseCode(201))
        assertTrue(OatmealApi.upload(settings(), rec.copy(title = "  ", userNotes = " \n"), audio))
        val body = server.takeRequest().body.readUtf8()
        assertFalse(body.contains("name=\"title\""))
        assertFalse(body.contains("name=\"attendees\""))
        assertFalse(body.contains("name=\"user_notes\""))
    }

    @Test fun askPostsQuestionAndHistory() {
        server.enqueue(MockResponse().setBody("""{"answer":"- Ship Friday"}"""))
        val history = listOf(ChatTurn("user", "Hi"), ChatTurn("assistant", "Hello"))
        assertEquals("- Ship Friday", OatmealApi.ask(settings("t"), "abc", "TL;DR?", history, OatmealApi.client)?.answer)
        val req = server.takeRequest()
        assertEquals("POST", req.method)
        assertEquals("/recordings/abc/ask", req.path)
        assertEquals("Bearer t", req.getHeader("Authorization"))
        val json = JSONObject(req.body.readUtf8())
        assertEquals("TL;DR?", json.getString("question"))
        assertEquals(2, json.getJSONArray("history").length())
        assertEquals("assistant", json.getJSONArray("history").getJSONObject(1).getString("role"))
    }

    @Test fun askAcrossAllNotesAndFailures() {
        server.enqueue(MockResponse().setBody("""{"answer":"Yes","sources":[]}"""))
        assertEquals("Yes", OatmealApi.ask(settings(), null, "Q", emptyList(), OatmealApi.client)?.answer)
        assertEquals("/ask", server.takeRequest().path)
        server.enqueue(MockResponse().setResponseCode(500))
        assertNull(OatmealApi.ask(settings(), null, "Q", emptyList(), OatmealApi.client))
    }

    @Test fun renameRegenerateDelete() {
        val s = settings()
        val patch = OatmealApi.patchRequest(s, "abc", title = "New")!!
        assertEquals("PATCH", patch.method)
        assertEquals("/recordings/abc", patch.url.encodedPath)
        val buf = okio.Buffer().also { patch.body!!.writeTo(it) }
        assertEquals("""{"title":"New"}""", buf.readUtf8())
        assertEquals("/recordings/abc/regenerate", OatmealApi.regenerateRequest(s, "abc")!!.url.encodedPath)
        assertEquals("POST", OatmealApi.regenerateRequest(s, "abc")!!.method)
        assertEquals("DELETE", OatmealApi.deleteRequest(s, "abc")!!.method)
    }

    @Test fun uploadSendsTemplateAndLanguage() {
        val audio = tmp.newFile("a.m4a")
        server.enqueue(MockResponse().setResponseCode(201))
        assertTrue(OatmealApi.upload(settings(), rec.copy(template = "standup", language = "es"), audio))
        val body = server.takeRequest().body.readUtf8()
        assertTrue(body.contains("name=\"template\"\r\nContent-Length: 7\r\n\r\nstandup\r\n"))
        assertTrue(body.contains("name=\"language\"\r\nContent-Length: 2\r\n\r\nes\r\n"))
        server.enqueue(MockResponse().setResponseCode(201))
        assertTrue(OatmealApi.upload(settings(), rec, audio))
        val plain = server.takeRequest().body.readUtf8()
        assertTrue(plain.contains("name=\"template\"\r\nContent-Length: 4\r\n\r\nauto\r\n"))
        assertTrue(plain.contains("name=\"language\"\r\nContent-Length: 4\r\n\r\nauto\r\n"))
    }

    @Test fun chunkUploadFields() {
        val audio = tmp.newFile("seg-3.m4a").apply { writeBytes(byteArrayOf(9)) }
        server.enqueue(MockResponse().setResponseCode(202))
        assertTrue(OatmealApi.ok(OatmealApi.chunkRequest(settings("t"), "abc", 3, 30.021, "fr", audio)))
        val req = server.takeRequest()
        assertEquals("/live/abc/chunks", req.path)
        assertEquals("Bearer t", req.getHeader("Authorization"))
        val body = req.body.readUtf8()
        assertTrue(body.contains("name=\"seq\"\r\nContent-Length: 1\r\n\r\n3\r\n"))
        assertTrue(body.contains("name=\"offset\"\r\nContent-Length: 6\r\n\r\n30.021\r\n"))
        assertTrue(body.contains("name=\"track\"\r\nContent-Length: 3\r\n\r\nmic\r\n"))
        assertTrue(body.contains("name=\"language\"\r\nContent-Length: 2\r\n\r\nfr\r\n"))
        assertTrue(body.contains("name=\"audio\"; filename=\"seg-3.m4a\""))
    }

    @Test fun askCarriesChatId() {
        server.enqueue(MockResponse().setBody("""{"answer":"Sure","chat_id":17}"""))
        val r = OatmealApi.ask(settings(), "abc", "More?", emptyList(), OatmealApi.client, chatId = "17")!!
        assertEquals("17", r.chatId)
        val json = JSONObject(server.takeRequest().body.readUtf8())
        assertEquals(17L, json.getLong("chat_id"))
        server.enqueue(MockResponse().setBody("""{"answer":"Two bullets","chat_id":"c9"}"""))
        val live = OatmealApi.liveAsk(settings(), "rec1", "What did I miss?", null, "- my note", "Standup", OatmealApi.client)!!
        assertEquals("c9", live.chatId)
        val req = server.takeRequest()
        assertEquals("/live/rec1/ask", req.path)
        val lj = JSONObject(req.body.readUtf8())
        assertEquals("- my note", lj.getString("user_notes"))
        assertEquals("Standup", lj.getString("title"))
        assertFalse(lj.has("chat_id"))
    }

    @Test fun patchBodiesForNotesTemplateAndFolder() {
        val s = settings()
        fun bodyOf(r: okhttp3.Request) = okio.Buffer().also { r.body!!.writeTo(it) }.readUtf8()
        assertEquals("""{"notes":"### A\n- b\n"}""", bodyOf(OatmealApi.patchRequest(s, "x", JSONObject().put("notes", "### A\n- b\n"))!!))
        assertEquals("""{"folder":4}""", bodyOf(OatmealApi.patchRequest(s, "x", JSONObject().put("folder", Wire.id("4")))!!))
        assertEquals("""{"folder":null}""", bodyOf(OatmealApi.patchRequest(s, "x", JSONObject().put("folder", JSONObject.NULL))!!))
        assertEquals("""{"template":"standup"}""", bodyOf(OatmealApi.patchRequest(s, "x", JSONObject().put("template", "standup"))!!))
    }

    @Test fun searchAndLiveUrls() {
        val s = settings()
        assertEquals("/search?q=q3%20launch&limit=30", OatmealApi.searchRequest(s, "q3 launch")!!.url.encodedPath + "?" + OatmealApi.searchRequest(s, "q3 launch")!!.url.encodedQuery)
        assertEquals("since=12", OatmealApi.liveRequest(s, "abc", 12)!!.url.encodedQuery)
        assertEquals("note_id=n1", OatmealApi.chatsRequest(s, "n1")!!.url.encodedQuery)
    }

    @Test fun healthReadsModelAndLatency() {
        server.enqueue(MockResponse().setBody("""{"status":"ok","llm_model":"qwen3:8b"}"""))
        val h = OatmealApi.health(settings(), OatmealApi.client)
        assertTrue(h.ok)
        assertEquals("qwen3:8b", h.model)
        assertTrue(h.latencyMs!! >= 0)
        server.shutdown()
        assertFalse(OatmealApi.health(settings(), OatmealApi.client).ok)
    }
}
