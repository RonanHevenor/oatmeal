package dev.oatmeal.android.ui

import androidx.compose.animation.AnimatedVisibility
import androidx.compose.animation.expandVertically
import androidx.compose.animation.fadeIn
import androidx.compose.animation.fadeOut
import androidx.compose.animation.shrinkVertically
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.WindowInsets
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.navigationBars
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.statusBarsPadding
import androidx.compose.foundation.layout.widthIn
import androidx.compose.foundation.layout.windowInsetsPadding
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.BasicText
import androidx.compose.foundation.text.BasicTextField
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.outlined.CalendarToday
import androidx.compose.material.icons.outlined.Close
import androidx.compose.material.icons.outlined.Description
import androidx.compose.material.icons.outlined.EditNote
import androidx.compose.material.icons.outlined.GraphicEq
import androidx.compose.material.icons.outlined.Search
import androidx.compose.material.icons.outlined.Settings
import androidx.compose.material.icons.rounded.AutoAwesome
import androidx.compose.material.icons.rounded.ChevronRight
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.Icon
import androidx.compose.material3.pulltorefresh.PullToRefreshBox
import androidx.compose.material3.pulltorefresh.PullToRefreshDefaults
import androidx.compose.material3.pulltorefresh.rememberPullToRefreshState
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableLongStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.draw.shadow
import androidx.compose.ui.focus.FocusRequester
import androidx.compose.ui.focus.focusRequester
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.SolidColor
import androidx.compose.ui.graphics.vector.ImageVector
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.ImeAction
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import android.os.SystemClock
import androidx.compose.foundation.ExperimentalFoundationApi
import androidx.compose.foundation.combinedClickable
import androidx.compose.foundation.horizontalScroll
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.rememberScrollState
import androidx.compose.material.icons.rounded.Add
import androidx.compose.ui.text.AnnotatedString
import androidx.compose.ui.text.SpanStyle
import androidx.compose.ui.text.buildAnnotatedString
import dev.oatmeal.android.net.Folder
import dev.oatmeal.android.notes.SearchRow
import dev.oatmeal.android.notes.matchRanges
import dev.oatmeal.android.calendar.CalendarAccess
import dev.oatmeal.android.calendar.UpcomingEvent
import dev.oatmeal.android.logic.NoteDates
import dev.oatmeal.android.logic.attendeeText
import dev.oatmeal.android.logic.formatElapsed
import dev.oatmeal.android.notes.NoteDay
import dev.oatmeal.android.notes.NoteSummary
import dev.oatmeal.android.record.Draft
import dev.oatmeal.android.record.LiveSession
import kotlinx.coroutines.delay
import java.time.LocalDate

@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun HomeScreen(
    days: List<NoteDay>,
    query: String,
    onQuery: (String) -> Unit,
    refreshing: Boolean,
    onRefresh: () -> Unit,
    events: List<UpcomingEvent>,
    calendarAccess: CalendarAccess,
    onConnectCalendar: () -> Unit,
    session: LiveSession?,
    draft: Draft,
    onOpenNote: (String) -> Unit,
    onNewNote: () -> Unit,
    onStartEvent: (UpcomingEvent) -> Unit,
    onOpenLive: () -> Unit,
    onAsk: () -> Unit,
    onSettings: () -> Unit,
    connection: Connection,
    onConnection: () -> Unit,
    folders: List<Folder>,
    folder: String?,
    onFolder: (String?) -> Unit,
    onNewFolder: (String) -> Unit,
    onRenameFolder: (String, String) -> Unit,
    onDeleteFolder: (String) -> Unit,
    results: List<SearchRow>?,
) {
    var searching by rememberSaveable { mutableStateOf(false) }
    var showAllEvents by rememberSaveable { mutableStateOf(false) }
    val focus = remember { FocusRequester() }

    Box(Modifier.fillMaxSize().background(NotesTheme.surface)) {
        // Only the user's own pull shows the spinner, not background polling.
        var pulled by remember { mutableStateOf(false) }
        LaunchedEffect(refreshing) { if (!refreshing) pulled = false }
        val pull = rememberPullToRefreshState()
        PullToRefreshBox(
            pulled && refreshing,
            { pulled = true; onRefresh() },
            Modifier.fillMaxSize().statusBarsPadding(),
            state = pull,
            indicator = {
                PullToRefreshDefaults.Indicator(
                    state = pull,
                    isRefreshing = pulled && refreshing,
                    modifier = Modifier.align(Alignment.TopCenter),
                    containerColor = NotesTheme.raised,
                    color = NotesTheme.accent,
                )
            },
        ) {
            LazyColumn(
                Modifier.fillMaxSize(),
                contentPadding = PaddingValues(start = 20.dp, end = 20.dp, bottom = 140.dp),
            ) {
                item(key = "header") {
                    Row(Modifier.fillMaxWidth().padding(top = 12.dp), verticalAlignment = Alignment.CenterVertically) {
                        ConnectionChip(connection, onConnection)
                        Spacer(Modifier.weight(1f))
                        Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                            RoundIcon(if (searching) Icons.Outlined.Close else Icons.Outlined.Search, if (searching) "Close search" else "Search") {
                                searching = !searching
                                if (!searching) onQuery("")
                            }
                            RoundIcon(Icons.Rounded.AutoAwesome, "Chats", onClick = onAsk)
                            RoundIcon(Icons.Outlined.Settings, "Settings", onClick = onSettings)
                        }
                    }
                    BasicText("My notes", style = NotesTheme.display(34, 40), modifier = Modifier.padding(top = 18.dp))
                }
                item(key = "folders") {
                    FolderChips(folders, folder, onFolder, onNewFolder, onRenameFolder, onDeleteFolder)
                }
                item(key = "search") {
                    AnimatedVisibility(searching, enter = expandVertically() + fadeIn(), exit = shrinkVertically() + fadeOut()) {
                        LaunchedEffect(Unit) { focus.requestFocus() }
                        SearchField(query, onQuery, Modifier.padding(top = 14.dp).focusRequester(focus))
                    }
                }
                if (results != null && query.isNotBlank()) {
                    item(key = "results") { SectionLabel(if (results.isEmpty()) "No results" else "Results") }
                    items(results, key = { "r-${it.id}" }) { r ->
                        SearchResultRow(r, Modifier.padding(bottom = 8.dp)) { onOpenNote(r.id) }
                    }
                    return@LazyColumn
                }
                if (query.isBlank() && folder == null) {
                    comingUp(events, calendarAccess, showAllEvents, { showAllEvents = !showAllEvents }, onConnectCalendar, onStartEvent)
                }
                for (day in days) {
                    item(key = "day-${day.label}") { SectionLabel(day.label) }
                    items(day.items, key = { it.id }) { n ->
                        NoteRow(n, Modifier.padding(bottom = 8.dp).animateItem()) { onOpenNote(n.id) }
                    }
                }
            }
        }
        Box(
            Modifier
                .align(Alignment.BottomCenter)
                .fillMaxWidth()
                .height(150.dp)
                .background(Brush.verticalGradient(listOf(NotesTheme.surface.copy(alpha = 0f), NotesTheme.surface.copy(alpha = 0.92f)))),
        )
        Box(
            Modifier
                .align(Alignment.BottomCenter)
                .windowInsetsPadding(WindowInsets.navigationBars)
                .padding(bottom = 14.dp),
        ) {
            if (session != null) {
                RecordingPill(session, draft, onOpenLive)
            } else {
                PrimaryButton(
                    "New note",
                    Modifier.shadow(14.dp, CircleShape, ambientColor = Color.Black.copy(alpha = 0.25f), spotColor = Color.Black.copy(alpha = 0.3f)),
                    icon = Icons.Outlined.EditNote,
                    height = 50.dp,
                    onClick = onNewNote,
                )
            }
        }
    }
}

private fun androidx.compose.foundation.lazy.LazyListScope.comingUp(
    events: List<UpcomingEvent>,
    access: CalendarAccess,
    showAll: Boolean,
    onToggleAll: () -> Unit,
    onConnect: () -> Unit,
    onStart: (UpcomingEvent) -> Unit,
) {
    if (events.isNotEmpty()) {
        item(key = "coming-up") {
            Row(verticalAlignment = Alignment.Bottom) {
                SectionLabel("Coming up", Modifier.weight(1f))
                if (events.size > 3) {
                    BasicText(
                        if (showAll) "Show less" else "Show more",
                        style = NotesTheme.body(13, NotesTheme.ink3),
                        modifier = Modifier.pressable(onClick = onToggleAll).padding(top = 24.dp, bottom = 8.dp),
                    )
                }
            }
        }
        val shown = if (showAll) events else events.take(3)
        items(shown, key = { "event-${it.id}-${it.start}" }) { e ->
            EventCard(e, prominent = e == events.first(), modifier = Modifier.padding(bottom = 8.dp).animateItem()) { onStart(e) }
        }
    } else if (access == CalendarAccess.NotAsked) {
        item(key = "coming-up") { SectionLabel("Coming up") }
        item(key = "connect") {
            Row(
                Modifier.fillMaxWidth().card().pressable(onClick = onConnect).padding(horizontal = 14.dp, vertical = 14.dp),
                verticalAlignment = Alignment.CenterVertically,
                horizontalArrangement = Arrangement.spacedBy(10.dp),
            ) {
                Icon(Icons.Outlined.CalendarToday, null, tint = NotesTheme.accent, modifier = Modifier.size(18.dp))
                BasicText("Connect calendar", style = NotesTheme.body(15, NotesTheme.ink, FontWeight.Medium), modifier = Modifier.weight(1f))
                Icon(Icons.Rounded.ChevronRight, null, tint = NotesTheme.ink4, modifier = Modifier.size(18.dp))
            }
        }
    }
}

@Composable
private fun SearchField(query: String, onQuery: (String) -> Unit, modifier: Modifier) {
    Row(
        Modifier
            .fillMaxWidth()
            .height(42.dp)
            .clip(CircleShape)
            .background(NotesTheme.raised)
            .border(0.5.dp, NotesTheme.hairline, CircleShape)
            .padding(horizontal = 14.dp),
        verticalAlignment = Alignment.CenterVertically,
        horizontalArrangement = Arrangement.spacedBy(8.dp),
    ) {
        Icon(Icons.Outlined.Search, null, tint = NotesTheme.ink3, modifier = Modifier.size(17.dp))
        Box(Modifier.weight(1f)) {
            if (query.isEmpty()) BasicText("Search notes", style = NotesTheme.body(15, NotesTheme.ink4))
            BasicTextField(
                query,
                onQuery,
                modifier.fillMaxWidth().padding(top = 0.dp),
                singleLine = true,
                textStyle = NotesTheme.body(15, NotesTheme.ink),
                cursorBrush = SolidColor(NotesTheme.accent),
                keyboardOptions = KeyboardOptions(imeAction = ImeAction.Search),
            )
        }
    }
}

@Composable
private fun IconTile(icon: ImageVector) {
    Box(
        Modifier.size(38.dp).background(NotesTheme.soft, RoundedCornerShape(10.dp)),
        contentAlignment = Alignment.Center,
    ) {
        Icon(icon, null, tint = NotesTheme.ink2, modifier = Modifier.size(18.dp))
    }
}

@Composable
fun NoteRow(n: NoteSummary, modifier: Modifier = Modifier, onClick: () -> Unit) {
    val title = n.title?.takeIf { it.isNotBlank() }
    val icon = when {
        n.attendees.isNotEmpty() -> Icons.Outlined.CalendarToday
        n.isFinished -> Icons.Outlined.Description
        else -> Icons.Outlined.GraphicEq
    }
    Row(
        modifier.fillMaxWidth().card().pressable(onClick = onClick).padding(12.dp),
        verticalAlignment = Alignment.CenterVertically,
        horizontalArrangement = Arrangement.spacedBy(12.dp),
    ) {
        IconTile(icon)
        Column(Modifier.weight(1f), verticalArrangement = Arrangement.spacedBy(2.dp)) {
            BasicText(
                title ?: "Untitled",
                style = NotesTheme.body(15, if (title == null) NotesTheme.ink3 else NotesTheme.ink, FontWeight.SemiBold, 20.sp),
                maxLines = 1,
                overflow = TextOverflow.Ellipsis,
            )
            val status = NotesTheme.statusLabel(n.status)
            Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                if (status != null) {
                    if (n.status != "error") PulsingDot()
                    BasicText(status, style = NotesTheme.body(13, NotesTheme.ink3, line = 18.sp), maxLines = 1)
                } else {
                    BasicText(subtitle(n), style = NotesTheme.body(13, NotesTheme.ink3, line = 18.sp), maxLines = 1, overflow = TextOverflow.Ellipsis)
                }
            }
        }
    }
}

private fun subtitle(n: NoteSummary): String {
    val parts = ArrayList<String>()
    n.started?.let { parts += NoteDates.time(it) }
    parts += if (n.attendees.isNotEmpty()) attendeeText(n.attendees) else NoteDates.length(n.duration)
    return parts.joinToString(" · ")
}

@Composable
private fun EventCard(e: UpcomingEvent, prominent: Boolean, modifier: Modifier, onStart: () -> Unit) {
    Column(modifier.fillMaxWidth().card().padding(12.dp), verticalArrangement = Arrangement.spacedBy(12.dp)) {
        Row(
            Modifier.fillMaxWidth().pressable(onClick = onStart),
            verticalAlignment = Alignment.CenterVertically,
            horizontalArrangement = Arrangement.spacedBy(12.dp),
        ) {
            Column(
                Modifier.size(44.dp, 46.dp).background(NotesTheme.soft, RoundedCornerShape(10.dp)),
                horizontalAlignment = Alignment.CenterHorizontally,
                verticalArrangement = Arrangement.Center,
            ) {
                BasicText(NoteDates.monthShort(e.start), style = NotesTheme.body(10, NotesTheme.accent, FontWeight.Bold, 12.sp))
                BasicText(e.start.dayOfMonth.toString(), style = NotesTheme.display(20, 22))
            }
            Column(Modifier.weight(1f), verticalArrangement = Arrangement.spacedBy(2.dp)) {
                BasicText(e.title, style = NotesTheme.body(15, NotesTheme.ink, FontWeight.SemiBold, 20.sp), maxLines = 1, overflow = TextOverflow.Ellipsis)
                var sub = NoteDates.dayAndTime(e.start, LocalDate.now())
                if (e.attendees.isNotEmpty()) sub += " · ${e.attendees.size} attendee${if (e.attendees.size == 1) "" else "s"}"
                BasicText(sub, style = NotesTheme.body(13, NotesTheme.ink3, line = 18.sp), maxLines = 1, overflow = TextOverflow.Ellipsis)
            }
        }
        if (prominent) PrimaryButton("Start notes", Modifier.fillMaxWidth(), onClick = onStart)
    }
}

/** Shown in place of New note while a note records. */
@Composable
private fun RecordingPill(session: LiveSession, draft: Draft, onClick: () -> Unit) {
    var now by remember { mutableLongStateOf(SystemClock.elapsedRealtime()) }
    LaunchedEffect(Unit) {
        while (true) {
            now = SystemClock.elapsedRealtime()
            delay(500)
        }
    }
    Row(
        Modifier
            .shadow(14.dp, CircleShape, ambientColor = Color.Black.copy(alpha = 0.25f), spotColor = Color.Black.copy(alpha = 0.3f))
            .height(50.dp)
            .widthIn(max = 320.dp)
            .clip(CircleShape)
            .background(NotesTheme.black)
            .pressable(pressedAlpha = 0.8f, onClick = onClick)
            .padding(horizontal = 20.dp),
        verticalAlignment = Alignment.CenterVertically,
        horizontalArrangement = Arrangement.spacedBy(10.dp),
    ) {
        LevelBars(Modifier.size(24.dp, 18.dp), tint = Color.White, paused = session.clock.isPaused)
        BasicText(
            draft.title.ifBlank { "New note" },
            style = NotesTheme.body(15, Color.White, FontWeight.SemiBold),
            maxLines = 1,
            overflow = TextOverflow.Ellipsis,
            modifier = Modifier.weight(1f, fill = false),
        )
        BasicText(
            formatElapsed(session.clock.elapsedMillis(now) / 1000),
            style = NotesTheme.body(15, Color.White.copy(alpha = 0.7f), FontWeight.SemiBold).copy(fontFeatureSettings = "tnum"),
        )
    }
}

/** Green dot and host when the server answers, red when it doesn't. */
@Composable
private fun ConnectionChip(c: Connection, onClick: () -> Unit) {
    Row(
        Modifier
            .height(32.dp)
            .clip(CircleShape)
            .background(NotesTheme.soft)
            .pressable(onClick = onClick)
            .padding(horizontal = 12.dp),
        verticalAlignment = Alignment.CenterVertically,
        horizontalArrangement = Arrangement.spacedBy(7.dp),
    ) {
        StatusDot(c, 7.dp)
        BasicText(
            c.host,
            style = NotesTheme.body(13, NotesTheme.ink2, FontWeight.Medium),
            maxLines = 1,
            overflow = TextOverflow.Ellipsis,
            modifier = Modifier.widthIn(max = 140.dp),
        )
    }
}

@OptIn(ExperimentalFoundationApi::class)
@Composable
private fun FolderChips(
    folders: List<Folder>,
    selected: String?,
    onSelect: (String?) -> Unit,
    onNew: (String) -> Unit,
    onRename: (String, String) -> Unit,
    onDelete: (String) -> Unit,
) {
    var creating by remember { mutableStateOf(false) }
    var editing by remember { mutableStateOf<Folder?>(null) }
    Row(
        Modifier.fillMaxWidth().padding(top = 14.dp).horizontalScroll(rememberScrollState()),
        horizontalArrangement = Arrangement.spacedBy(6.dp),
        verticalAlignment = Alignment.CenterVertically,
    ) {
        FolderChip("All", null, selected == null, { onSelect(null) }, null)
        for (f in folders) FolderChip(f.name, f.count, selected == f.id, { onSelect(f.id) }, { editing = f })
        Box(
            Modifier
                .size(32.dp)
                .clip(CircleShape)
                .border(0.5.dp, NotesTheme.hairline, CircleShape)
                .pressable { creating = true },
            contentAlignment = Alignment.Center,
        ) {
            Icon(Icons.Rounded.Add, "New folder", tint = NotesTheme.ink2, modifier = Modifier.size(16.dp))
        }
    }
    if (creating) NameDialog("New folder", "", "Create", { onNew(it); creating = false }, { creating = false })
    editing?.let { f ->
        NameDialog(
            "Folder",
            f.name,
            "Rename",
            { onRename(f.id, it); editing = null },
            { editing = null },
            onDelete = { onDelete(f.id); editing = null },
        )
    }
}

@OptIn(ExperimentalFoundationApi::class)
@Composable
private fun FolderChip(label: String, count: Int?, selected: Boolean, onClick: () -> Unit, onLongClick: (() -> Unit)?) {
    Row(
        Modifier
            .height(32.dp)
            .clip(CircleShape)
            .background(if (selected) NotesTheme.black else NotesTheme.raised)
            .border(0.5.dp, if (selected) NotesTheme.black else NotesTheme.hairline, CircleShape)
            .combinedClickable(onClick = onClick, onLongClick = onLongClick)
            .padding(horizontal = 14.dp),
        verticalAlignment = Alignment.CenterVertically,
        horizontalArrangement = Arrangement.spacedBy(6.dp),
    ) {
        BasicText(label, style = NotesTheme.body(13, if (selected) Color.White else NotesTheme.ink, FontWeight.Medium))
        if (count != null) BasicText(count.toString(), style = NotesTheme.body(12, if (selected) Color.White.copy(alpha = 0.6f) else NotesTheme.ink4))
    }
}

@Composable
private fun SearchResultRow(r: SearchRow, modifier: Modifier, onClick: () -> Unit) {
    Column(modifier.fillMaxWidth().card().pressable(onClick = onClick).padding(14.dp), verticalArrangement = Arrangement.spacedBy(4.dp)) {
        BasicText(highlight(r.title ?: "Untitled", r.match), style = NotesTheme.body(15, NotesTheme.ink, FontWeight.SemiBold, 20.sp), maxLines = 1, overflow = TextOverflow.Ellipsis)
        r.snippet?.let { BasicText(highlight(it, r.match), style = NotesTheme.body(14, NotesTheme.ink2, line = 20.sp), maxLines = 3, overflow = TextOverflow.Ellipsis) }
        NoteDates.parse(r.startedAt)?.let { BasicText(NoteDates.dayAndTime(it, LocalDate.now()), style = NotesTheme.body(12, NotesTheme.ink4)) }
    }
}

private fun highlight(text: String, match: String?): AnnotatedString = buildAnnotatedString {
    append(text)
    for (r in matchRanges(text, match)) {
        addStyle(SpanStyle(color = NotesTheme.accentInk, background = NotesTheme.accentFill, fontWeight = FontWeight.SemiBold), r.first, r.last + 1)
    }
}
