package dev.oatmeal.android

import dev.oatmeal.android.calendar.UpcomingEvent
import dev.oatmeal.android.logic.relativeTime
import dev.oatmeal.android.net.ChatTurn
import dev.oatmeal.android.net.LiveLine
import dev.oatmeal.android.net.SearchHit
import dev.oatmeal.android.net.TemplateSection
import dev.oatmeal.android.net.Wire
import dev.oatmeal.android.notes.NoteSummary
import dev.oatmeal.android.notes.matchRanges
import dev.oatmeal.android.notes.searchRows
import dev.oatmeal.android.nudge.nudgesFor
import dev.oatmeal.android.ui.liveTranscriptText
import org.json.JSONObject
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test
import java.time.ZoneId
import java.time.ZonedDateTime

class LibraryTest {
    @Test fun templates() {
        val t = Wire.templates(
            """[{"id":"standup","name":"Standup","builtin":true,"sections":[{"heading":"Yesterday","guidance":"What got done"}]},
                {"id":7,"name":"Mine","builtin":false,"sections":[]}]""",
        )!!
        assertEquals("standup", t[0].id)
        assertTrue(t[0].builtin)
        assertEquals(TemplateSection("Yesterday", "What got done"), t[0].sections[0])
        assertEquals("7", t[1].id)
        assertEquals("""{"name":"X","sections":[{"heading":"H","guidance":"G"}]}""", Wire.templateBody("X", listOf(TemplateSection("H", "G"))).toString())
        assertNull(Wire.templates("not json"))
    }

    @Test fun recipesFoldersChats() {
        val r = Wire.recipes("""[{"id":"r1","label":"Pitch","prompt":"Turn this into a pitch","builtin":false}]""")!!
        assertEquals("Pitch", r[0].label)
        assertFalse(r[0].builtin)
        val f = Wire.folders("""[{"id":3,"name":"Hiring","count":12}]""")!!
        assertEquals("3", f[0].id)
        assertEquals(12, f[0].count)
        val c = Wire.chats("""[{"id":"c1","title":"TL;DR","note_id":"n1","note_title":"Pricing","updated_at":"2026-12-18T10:00:00-05:00","preview":"Three bullets"},{"id":"c2","title":null,"note_id":null}]""")!!
        assertEquals("Pricing", c[0].noteTitle)
        assertNull(c[1].noteId)
        assertNull(c[1].title)
        val d = Wire.chat("""{"id":"c1","title":"TL;DR","note_id":"n1","turns":[{"role":"user","content":"Hi","at":"x"},{"role":"assistant","content":"Hello"}]}""")!!
        assertEquals(listOf(ChatTurn("user", "Hi"), ChatTurn("assistant", "Hello")), d.turns)
    }

    @Test fun liveAndAsk() {
        val p = Wire.live("""{"id":"r","lines":[{"i":4,"t":61.5,"speaker":"Me","text":"Hi"},{"i":5,"t":63,"speaker":null,"text":"Yo"}],"next":6,"pending":true}""")!!
        assertEquals(6, p.next)
        assertTrue(p.pending)
        assertNull(p.lines[1].speaker)
        assertEquals("[1:01] Me: Hi\n[1:03] Yo", liveTranscriptText(p.lines.reversed()))
        assertEquals("[1:01:01] Them: x", liveTranscriptText(listOf(LiveLine(0, 3661.0, "Them", "x"))))
        assertEquals("c3", Wire.ask("""{"answer":"A","chat_id":"c3"}""")!!.chatId)
        assertNull(Wire.ask("""{"answer":""}"""))
    }

    @Test fun searchFallsBackToTitles() {
        val local = listOf(
            NoteSummary("a", "Pricing review", "done", "2026-12-18T10:00:00-05:00", 60.0, "Pixel"),
            NoteSummary("b", "Hiring sync", "done", "2026-12-17T10:00:00-05:00", 60.0, "Pixel"),
        )
        val offline = searchRows(null, local, "pricing")
        assertEquals(listOf("a"), offline.map { it.id })
        assertNull(offline[0].snippet)
        val remote = searchRows(listOf(SearchHit("b", "Hiring sync", "", "done", null, "designer", "…hire a designer by March…")), local, "designer")
        assertEquals("b", remote[0].id)
        assertEquals("designer", remote[0].match)
        assertTrue(searchRows(emptyList(), local, "pricing").isEmpty())
        val hits = Wire.searchHits("""[{"id":"a","title":"T","started_at":"s","status":"done","folder":2,"match":"q3","snippet":"the Q3 plan"}]""")!!
        assertEquals("2", hits[0].folder)
    }

    @Test fun highlightRanges() {
        assertEquals(listOf(4..5, 13..14), matchRanges("the Q3 plan, q3 again", "q3"))
        assertTrue(matchRanges("abc", null).isEmpty())
    }

    @Test fun summariesReadFolderAndTemplate() {
        val n = NoteSummary.fromJson(JSONObject("""{"id":"x","status":"done","folder":5,"template":"standup","template_used":"standup"}"""))
        assertEquals("5", n.folder)
        assertEquals("standup", n.template)
        val bare = NoteSummary.fromJson(JSONObject("""{"id":"y","status":"done","folder":null}"""))
        assertNull(bare.folder)
        assertEquals("auto", bare.template)
    }

    @Test fun nudgesOnlyForMeetingsAhead() {
        val zone = ZoneId.of("America/New_York")
        val now = ZonedDateTime.of(2026, 12, 18, 9, 0, 0, 0, zone)
        fun e(id: Long, hours: Long) = UpcomingEvent(id, "E$id", now.plusHours(hours), now.plusHours(hours + 1), listOf("Ana"))
        val n = nudgesFor(listOf(e(1, -1), e(2, 2), e(3, 47), e(4, 49)), now)
        assertEquals(listOf("E2", "E3"), n.map { it.title })
        assertEquals(now.plusHours(2).toInstant().toEpochMilli(), n[0].atMillis)
        assertEquals(listOf("Ana"), n[0].attendees)
    }

    @Test fun relativeTimes() {
        assertEquals("just now", relativeTime(0, 3_000))
        assertEquals("12 s ago", relativeTime(0, 12_000))
        assertEquals("3 min ago", relativeTime(0, 180_000))
        assertEquals("2 hr ago", relativeTime(0, 7_200_000))
    }
}
