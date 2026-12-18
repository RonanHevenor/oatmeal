package dev.oatmeal.android.ui

import androidx.activity.compose.BackHandler
import androidx.compose.foundation.Canvas
import androidx.compose.foundation.text.BasicTextField
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateListOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
import androidx.compose.ui.focus.FocusRequester
import androidx.compose.ui.focus.focusRequester
import androidx.compose.ui.input.key.Key
import androidx.compose.ui.input.key.KeyEventType
import androidx.compose.ui.input.key.key
import androidx.compose.ui.input.key.onPreviewKeyEvent
import androidx.compose.ui.input.key.type
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.SolidColor
import androidx.compose.ui.text.TextRange
import androidx.compose.ui.text.input.TextFieldValue
import dev.oatmeal.android.logic.Authorship
import dev.oatmeal.android.logic.EditableNotes
import dev.oatmeal.android.logic.LineKind
import dev.oatmeal.android.logic.NoteLine
import kotlinx.coroutines.delay
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.BasicText
import androidx.compose.foundation.text.selection.SelectionContainer
import androidx.compose.runtime.Composable
import androidx.compose.runtime.remember
import androidx.compose.ui.Modifier
import androidx.compose.ui.geometry.CornerRadius
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.geometry.Size
import androidx.compose.ui.graphics.Path
import androidx.compose.ui.graphics.StrokeCap
import androidx.compose.ui.graphics.StrokeJoin
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.ui.text.AnnotatedString
import androidx.compose.ui.text.SpanStyle
import androidx.compose.ui.text.buildAnnotatedString
import androidx.compose.ui.text.font.FontStyle
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextDecoration
import androidx.compose.ui.text.withStyle
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.em
import androidx.compose.ui.unit.sp
import dev.oatmeal.android.logic.NoteBlock
import dev.oatmeal.android.logic.NoteMarkdown
import dev.oatmeal.android.logic.Speaker
import dev.oatmeal.android.logic.Transcript

private fun inline(s: String): AnnotatedString = buildAnnotatedString {
    for (run in NoteMarkdown.inline(s)) {
        withStyle(
            SpanStyle(
                fontWeight = if (run.bold) FontWeight.SemiBold else null,
                fontStyle = if (run.italic) FontStyle.Italic else null,
            ),
        ) { append(run.text) }
    }
}

/** Notes markdown as the app shows it. */
@Composable
fun NoteBody(markdown: String, modifier: Modifier = Modifier) {
    val blocks = remember(markdown) { NoteMarkdown.parse(markdown).filterNot { it is NoteBlock.Title } }
    SelectionContainer(modifier) {
        Column(Modifier.fillMaxWidth()) {
            var prev: NoteBlock? = null
            for (b in blocks) {
                val top = when {
                    prev == null -> 0.dp
                    b is NoteBlock.Heading -> 26.dp
                    prev is NoteBlock.Heading -> 8.dp
                    else -> 6.dp
                }
                Spacer(Modifier.height(top))
                when (b) {
                    is NoteBlock.Paragraph -> BasicText(inline(b.text), style = NotesTheme.body(16, NotesTheme.ink2, line = 24.sp))
                    is NoteBlock.Heading -> BasicText(inline(b.text), style = NotesTheme.body(17, NotesTheme.ink, FontWeight.SemiBold, 24.sp))
                    is NoteBlock.Bullet -> BulletRow(b)
                    is NoteBlock.Title -> Unit
                }
                prev = b
            }
        }
    }
}

@Composable
private fun BulletRow(b: NoteBlock.Bullet) {
    val color = if (b.level == 0) NotesTheme.ink else NotesTheme.ink2
    val done = b.task == true
    Row(Modifier.padding(start = (b.level * 20).dp)) {
        Canvas(Modifier.size(16.dp, 24.dp)) {
            val cy = size.height / 2f - 1.dp.toPx()
            when {
                b.task != null -> {
                    val s = 15.dp.toPx()
                    val tl = Offset(0f, cy - s / 2f)
                    if (done) drawRoundRect(NotesTheme.accentFill, tl, Size(s, s), CornerRadius(4.dp.toPx()))
                    val w = 1.2.dp.toPx()
                    drawRoundRect(
                        if (done) NotesTheme.accent else NotesTheme.ink3,
                        Offset(tl.x + w / 2, tl.y + w / 2),
                        Size(s - w, s - w),
                        CornerRadius(4.dp.toPx()),
                        style = Stroke(w),
                    )
                    if (done) {
                        val u = s / 16f
                        val tick = Path().apply {
                            moveTo(tl.x + 4.2f * u, tl.y + 8.3f * u)
                            lineTo(tl.x + 6.8f * u, tl.y + 10.8f * u)
                            lineTo(tl.x + 11.8f * u, tl.y + 5.4f * u)
                        }
                        drawPath(tick, NotesTheme.accentInk, style = Stroke(1.5f * u, cap = StrokeCap.Round, join = StrokeJoin.Round))
                    }
                }
                b.level == 0 -> drawCircle(color, 2.5.dp.toPx(), Offset(size.width / 2f, cy))
                else -> drawCircle(color, 2.dp.toPx(), Offset(size.width / 2f, cy), style = Stroke(1.dp.toPx()))
            }
        }
        Spacer(Modifier.width(10.dp))
        BasicText(
            inline(b.text),
            style = NotesTheme.body(16, if (done) NotesTheme.ink3 else color, line = 24.sp)
                .copy(textDecoration = if (done) TextDecoration.LineThrough else null),
        )
    }
}

@Composable
fun TranscriptBody(text: String) {
    val bubbles = remember(text) { Transcript.bubbles(Transcript.parse(text)) }
    SelectionContainer {
        Column(Modifier.fillMaxWidth(), verticalArrangement = Arrangement.spacedBy(8.dp)) {
            for (b in bubbles) {
                Row {
                    BasicText(b.time, style = NotesTheme.mono, modifier = Modifier.width(48.dp).padding(top = 9.dp))
                    Column(
                        Modifier
                            .weight(1f)
                            .background(if (b.speaker == Speaker.Me) NotesTheme.accentFill else NotesTheme.soft, RoundedCornerShape(10.dp))
                            .padding(horizontal = 12.dp, vertical = 9.dp),
                        verticalArrangement = Arrangement.spacedBy(4.dp),
                    ) {
                        b.speaker?.let { who ->
                            BasicText(
                                if (who == Speaker.Me) "ME" else "THEM",
                                style = NotesTheme.body(11, if (who == Speaker.Me) NotesTheme.accentInk else NotesTheme.ink3, FontWeight.SemiBold, 14.sp, 0.06.em),
                            )
                        }
                        BasicText(b.text, style = NotesTheme.body(15, NotesTheme.ink, line = 22.sp))
                    }
                }
            }
        }
    }
}

private val USER_INK = Color(0xFF292929)
private val AI_INK = Color(0xFF72726E)

/**
 * Notes you can edit line by line: tap a line to edit it in place. Enter on a bullet adds one below, an emptied
 * line goes away, and changes are saved about a second after typing stops. Your lines are dark, the AI's grey.
 */
@Composable
fun EditableNoteBody(
    noteId: String,
    markdown: String,
    aiNotes: String?,
    userNotes: String?,
    onSave: (String) -> Unit,
    modifier: Modifier = Modifier,
) {
    val lines = remember(noteId) { mutableStateListOf<NoteLine>().apply { addAll(EditableNotes.parse(markdown)) } }
    var editing by remember(noteId) { mutableStateOf<Int?>(null) }
    var field by remember(noteId) { mutableStateOf(TextFieldValue()) }
    var version by remember(noteId) { mutableIntStateOf(0) }
    var saved by remember(noteId) { mutableStateOf(markdown) }
    val authorship = remember(aiNotes, userNotes) { Authorship(aiNotes, userNotes) }
    val focus = remember { FocusRequester() }

    // Take in changes from the server (a regenerate, another device) while nothing is being edited here.
    LaunchedEffect(markdown) {
        if (editing == null && markdown != saved) {
            lines.clear()
            lines.addAll(EditableNotes.parse(markdown))
            saved = markdown
        }
    }
    LaunchedEffect(version) {
        if (version == 0) return@LaunchedEffect
        delay(1_000)
        val md = EditableNotes.serialize(lines)
        if (md != saved) {
            saved = md
            onSave(md)
        }
    }

    fun stopEditing(): Int? {
        val i = editing ?: return null
        editing = null
        if (i < lines.size && lines[i].text.isBlank()) {
            lines.removeAt(i)
            version++
            return i
        }
        return null
    }

    fun startEditing(i: Int) {
        if (editing == i) return
        val removed = stopEditing()
        val j = if (removed != null && removed < i) i - 1 else i
        if (j !in lines.indices) return
        editing = j
        field = TextFieldValue(lines[j].text, TextRange(lines[j].text.length))
    }

    BackHandler(enabled = editing != null) { stopEditing() }

    Column(modifier.fillMaxWidth()) {
        var prev: NoteLine? = null
        lines.forEachIndexed { i, l ->
            if (l.kind == LineKind.Title) return@forEachIndexed
            val top = when {
                prev == null -> 0.dp
                l.kind == LineKind.Heading -> 26.dp
                prev?.kind == LineKind.Heading -> 8.dp
                l.kind == LineKind.Paragraph || prev?.kind == LineKind.Paragraph -> 10.dp
                else -> 6.dp
            }
            Spacer(Modifier.height(top))
            val ink = if (authorship.isUser(l.text)) USER_INK else AI_INK
            val style = when (l.kind) {
                LineKind.Heading -> NotesTheme.body(17, ink, FontWeight.SemiBold, 24.sp)
                else -> NotesTheme.body(16, ink, line = 24.sp)
            }.copy(textDecoration = if (l.task == true) TextDecoration.LineThrough else null)
            Row(
                Modifier
                    .fillMaxWidth()
                    .padding(start = if (l.kind == LineKind.Bullet) (l.level * 20).dp else 0.dp)
                    .then(if (editing == i) Modifier else Modifier.pressable(pressedAlpha = 0.7f) { startEditing(i) }),
            ) {
                if (l.kind == LineKind.Bullet) {
                    Marker(l, ink)
                    Spacer(Modifier.width(10.dp))
                }
                if (editing == i) {
                    LaunchedEffect(i) { focus.requestFocus() }
                    fun split(text: String, at: Int) {
                        val before = text.substring(0, at)
                        val after = text.substring(at).removePrefix("\n").replace("\n", "")
                        val next = EditableNotes.splitAt(lines, i, before, after)
                        lines.clear()
                        lines.addAll(next)
                        editing = i + 1
                        field = TextFieldValue(after, TextRange(0))
                        version++
                    }
                    BasicTextField(
                        field,
                        { v ->
                            val nl = v.text.indexOf('\n')
                            if (nl >= 0) {
                                split(v.text, nl)
                            } else {
                                field = v
                                lines[i] = lines[i].copy(text = v.text)
                                version++
                            }
                        },
                        Modifier
                            .weight(1f)
                            .focusRequester(focus)
                            .onPreviewKeyEvent { e ->
                                if (e.key != Key.Enter && e.key != Key.NumPadEnter) return@onPreviewKeyEvent false
                                if (e.type == KeyEventType.KeyDown) split(field.text, field.selection.start)
                                true
                            },
                        textStyle = style,
                        cursorBrush = SolidColor(NotesTheme.accent),
                    )
                } else {
                    BasicText(inline(l.text), style = style, modifier = Modifier.weight(1f))
                }
            }
            prev = l
        }
    }
}

@Composable
private fun Marker(l: NoteLine, color: Color) {
    Canvas(Modifier.size(16.dp, 24.dp)) {
        val cy = size.height / 2f - 1.dp.toPx()
        when {
            l.task != null -> {
                val s = 15.dp.toPx()
                val tl = Offset(0f, cy - s / 2f)
                if (l.task) drawRoundRect(NotesTheme.accentFill, tl, Size(s, s), CornerRadius(4.dp.toPx()))
                val w = 1.2.dp.toPx()
                drawRoundRect(if (l.task) NotesTheme.accent else color, Offset(tl.x + w / 2, tl.y + w / 2), Size(s - w, s - w), CornerRadius(4.dp.toPx()), style = Stroke(w))
                if (l.task) {
                    val u = s / 16f
                    val tick = Path().apply {
                        moveTo(tl.x + 4.2f * u, tl.y + 8.3f * u)
                        lineTo(tl.x + 6.8f * u, tl.y + 10.8f * u)
                        lineTo(tl.x + 11.8f * u, tl.y + 5.4f * u)
                    }
                    drawPath(tick, NotesTheme.accentInk, style = Stroke(1.5f * u, cap = StrokeCap.Round, join = StrokeJoin.Round))
                }
            }
            l.level == 0 -> drawCircle(color, 2.5.dp.toPx(), Offset(size.width / 2f, cy))
            else -> drawCircle(color, 2.dp.toPx(), Offset(size.width / 2f, cy), style = Stroke(1.dp.toPx()))
        }
    }
}
