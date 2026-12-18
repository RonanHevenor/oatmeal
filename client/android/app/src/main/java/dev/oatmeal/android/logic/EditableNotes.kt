package dev.oatmeal.android.logic

enum class LineKind { Title, Heading, Paragraph, Bullet }

/** One editable line of notes. [task]: null = not a task, false = open, true = done. */
data class NoteLine(
    val kind: LineKind,
    val text: String,
    val level: Int = 0,
    val task: Boolean? = null,
    val hashes: Int = 3,
)

/** Notes markdown as a list of separately editable lines, and back. */
object EditableNotes {
    private val bullet = Regex("""^[-*•]\s+(.*)$""")
    private val task = Regex("""^\[( |x|X)]\s*(.*)$""")

    fun parse(md: String): List<NoteLine> {
        val out = ArrayList<NoteLine>()
        for (raw in md.lines()) {
            val line = raw.replace("\t", "    ").trimEnd('\r')
            val t = line.trim()
            if (t.isEmpty() || t == "---") continue
            if (t.startsWith("#")) {
                val n = t.takeWhile { it == '#' }.length
                out += NoteLine(if (n == 1) LineKind.Title else LineKind.Heading, t.drop(n).trim(), hashes = n)
                continue
            }
            val m = bullet.find(t)
            if (m != null) {
                var text = m.groupValues[1]
                var done: Boolean? = null
                task.find(text)?.let {
                    done = it.groupValues[1] != " "
                    text = it.groupValues[2]
                }
                out += NoteLine(LineKind.Bullet, text, (line.takeWhile { it == ' ' }.length / 2).coerceAtMost(3), done)
                continue
            }
            out += NoteLine(LineKind.Paragraph, t)
        }
        return out
    }

    fun serialize(lines: List<NoteLine>): String {
        val sb = StringBuilder()
        var prev: NoteLine? = null
        for (l in lines) {
            if (prev != null) {
                val tight = l.kind == LineKind.Bullet && (prev.kind == LineKind.Bullet || prev.kind == LineKind.Heading)
                sb.append(if (tight) "\n" else "\n\n")
            }
            sb.append(
                when (l.kind) {
                    LineKind.Title -> "# ${l.text}"
                    LineKind.Heading -> "${"#".repeat(l.hashes.coerceIn(2, 6))} ${l.text}"
                    LineKind.Paragraph -> l.text
                    LineKind.Bullet -> "  ".repeat(l.level) + "- " + when (l.task) {
                        null -> ""
                        true -> "[x] "
                        false -> "[ ] "
                    } + l.text
                },
            )
            prev = l
        }
        return if (sb.isEmpty()) "" else sb.append('\n').toString()
    }

    /** Splits line [i] at a typed line break: the rest goes to a new line below, a bullet if this was one. */
    fun splitAt(lines: List<NoteLine>, i: Int, before: String, after: String): List<NoteLine> {
        val cur = lines[i]
        val next = if (cur.kind == LineKind.Bullet) {
            NoteLine(LineKind.Bullet, after, cur.level, if (cur.task != null) false else null)
        } else {
            NoteLine(LineKind.Paragraph, after)
        }
        return lines.toMutableList().apply {
            set(i, cur.copy(text = before))
            add(i + 1, next)
        }
    }
}

/**
 * Who wrote a line: the user if it closely matches a line of their own notes, or if it isn't in what the AI
 * wrote; otherwise the AI. With no AI copy to compare against, only matches with the user's notes count.
 */
class Authorship(aiNotes: String?, userNotes: String?) {
    private val ai: Set<String>? = aiNotes?.let { md -> md.lines().map(::normalize).filter { it.isNotEmpty() }.toSet() }
    private val user: List<String> = userNotes.orEmpty().lines().map(::normalize).filter { it.isNotEmpty() }

    fun isUser(text: String): Boolean {
        val n = normalize(text)
        if (n.isEmpty()) return true
        if (user.any { similar(it, n) }) return true
        return ai != null && n !in ai
    }

    companion object {
        private val marker = Regex("""^\s*(#+|[-*•]|\d+[.)])\s+""")
        private val taskBox = Regex("""^\[( |x|X)]\s*""")

        fun normalize(s: String): String {
            var t = s.trim()
            t = marker.replace(t, "")
            t = taskBox.replace(t, "")
            t = t.lowercase().replace(Regex("""[*_`~]"""), "")
            t = t.replace(Regex("""[^\p{L}\p{N}\s]"""), " ")
            return t.replace(Regex("""\s+"""), " ").trim()
        }

        fun similar(a: String, b: String): Boolean {
            if (a == b) return true
            val (short, long) = if (a.length <= b.length) a to b else b to a
            if (short.length >= 8 && long.contains(short)) return true
            val ta = a.split(' ').toSet()
            val tb = b.split(' ').toSet()
            if (ta.size < 2 || tb.size < 2) return false
            val inter = ta.intersect(tb).size.toDouble()
            return inter / (ta.size + tb.size - inter) >= 0.6
        }
    }
}
