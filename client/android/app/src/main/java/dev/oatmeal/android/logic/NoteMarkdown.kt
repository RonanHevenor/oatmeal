package dev.oatmeal.android.logic

/** The Markdown subset the server writes: "# title", "### heading", paragraphs, nested "-" bullets, tasks. */
sealed interface NoteBlock {
    data class Title(val text: String) : NoteBlock
    data class Heading(val text: String) : NoteBlock
    data class Paragraph(val text: String) : NoteBlock

    /** [task]: null = plain bullet, false = open, true = done. */
    data class Bullet(val level: Int, val text: String, val task: Boolean? = null) : NoteBlock
}

/** A run of inline text with its emphasis. */
data class InlineRun(val text: String, val bold: Boolean = false, val italic: Boolean = false)

object NoteMarkdown {
    private val bullet = Regex("""^[-*•]\s+(.*)$""")
    private val task = Regex("""^\[( |x|X)]\s*(.*)$""")

    fun parse(md: String): List<NoteBlock> {
        val out = ArrayList<NoteBlock>()
        val paragraph = ArrayList<String>()
        fun flush() {
            if (paragraph.isNotEmpty()) {
                out += NoteBlock.Paragraph(paragraph.joinToString(" "))
                paragraph.clear()
            }
        }
        for (raw in md.lines()) {
            val line = raw.replace("\t", "    ").trimEnd('\r')
            val trimmed = line.trim()
            if (trimmed.isEmpty() || trimmed == "---") {
                flush()
                continue
            }
            if (trimmed.startsWith("#")) {
                flush()
                val hashes = trimmed.takeWhile { it == '#' }.length
                val text = trimmed.drop(hashes).trim()
                out += if (hashes == 1) NoteBlock.Title(text) else NoteBlock.Heading(text)
                continue
            }
            val m = bullet.find(trimmed)
            if (m != null) {
                flush()
                val indent = line.takeWhile { it == ' ' }.length
                var text = m.groupValues[1]
                var done: Boolean? = null
                task.find(text)?.let {
                    done = it.groupValues[1] != " "
                    text = it.groupValues[2]
                }
                out += NoteBlock.Bullet(level = (indent / 2).coerceAtMost(3), text = text, task = done)
                continue
            }
            paragraph += trimmed
        }
        flush()
        return out
    }

    /** `**bold**`, `__bold__`, `*italic*`, `_italic_`; anything unmatched stays literal. */
    fun inline(s: String): List<InlineRun> {
        val out = ArrayList<InlineRun>()
        val buf = StringBuilder()
        var bold = false
        var italic = false
        fun emit() {
            if (buf.isNotEmpty()) {
                val last = out.lastOrNull()
                if (last != null && last.bold == bold && last.italic == italic) {
                    out[out.size - 1] = last.copy(text = last.text + buf)
                } else {
                    out += InlineRun(buf.toString(), bold, italic)
                }
                buf.clear()
            }
        }
        var i = 0
        while (i < s.length) {
            val c = s[i]
            val double = i + 1 < s.length && s[i + 1] == c
            when {
                (c == '*' || c == '_') && double && (bold || s.indexOf("$c$c", i + 2) > i + 2) -> {
                    emit(); bold = !bold; i += 2
                }
                c == '*' && (italic || closes(s, i, '*')) -> {
                    emit(); italic = !italic; i += 1
                }
                c == '_' && (italic || (isBoundary(s, i - 1) && closes(s, i, '_'))) -> {
                    emit(); italic = !italic; i += 1
                }
                else -> {
                    buf.append(c); i += 1
                }
            }
        }
        emit()
        return out
    }

    private fun closes(s: String, at: Int, c: Char): Boolean {
        if (at + 1 >= s.length || s[at + 1].isWhitespace()) return false
        val end = s.indexOf(c, at + 1)
        return end > at + 1 && !s[end - 1].isWhitespace()
    }

    private fun isBoundary(s: String, i: Int) = i < 0 || !s[i].isLetterOrDigit()
}

enum class Speaker { Me, Them }

/** One transcript line, `[m:ss] Me: text`, or a merged run of them. */
data class TranscriptLine(val time: String, val speaker: Speaker?, val text: String)

object Transcript {
    private val line = Regex("""^\[([\d:]+)]\s*(?:(Me|Them):\s*)?(.*)$""")

    fun parse(transcript: String): List<TranscriptLine> = transcript.lines()
        .filter { it.isNotBlank() }
        .map { raw ->
            val m = line.find(raw.trim())
            if (m == null) {
                TranscriptLine("", null, raw.trim())
            } else {
                val who = when (m.groupValues[2]) {
                    "Me" -> Speaker.Me
                    "Them" -> Speaker.Them
                    else -> null
                }
                TranscriptLine(m.groupValues[1], who, m.groupValues[3])
            }
        }

    /** Consecutive lines from the same speaker merge into one bubble that keeps the first timestamp. */
    fun bubbles(lines: List<TranscriptLine>): List<TranscriptLine> {
        val out = ArrayList<TranscriptLine>()
        for (l in lines) {
            val last = out.lastOrNull()
            if (last != null && l.speaker != null && last.speaker == l.speaker) {
                out[out.size - 1] = last.copy(text = last.text + " " + l.text)
            } else {
                out += l
            }
        }
        return out
    }
}
