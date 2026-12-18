package dev.oatmeal.android

import dev.oatmeal.android.logic.Authorship
import dev.oatmeal.android.logic.EditableNotes
import dev.oatmeal.android.logic.LineKind
import dev.oatmeal.android.logic.NoteLine
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

class EditableNotesTest {
    private val md = """
        # Pricing review

        Agreed to test usage pricing.

        ### Decisions
        - Launch **beta** in January
          - Existing customers stay
        - [ ] Priya drafts copy
        - [x] Ronan shares export
    """.trimIndent() + "\n"

    @Test fun eachLineIsItsOwnBlock() {
        val lines = EditableNotes.parse(md)
        assertEquals(
            listOf(
                NoteLine(LineKind.Title, "Pricing review", hashes = 1),
                NoteLine(LineKind.Paragraph, "Agreed to test usage pricing."),
                NoteLine(LineKind.Heading, "Decisions", hashes = 3),
                NoteLine(LineKind.Bullet, "Launch **beta** in January"),
                NoteLine(LineKind.Bullet, "Existing customers stay", level = 1),
                NoteLine(LineKind.Bullet, "Priya drafts copy", task = false),
                NoteLine(LineKind.Bullet, "Ronan shares export", task = true),
            ),
            lines,
        )
    }

    @Test fun roundTrips() {
        assertEquals(md, EditableNotes.serialize(EditableNotes.parse(md)))
    }

    @Test fun enterOnABulletAddsABulletBelow() {
        val lines = EditableNotes.parse(md)
        val split = EditableNotes.splitAt(lines, 4, "Existing customers", " stay")
        assertEquals(NoteLine(LineKind.Bullet, "Existing customers", level = 1), split[4])
        assertEquals(NoteLine(LineKind.Bullet, " stay", level = 1), split[5])
        val task = EditableNotes.splitAt(lines, 6, "Ronan shares export", "")
        assertEquals(NoteLine(LineKind.Bullet, "", task = false), task[7])
        val para = EditableNotes.splitAt(lines, 1, "Agreed.", "More")
        assertEquals(NoteLine(LineKind.Paragraph, "More"), para[2])
    }

    @Test fun authorship() {
        val ai = "### Decisions\n- Launch beta in January\n- Drop the annual discount to 15%\n"
        val user = "ask about annual discount\nMarcus owns revenue model"
        val a = Authorship(ai, user)
        // In the AI's notes: grey.
        assertFalse(a.isUser("Launch **beta** in January"))
        assertFalse(a.isUser("Decisions"))
        // Not in the AI's notes: the user wrote it.
        assertTrue(a.isUser("Call Sam tomorrow"))
        // In the AI's notes but close to a line of the user's own: the user's.
        val b = Authorship("- Marcus owns the revenue model\n", user)
        assertTrue(b.isUser("Marcus owns the revenue model"))
        // No AI copy: only matches with the user's notes count.
        val c = Authorship(null, user)
        assertTrue(c.isUser("Ask about the annual discount"))
        assertFalse(c.isUser("Launch beta in January"))
    }

    @Test fun normalizeIgnoresMarkupAndCase() {
        assertEquals("launch beta in january", Authorship.normalize("- [x] Launch **Beta** in January!"))
        assertEquals("decisions", Authorship.normalize("### Decisions"))
        assertTrue(Authorship.similar("ask about annual discount", "ask about the annual discount"))
        assertFalse(Authorship.similar("ship it", "hire a designer"))
    }
}
