package dev.oatmeal.android

import dev.oatmeal.android.data.PendingRecording
import dev.oatmeal.android.data.PendingStore
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Rule
import org.junit.Test
import org.junit.rules.TemporaryFolder

class PendingStoreTest {
    @get:Rule val tmp = TemporaryFolder()

    private fun rec(id: String) = PendingRecording(id, "$id.m4a", "2026-12-17T21:00:00.000-05:00", 12.5, "Pixel 9")

    @Test fun survivesARestart() {
        val dir = tmp.newFolder()
        val a = PendingStore(dir)
        a.add(rec("one"))
        a.add(rec("two"))
        a.markUploaded("one", 1000L)
        val b = PendingStore(dir)
        assertEquals(listOf("one", "two"), b.all().map { it.id })
        assertEquals(listOf("two"), b.pending().map { it.id })
        assertEquals(1000L, b.all().first().uploadedAtMillis)
        assertEquals(12.5, b.all()[1].durationSec, 0.0)
        assertEquals("2026-12-17T21:00:00.000-05:00", b.all()[1].startedAt)
    }

    @Test fun addingTheSameIdReplaces() {
        val s = PendingStore(tmp.newFolder())
        s.add(rec("x"))
        s.add(rec("x").copy(durationSec = 3.0))
        assertEquals(1, s.all().size)
        assertEquals(3.0, s.all()[0].durationSec, 0.0)
    }

    @Test fun pruneDeletesAudioSevenDaysAfterUpload() {
        val dir = tmp.newFolder()
        val s = PendingStore(dir)
        listOf("old", "fresh", "waiting").forEach { s.add(rec(it)); s.fileFor(rec(it)).writeText("aac") }
        val day = 24L * 60 * 60 * 1000
        val now = 100 * day
        s.markUploaded("old", now - 7 * day)
        s.markUploaded("fresh", now - 6 * day)
        s.prune(now)
        assertEquals(listOf("fresh", "waiting"), s.all().map { it.id })
        assertFalse(s.fileFor(rec("old")).exists())
        assertTrue(s.fileFor(rec("fresh")).exists())
    }

    @Test fun pruneDropsEntriesWhoseAudioIsGone() {
        val s = PendingStore(tmp.newFolder())
        s.add(rec("ghost"))
        s.prune(0L)
        assertTrue(s.all().isEmpty())
    }

    @Test fun corruptIndexStartsEmpty() {
        val dir = tmp.newFolder()
        java.io.File(dir, "recordings.json").writeText("{not json")
        assertTrue(PendingStore(dir).all().isEmpty())
    }

    @Test fun draftFieldsSurviveARestart() {
        val dir = tmp.newFolder()
        PendingStore(dir).add(rec("d").copy(title = "Sync", attendees = listOf("Ana", "Ben"), userNotes = "- one"))
        PendingStore(dir).add(rec("plain"))
        val all = PendingStore(dir).all()
        assertEquals("Sync", all[0].title)
        assertEquals(listOf("Ana", "Ben"), all[0].attendees)
        assertEquals("- one", all[0].userNotes)
        assertEquals(null, all[1].title)
        assertTrue(all[1].attendees.isEmpty())
    }
}
