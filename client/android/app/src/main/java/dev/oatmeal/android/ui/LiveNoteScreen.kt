package dev.oatmeal.android.ui

import android.os.SystemClock
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.fillMaxHeight
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.rememberLazyListState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.BottomSheetDefaults
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.ModalBottomSheet
import androidx.compose.material3.rememberModalBottomSheetState
import androidx.compose.runtime.mutableStateListOf
import androidx.compose.runtime.mutableStateOf
import dev.oatmeal.android.net.LiveLine
import dev.oatmeal.android.net.LivePage
import androidx.compose.foundation.layout.ExperimentalLayoutApi
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.height
import androidx.compose.material.icons.rounded.AutoAwesome
import dev.oatmeal.android.net.NoteTemplate
import dev.oatmeal.android.net.WHAT_DID_I_MISS
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.imePadding
import androidx.compose.foundation.layout.navigationBarsPadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.statusBarsPadding
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.text.BasicText
import androidx.compose.foundation.text.BasicTextField
import androidx.compose.foundation.text.KeyboardActions
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.outlined.CalendarToday
import androidx.compose.material.icons.outlined.People
import androidx.compose.material.icons.rounded.ArrowBackIosNew
import androidx.compose.material.icons.rounded.Pause
import androidx.compose.material.icons.rounded.PlayArrow
import androidx.compose.material3.Icon
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableLongStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.focus.FocusRequester
import androidx.compose.ui.focus.focusRequester
import androidx.compose.ui.graphics.SolidColor
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.ImeAction
import androidx.compose.ui.text.input.KeyboardCapitalization
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import dev.oatmeal.android.logic.NoteDates
import dev.oatmeal.android.logic.attendeeText
import dev.oatmeal.android.logic.formatElapsed
import dev.oatmeal.android.record.Draft
import dev.oatmeal.android.record.LiveSession
import kotlinx.coroutines.delay
import java.time.LocalDate

/** The note while it records: title, chips, your own notes, and the recording bar. */
@Composable
fun LiveNoteScreen(
    session: LiveSession,
    draft: Draft,
    onDraft: ((Draft) -> Draft) -> Unit,
    onBack: () -> Unit,
    onTogglePause: () -> Unit,
    onEnd: () -> Unit,
    templates: List<NoteTemplate>,
    onEditTemplates: () -> Unit,
    onAsk: (String?) -> Unit,
    onTranscript: () -> Unit,
) {
    val notesFocus = remember { FocusRequester() }
    Column(
        Modifier
            .fillMaxSize()
            .background(NotesTheme.surface)
            .statusBarsPadding()
            .navigationBarsPadding()
            .imePadding(),
    ) {
        Column(Modifier.weight(1f).padding(horizontal = 20.dp)) {
            Row(Modifier.padding(top = 10.dp)) {
                RoundIcon(Icons.Rounded.ArrowBackIosNew, "Back", onClick = onBack)
            }
            Box(Modifier.padding(top = 22.dp)) {
                if (draft.title.isEmpty()) BasicText("New note", style = NotesTheme.display(30, 36).copy(color = NotesTheme.ink4))
                BasicTextField(
                    draft.title,
                    { t ->
                        onDraft { it.copy(title = t.replace("\n", "")) }
                        if ('\n' in t) notesFocus.requestFocus()
                    },
                    Modifier.fillMaxWidth(),
                    textStyle = NotesTheme.display(30, 36),
                    cursorBrush = SolidColor(NotesTheme.accent),
                    keyboardOptions = KeyboardOptions(capitalization = KeyboardCapitalization.Sentences, imeAction = ImeAction.Next),
                    keyboardActions = KeyboardActions(onNext = { notesFocus.requestFocus() }),
                )
            }
            @OptIn(ExperimentalLayoutApi::class)
            FlowRow(Modifier.padding(top = 12.dp), horizontalArrangement = Arrangement.spacedBy(6.dp), verticalArrangement = Arrangement.spacedBy(6.dp)) {
                val started = NoteDates.parse(session.startedAt)
                if (started != null) Chip(NoteDates.dayAndTime(started, LocalDate.now()), Icons.Outlined.CalendarToday)
                if (draft.attendees.isNotEmpty()) Chip(attendeeText(draft.attendees), Icons.Outlined.People)
                TemplateChip(draft.template, templates, { t -> onDraft { it.copy(template = t) } }, onEditTemplates)
            }
            Box(Modifier.weight(1f).fillMaxWidth().padding(top = 18.dp)) {
                if (draft.notes.isEmpty()) BasicText("Write notes…", style = NotesTheme.body(16, NotesTheme.ink4, line = 24.sp))
                BasicTextField(
                    draft.notes,
                    { t -> onDraft { it.copy(notes = t) } },
                    Modifier.fillMaxSize().focusRequester(notesFocus),
                    textStyle = NotesTheme.body(16, NotesTheme.ink, line = 24.sp),
                    cursorBrush = SolidColor(NotesTheme.accent),
                    keyboardOptions = KeyboardOptions(capitalization = KeyboardCapitalization.Sentences),
                )
            }
        }
        Row(
            Modifier.fillMaxWidth().padding(start = 20.dp, end = 20.dp, top = 6.dp),
            verticalAlignment = Alignment.CenterVertically,
            horizontalArrangement = Arrangement.spacedBy(8.dp),
        ) {
            AskPill("Ask anything", Modifier.weight(1f)) { onAsk(null) }
            Row(
                Modifier
                    .height(46.dp)
                    .clip(CircleShape)
                    .background(NotesTheme.raised)
                    .border(0.5.dp, NotesTheme.hairline, CircleShape)
                    .pressable { onAsk(WHAT_DID_I_MISS) }
                    .padding(horizontal = 14.dp),
                verticalAlignment = Alignment.CenterVertically,
                horizontalArrangement = Arrangement.spacedBy(6.dp),
            ) {
                Icon(Icons.Rounded.AutoAwesome, null, tint = NotesTheme.accent, modifier = Modifier.size(15.dp))
                BasicText("What did I miss?", style = NotesTheme.body(14, NotesTheme.ink, FontWeight.Medium))
            }
        }
        RecordingBar(session, onTogglePause, onEnd, onTranscript)
    }
}

@Composable
private fun RecordingBar(session: LiveSession, onTogglePause: () -> Unit, onEnd: () -> Unit, onTranscript: () -> Unit) {
    var now by remember { mutableLongStateOf(SystemClock.elapsedRealtime()) }
    LaunchedEffect(Unit) {
        while (true) {
            now = SystemClock.elapsedRealtime()
            delay(250)
        }
    }
    val paused = session.clock.isPaused
    Row(
        Modifier.fillMaxWidth().padding(horizontal = 20.dp, vertical = 10.dp),
        verticalAlignment = Alignment.CenterVertically,
    ) {
        Box(
            Modifier
                .size(56.dp, 46.dp)
                .clip(CircleShape)
                .background(NotesTheme.raised)
                .border(0.5.dp, NotesTheme.hairline, CircleShape)
                .pressable(onClick = onTogglePause),
            contentAlignment = Alignment.Center,
        ) {
            Icon(if (paused) Icons.Rounded.PlayArrow else Icons.Rounded.Pause, if (paused) "Resume" else "Pause", tint = NotesTheme.ink, modifier = Modifier.size(22.dp))
        }
        Spacer(Modifier.weight(1f))
        Row(
            Modifier
                .clip(CircleShape)
                .pressable(onClick = onTranscript)
                .padding(horizontal = 12.dp, vertical = 10.dp),
            verticalAlignment = Alignment.CenterVertically,
        ) {
            BasicText(
                formatElapsed(session.clock.elapsedMillis(now) / 1000),
                style = NotesTheme.body(16, if (paused) NotesTheme.ink3 else NotesTheme.ink, FontWeight.Medium).copy(fontFeatureSettings = "tnum"),
            )
            Spacer(Modifier.width(12.dp))
            LevelBars(Modifier.size(30.dp, 22.dp), paused = paused)
        }
        Spacer(Modifier.weight(1f))
        PrimaryButton("End", onClick = onEnd)
    }
}

/** What the Mac has transcribed so far, refreshed every few seconds. */
@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun LiveTranscriptSheet(id: String, fetch: suspend (String, Int) -> LivePage?, onDismiss: () -> Unit) {
    val lines = remember(id) { mutableStateListOf<LiveLine>() }
    var pending by remember(id) { mutableStateOf(true) }
    var reached by remember(id) { mutableStateOf(true) }
    val list = rememberLazyListState()
    LaunchedEffect(id) {
        var since = 0
        while (true) {
            val page = fetch(id, since)
            reached = page != null
            if (page != null) {
                val have = lines.map { it.i }.toSet()
                lines.addAll(page.lines.filter { it.i !in have })
                since = page.next
                pending = page.pending
            }
            delay(3_000)
        }
    }
    LaunchedEffect(lines.size) { if (lines.isNotEmpty()) list.animateScrollToItem(0) }
    val text = remember(lines.size) { liveTranscriptText(lines) }
    ModalBottomSheet(
        onDismissRequest = onDismiss,
        sheetState = rememberModalBottomSheetState(skipPartiallyExpanded = true),
        containerColor = NotesTheme.surface,
        shape = RoundedCornerShape(topStart = 24.dp, topEnd = 24.dp),
        dragHandle = { BottomSheetDefaults.DragHandle(color = NotesTheme.ink4.copy(alpha = 0.5f)) },
    ) {
        Column(Modifier.fillMaxWidth().fillMaxHeight(0.9f)) {
            Row(Modifier.fillMaxWidth().padding(start = 20.dp, end = 20.dp, bottom = 12.dp), verticalAlignment = Alignment.CenterVertically) {
                BasicText("Transcript", style = NotesTheme.display(24, 30), modifier = Modifier.weight(1f))
                if (pending && reached) {
                    Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                        PulsingDot()
                        BasicText("Live", style = NotesTheme.body(13, NotesTheme.ink3, FontWeight.Medium))
                    }
                } else if (!reached) {
                    BasicText("Not connected", style = NotesTheme.body(13, NotesTheme.ink3))
                }
            }
            LazyColumn(Modifier.weight(1f).fillMaxWidth(), state = list, reverseLayout = true, contentPadding = PaddingValues(start = 20.dp, end = 20.dp, bottom = 24.dp)) {
                item { TranscriptBody(text) }
                if (lines.isEmpty() && reached) item { Spinner(Modifier.padding(vertical = 12.dp), size = 18.dp) }
            }
        }
    }
}

/** Live lines in the transcript's own text form, so they render like a finished note's. */
fun liveTranscriptText(lines: List<LiveLine>): String = lines.sortedBy { it.i }.joinToString("\n") { l ->
    val s = l.t.toLong().coerceAtLeast(0)
    val stamp = if (s >= 3600) "%d:%02d:%02d".format(s / 3600, (s % 3600) / 60, s % 60) else "%d:%02d".format(s / 60, s % 60)
    val who = when (l.speaker?.lowercase()) {
        "me", "mic" -> "Me: "
        "them", "system" -> "Them: "
        else -> ""
    }
    "[$stamp] $who${l.text}"
}
