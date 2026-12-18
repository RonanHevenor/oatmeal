package dev.oatmeal.android

import dev.oatmeal.android.logic.InlineRun
import dev.oatmeal.android.logic.NoteBlock
import dev.oatmeal.android.logic.NoteDates
import dev.oatmeal.android.logic.NoteMarkdown
import dev.oatmeal.android.logic.Speaker
import dev.oatmeal.android.logic.Transcript
import dev.oatmeal.android.logic.TranscriptLine
import dev.oatmeal.android.notes.NoteSummary
import dev.oatmeal.android.notes.groupNotes
import dev.oatmeal.android.notes.searchNotes
import dev.oatmeal.android.logic.attendeeText
import dev.oatmeal.android.data.PendingRecording
import org.junit.Assert.assertEquals
import org.junit.Test
import java.time.LocalDate
import java.time.ZoneId

class NotesLogicTest {
    @Test fun parsesTheServerSubset() {
        val md = """
            # Weekly sync
            
            Quick check-in on the launch and
            hiring.
            
            ---
            
            ### Launch
            - Ship **beta** Friday
              - QA owns the checklist
                - Smoke tests
            - [ ] Email the list
            - [x] Book the room
            * Star bullet
            
            ## Other
        """.trimIndent()
        assertEquals(
            listOf(
                NoteBlock.Title("Weekly sync"),
                NoteBlock.Paragraph("Quick check-in on the launch and hiring."),
                NoteBlock.Heading("Launch"),
                NoteBlock.Bullet(0, "Ship **beta** Friday"),
                NoteBlock.Bullet(1, "QA owns the checklist"),
                NoteBlock.Bullet(2, "Smoke tests"),
                NoteBlock.Bullet(0, "Email the list", task = false),
                NoteBlock.Bullet(0, "Book the room", task = true),
                NoteBlock.Bullet(0, "Star bullet"),
                NoteBlock.Heading("Other"),
            ),
            NoteMarkdown.parse(md),
        )
    }

    @Test fun tabsIndentAndLevelsCap() {
        val blocks = NoteMarkdown.parse("\t- a\n          - deep")
        assertEquals(NoteBlock.Bullet(2, "a"), blocks[0])
        assertEquals(NoteBlock.Bullet(3, "deep"), blocks[1])
    }

    @Test fun inlineEmphasis() {
        assertEquals(
            listOf(InlineRun("Ship "), InlineRun("beta", bold = true), InlineRun(" on "), InlineRun("Friday", italic = true)),
            NoteMarkdown.inline("Ship **beta** on *Friday*"),
        )
        assertEquals(listOf(InlineRun("2 * 3 = 6 and snake_case_name")), NoteMarkdown.inline("2 * 3 = 6 and snake_case_name"))
        assertEquals(listOf(InlineRun("a **b")), NoteMarkdown.inline("a **b"))
    }

    @Test fun transcriptLinesAndBubbles() {
        val text = """
            [0:00] Me: Hi there.
            [0:04] Me: Can you hear me?
            [0:07] Them: Yes, loud and clear.
            [0:12] Them: Let's start.
            [0:15] Me: Great.
            [1:02:03] Them: Past an hour.
        """.trimIndent()
        val lines = Transcript.parse(text)
        assertEquals(TranscriptLine("0:00", Speaker.Me, "Hi there."), lines[0])
        assertEquals(TranscriptLine("1:02:03", Speaker.Them, "Past an hour."), lines[5])
        val b = Transcript.bubbles(lines)
        assertEquals(
            listOf(
                TranscriptLine("0:00", Speaker.Me, "Hi there. Can you hear me?"),
                TranscriptLine("0:07", Speaker.Them, "Yes, loud and clear. Let's start."),
                TranscriptLine("0:15", Speaker.Me, "Great."),
                TranscriptLine("1:02:03", Speaker.Them, "Past an hour."),
            ),
            b,
        )
    }

    @Test fun singleTrackLinesDoNotMerge() {
        val b = Transcript.bubbles(Transcript.parse("[0:00] One.\n[0:03] Two.\nstray"))
        assertEquals(3, b.size)
        assertEquals(TranscriptLine("0:03", null, "Two."), b[1])
        assertEquals(TranscriptLine("", null, "stray"), b[2])
    }

    @Test fun dayLabels() {
        val today = LocalDate.of(2026, 12, 17) // Thursday
        assertEquals("Today", NoteDates.dayLabel(today, today))
        assertEquals("Yesterday", NoteDates.dayLabel(today.minusDays(1), today))
        assertEquals("Monday", NoteDates.dayLabel(today.minusDays(3), today))
        assertEquals("Friday", NoteDates.dayLabel(today.minusDays(6), today))
        assertEquals("Thu Dec 10", NoteDates.dayLabel(today.minusDays(7), today))
        assertEquals("Tue Dec 8", NoteDates.dayLabel(LocalDate.of(2026, 12, 8), today))
        assertEquals("Dec 8 2025", NoteDates.dayLabel(LocalDate.of(2025, 12, 8), today))
        assertEquals("Tomorrow", NoteDates.dayLabel(today.plusDays(1), today))
        assertEquals("Saturday", NoteDates.dayLabel(today.plusDays(2), today))
    }

    @Test fun timesAndLengths() {
        val d = NoteDates.parse("2026-12-17T15:43:10.512-05:00", ZoneId.of("America/New_York"))!!
        assertEquals("3:43 PM", NoteDates.time(d))
        assertEquals("1 min", NoteDates.length(42.0))
        assertEquals("34 min", NoteDates.length(34 * 60.0 + 20))
        assertEquals("1 hr 5 min", NoteDates.length(65 * 60.0))
    }

    @Test fun groupsByDayWithWaitingAtTopOfToday() {
        val zone = ZoneId.of("America/New_York")
        val today = LocalDate.of(2026, 12, 17)
        fun n(id: String, at: String, status: String = "done") = NoteSummary(id, id, status, at, 60.0, "Pixel")
        val items = listOf(
            n("a", "2026-12-17T09:00:00-05:00"),
            n("b", "2026-12-17T14:00:00-05:00"),
            n("c", "2026-12-16T10:00:00-05:00"),
            n("d", "2026-12-01T10:00:00-05:00"),
        )
        val waiting = listOf(n("w", "2026-12-17T08:00:00-05:00", "pending"), n("b", "2026-12-17T14:00:00-05:00", "pending"))
        val days = groupNotes(items, waiting, today, zone)
        assertEquals(listOf("Today", "Yesterday", "Tue Dec 1"), days.map { it.label })
        assertEquals(listOf("w", "b", "a"), days[0].items.map { it.id })
        assertEquals(listOf("c"), days[1].items.map { it.id })
    }

    @Test fun dayAndTimeAndMonth() {
        val zone = ZoneId.of("America/New_York")
        val d = NoteDates.parse("2026-12-18T00:14:00-05:00", zone)!!
        assertEquals("Today, 12:14 AM", NoteDates.dayAndTime(d, LocalDate.of(2026, 12, 18)))
        assertEquals("Yesterday, 12:14 AM", NoteDates.dayAndTime(d, LocalDate.of(2026, 12, 19)))
        assertEquals("DEC", NoteDates.monthShort(d))
    }

    @Test fun attendeeTexts() {
        assertEquals("", attendeeText(emptyList()))
        assertEquals("Ana", attendeeText(listOf("Ana")))
        assertEquals("Ana, Ben", attendeeText(listOf("Ana", "Ben")))
        assertEquals("Ana +2", attendeeText(listOf("Ana", "Ben", "Cy")))
    }

    @Test fun searchMatchesTitlesAndAttendees() {
        val a = NoteSummary("a", "Weekly Sync", "done", "2026-12-17T09:00:00-05:00", 60.0, "Pixel", listOf("Priya Shah"))
        val b = NoteSummary("b", null, "done", "2026-12-17T10:00:00-05:00", 60.0, "Pixel")
        assertEquals(listOf(a, b), searchNotes(listOf(a, b), "  "))
        assertEquals(listOf(a), searchNotes(listOf(a, b), "sync"))
        assertEquals(listOf(a), searchNotes(listOf(a, b), "PRIYA"))
        assertEquals(emptyList<NoteSummary>(), searchNotes(listOf(a, b), "zzz"))
    }

    @Test fun summaryReadsAttendeesAndUserNotes() {
        val o = org.json.JSONObject(
            """{"id":"x","title":"Sync","status":"done","started_at":"2026-12-17T09:00:00-05:00","duration":12.5,
               "device":"Pixel","attendees":["Ana","Ben"],"user_notes":"- ask about Q3"}""",
        )
        val n = NoteSummary.fromJson(o)
        assertEquals(listOf("Ana", "Ben"), n.attendees)
        assertEquals("- ask about Q3", n.userNotes)
        val bare = NoteSummary.fromJson(org.json.JSONObject("""{"id":"y","status":"queued"}"""))
        assertEquals(emptyList<String>(), bare.attendees)
        assertEquals(null, bare.userNotes)
    }

    @Test fun pendingCarriesTheDraft() {
        val p = PendingRecording("p", "p.m4a", "2026-12-17T09:00:00-05:00", 30.0, "Pixel", null, "Design review", listOf("Ana"), "notes")
        val n = NoteSummary.fromPending(p)
        assertEquals("Design review", n.title)
        assertEquals(listOf("Ana"), n.attendees)
        assertEquals("notes", n.userNotes)
        assertEquals("pending", n.status)
    }
}
