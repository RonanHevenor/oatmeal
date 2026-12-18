package dev.oatmeal.android.ui

import android.content.Intent
import androidx.activity.compose.BackHandler
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.horizontalScroll
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.WindowInsets
import androidx.compose.foundation.layout.isImeVisible
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.ExperimentalLayoutApi
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.navigationBarsPadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.statusBarsPadding
import androidx.compose.foundation.layout.imePadding
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.BasicText
import androidx.compose.foundation.text.BasicTextField
import androidx.compose.foundation.text.KeyboardActions
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.outlined.CalendarToday
import androidx.compose.material.icons.outlined.ChatBubbleOutline
import androidx.compose.material.icons.outlined.Delete
import androidx.compose.material.icons.outlined.Folder
import dev.oatmeal.android.net.ChatSummary
import dev.oatmeal.android.net.Folder
import dev.oatmeal.android.net.NoteTemplate
import dev.oatmeal.android.net.Recipe
import androidx.compose.material.icons.outlined.Edit
import androidx.compose.material.icons.outlined.GraphicEq
import androidx.compose.material.icons.outlined.People
import androidx.compose.material.icons.outlined.Refresh
import androidx.compose.material.icons.rounded.ArrowBackIosNew
import androidx.compose.material.icons.rounded.ArrowUpward
import androidx.compose.material.icons.rounded.AutoAwesome
import androidx.compose.material.icons.rounded.IosShare
import androidx.compose.material.icons.rounded.MoreHoriz
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.DropdownMenu
import androidx.compose.material3.DropdownMenuItem
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.MenuDefaults
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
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
import androidx.compose.ui.focus.onFocusChanged
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.SolidColor
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.TextRange
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.ImeAction
import androidx.compose.ui.text.input.TextFieldValue
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import dev.oatmeal.android.logic.NoteDates
import dev.oatmeal.android.logic.attendeeText
import dev.oatmeal.android.notes.NoteDetail
import dev.oatmeal.android.notes.NoteSummary
import java.time.LocalDate

private enum class Tab { Notes, Transcript }

@OptIn(ExperimentalLayoutApi::class)
@Composable
fun NoteScreen(
    id: String,
    summary: NoteSummary?,
    detail: NoteDetail?,
    onServer: Boolean,
    onBack: () -> Unit,
    onRename: (String) -> Unit,
    onRegenerate: () -> Unit,
    onDelete: () -> Unit,
    onAsk: (AskRequest) -> Unit,
    recipes: List<Recipe>,
    templates: List<NoteTemplate>,
    folders: List<Folder>,
    onSaveNotes: (String) -> Unit,
    onPickTemplate: (String) -> Unit,
    onEditTemplates: () -> Unit,
    onMoveToFolder: (String?) -> Unit,
    lastChat: ChatSummary?,
    onContinueChat: (ChatSummary) -> Unit,
) {
    val context = LocalContext.current
    val info = detail?.summary ?: summary
    val title = info?.title?.takeIf { it.isNotBlank() } ?: "Untitled"
    val status = info?.status ?: "queued"
    val notesMd = detail?.notes?.takeIf { it.isNotBlank() }
    val userNotes = (detail?.summary?.userNotes ?: summary?.userNotes)?.takeIf { it.isNotBlank() }
    val attendees = info?.attendees.orEmpty()
    val transcriptOnly = status == "done" && notesMd == null && userNotes == null

    var tab by rememberSaveable(id) { mutableStateOf(Tab.Notes) }
    var editing by rememberSaveable(id) { mutableStateOf(false) }
    var menu by remember { mutableStateOf(false) }
    var folderMenu by remember { mutableStateOf(false) }
    var confirmDelete by remember { mutableStateOf(false) }

    BackHandler(enabled = editing) { editing = false }

    Box(Modifier.fillMaxSize().background(NotesTheme.surface)) {
        LazyColumn(
            Modifier.fillMaxSize().statusBarsPadding().imePadding(),
            contentPadding = PaddingValues(start = 20.dp, end = 20.dp, bottom = 180.dp),
        ) {
            item(key = "bar") {
                Row(Modifier.fillMaxWidth().padding(top = 10.dp), verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    RoundIcon(Icons.Rounded.ArrowBackIosNew, "Back", onClick = onBack)
                    Spacer(Modifier.weight(1f))
                    if (notesMd != null) {
                        RoundIcon(Icons.Rounded.IosShare, "Share") {
                            val send = Intent(Intent.ACTION_SEND).apply {
                                type = "text/plain"
                                putExtra(Intent.EXTRA_SUBJECT, title)
                                putExtra(Intent.EXTRA_TEXT, notesMd)
                            }
                            context.startActivity(Intent.createChooser(send, null))
                        }
                    }
                    if (onServer) {
                        Box {
                            RoundIcon(Icons.Rounded.MoreHoriz, "More") { menu = true }
                            OatMenu(menu, { menu = false }) {
                                OatMenuItem("Rename", Icons.Outlined.Edit) { menu = false; editing = true }
                                if (detail?.transcript != null) {
                                    OatMenuItem("Regenerate notes", Icons.Outlined.Refresh) { menu = false; onRegenerate() }
                                }
                                OatMenuItem("Move to folder", Icons.Outlined.Folder) { menu = false; folderMenu = true }
                                OatMenuDivider()
                                OatMenuItem("Delete", Icons.Outlined.Delete, DANGER) { menu = false; confirmDelete = true }
                            }
                            OatMenu(folderMenu, { folderMenu = false }) {
                                OatMenuItem("None", checked = info?.folder == null) { folderMenu = false; onMoveToFolder(null) }
                                for (f in folders) {
                                    OatMenuItem(f.name, Icons.Outlined.Folder, checked = info?.folder == f.id) { folderMenu = false; onMoveToFolder(f.id) }
                                }
                            }
                        }
                    }
                }
            }
            item(key = "title") {
                Box(Modifier.padding(top = 22.dp)) {
                    if (editing) {
                        TitleEditor(if (title == "Untitled") "" else title) { t ->
                            editing = false
                            if (t.isNotBlank() && t != title) onRename(t)
                        }
                    } else {
                        BasicText(
                            title,
                            style = NotesTheme.display(30, 36),
                            modifier = Modifier.pressable(enabled = onServer, pressedAlpha = 0.7f) { editing = true },
                        )
                    }
                }
            }
            item(key = "chips") {
                FlowRow(Modifier.padding(top = 12.dp), horizontalArrangement = Arrangement.spacedBy(6.dp), verticalArrangement = Arrangement.spacedBy(6.dp)) {
                    info?.started?.let { Chip(NoteDates.dayAndTime(it, LocalDate.now()), Icons.Outlined.CalendarToday) }
                    if (attendees.isNotEmpty()) Chip(attendeeText(attendees), Icons.Outlined.People)
                    Chip(NoteDates.length(info?.duration ?: 0.0), Icons.Outlined.GraphicEq)
                    folders.firstOrNull { it.id == info?.folder }?.let { Chip(it.name, Icons.Outlined.Folder) }
                    if (onServer) TemplateChip(info?.template ?: "auto", templates, onPickTemplate, onEditTemplates)
                }
            }
            if (transcriptOnly) {
                item(key = "transcript") { Box(Modifier.padding(top = 24.dp)) { TranscriptBody(detail?.transcript.orEmpty()) } }
            } else {
                item(key = "tabs") { Segmented(tab, Modifier.padding(top = 18.dp)) { tab = it } }
                item(key = "body-$tab") {
                    Box(Modifier.padding(top = 22.dp)) {
                        when (tab) {
                            Tab.Notes -> if (notesMd != null && status == "done") {
                                EditableNoteBody(id, notesMd, detail?.aiNotes, userNotes, onSaveNotes)
                            } else {
                                NotesTab(status, notesMd, userNotes, detail?.error)
                            }
                            Tab.Transcript -> {
                                val text = detail?.transcript.orEmpty()
                                if (text.isBlank() && status != "done" && status != "error") Working(status) else TranscriptBody(text)
                            }
                        }
                    }
                }
            }
        }
        if (status == "done" && !WindowInsets.isImeVisible) {
            AskBar(
                Modifier.align(Alignment.BottomCenter),
                recipes = recipes,
                lastChat = lastChat,
                onContinue = onContinueChat,
                onRecipe = { onAsk(AskRequest(AskTarget.Note(id), title, it)) },
                onOpen = { onAsk(AskRequest(AskTarget.Note(id), title)) },
            )
        }
    }

    if (confirmDelete) {
        AlertDialog(
            onDismissRequest = { confirmDelete = false },
            containerColor = NotesTheme.raised,
            title = { Text("Delete this note?", style = NotesTheme.display(22, 28)) },
            confirmButton = {
                TextButton({ confirmDelete = false; onDelete() }) {
                    Text("Delete", color = DANGER, fontWeight = FontWeight.SemiBold)
                }
            },
            dismissButton = { TextButton({ confirmDelete = false }) { Text("Cancel", color = NotesTheme.ink2) } },
        )
    }
}

@Composable
private fun NotesTab(status: String, notesMd: String?, userNotes: String?, error: String?) {
    when {
        notesMd != null && status == "done" -> NoteBody(notesMd)
        status == "error" -> BasicText(error ?: "Failed", style = NotesTheme.body(15, NotesTheme.ink3, line = 22.sp))
        else -> Column(verticalArrangement = Arrangement.spacedBy(22.dp)) {
            // Typed notes keep their line breaks.
            if (userNotes != null) NoteBody(userNotes.replace("\n", "\n\n"))
            if (status != "done") Working(status)
        }
    }
}

@Composable
private fun Working(status: String) {
    Row(
        Modifier.background(NotesTheme.accentFill, CircleShape).padding(horizontal = 12.dp, vertical = 8.dp),
        verticalAlignment = Alignment.CenterVertically,
        horizontalArrangement = Arrangement.spacedBy(8.dp),
    ) {
        Spinner(size = 14.dp)
        BasicText(NotesTheme.statusLabel(status) ?: "", style = NotesTheme.body(14, NotesTheme.accentInk, FontWeight.Medium))
    }
}

@Composable
private fun TitleEditor(initial: String, commit: (String) -> Unit) {
    var done by remember { mutableStateOf(false) }
    val onCommit = { t: String -> if (!done) { done = true; commit(t) } }
    var value by remember { mutableStateOf(TextFieldValue(initial, TextRange(initial.length))) }
    val focus = remember { FocusRequester() }
    var focused by remember { mutableStateOf(false) }
    LaunchedEffect(Unit) { focus.requestFocus() }
    Box {
        if (value.text.isEmpty()) BasicText("Title", style = NotesTheme.display(30, 36).copy(color = NotesTheme.ink4))
        BasicTextField(
            value,
            {
                if ('\n' in it.text) onCommit(it.text.replace("\n", "").trim()) else value = it
            },
            Modifier
                .fillMaxWidth()
                .focusRequester(focus)
                .onFocusChanged {
                    if (focused && !it.isFocused) onCommit(value.text.trim())
                    focused = it.isFocused
                },
            textStyle = NotesTheme.display(30, 36),
            cursorBrush = SolidColor(NotesTheme.accent),
            keyboardOptions = KeyboardOptions(imeAction = ImeAction.Done),
            keyboardActions = KeyboardActions(onDone = { onCommit(value.text.trim()) }),
        )
    }
}

@Composable
private fun Segmented(tab: Tab, modifier: Modifier, onSelect: (Tab) -> Unit) {
    Row(modifier.background(NotesTheme.soft, CircleShape).padding(3.dp), horizontalArrangement = Arrangement.spacedBy(2.dp)) {
        for ((t, label) in listOf(Tab.Notes to "Notes", Tab.Transcript to "Transcript")) {
            val selected = t == tab
            BasicText(
                label,
                style = NotesTheme.body(13, if (selected) NotesTheme.ink else NotesTheme.ink3, FontWeight.Medium, 18.sp),
                modifier = Modifier
                    .then(
                        if (selected) {
                            Modifier
                                .shadow(1.5.dp, CircleShape, ambientColor = Color.Black.copy(alpha = 0.10f), spotColor = Color.Black.copy(alpha = 0.10f))
                                .background(NotesTheme.raised, CircleShape)
                        } else {
                            Modifier
                        },
                    )
                    .clip(CircleShape)
                    .pressable(pressedAlpha = 1f) { onSelect(t) }
                    .padding(horizontal = 14.dp, vertical = 6.dp),
            )
        }
    }
}

@Composable
private fun AskBar(
    modifier: Modifier,
    recipes: List<Recipe>,
    lastChat: ChatSummary?,
    onContinue: (ChatSummary) -> Unit,
    onRecipe: (String) -> Unit,
    onOpen: () -> Unit,
) {
    Column(
        modifier
            .fillMaxWidth()
            .background(NotesTheme.surface.copy(alpha = 0.96f))
            .navigationBarsPadding()
            .imePadding()
            .padding(top = 10.dp, bottom = 10.dp),
        verticalArrangement = Arrangement.spacedBy(10.dp),
    ) {
        Row(
            Modifier.horizontalScroll(rememberScrollState()).padding(horizontal = 20.dp),
            horizontalArrangement = Arrangement.spacedBy(6.dp),
        ) {
            if (lastChat != null) {
                Row(
                    Modifier
                        .clip(CircleShape)
                        .background(NotesTheme.accentFill)
                        .pressable { onContinue(lastChat) }
                        .padding(horizontal = 12.dp, vertical = 6.dp),
                    verticalAlignment = Alignment.CenterVertically,
                    horizontalArrangement = Arrangement.spacedBy(5.dp),
                ) {
                    Icon(Icons.Outlined.ChatBubbleOutline, null, tint = NotesTheme.accentInk, modifier = Modifier.size(14.dp))
                    BasicText("Continue chat", style = NotesTheme.body(13, NotesTheme.accentInk, FontWeight.Medium, 18.sp))
                }
            }
            for (r in recipes) {
                BasicText(
                    r.label,
                    style = NotesTheme.body(13, NotesTheme.ink2, FontWeight.Medium, 18.sp),
                    modifier = Modifier
                        .clip(CircleShape)
                        .background(NotesTheme.raised)
                        .border(0.5.dp, NotesTheme.hairline, CircleShape)
                        .pressable { onRecipe(r.prompt) }
                        .padding(horizontal = 12.dp, vertical = 6.dp),
                )
            }
        }
        AskPill("Ask anything", Modifier.padding(horizontal = 20.dp), onOpen)
    }
}

@Composable
fun AskPill(placeholder: String, modifier: Modifier = Modifier, onClick: () -> Unit) {
    Row(
        modifier
            .fillMaxWidth()
            .shadow(10.dp, CircleShape, ambientColor = Color.Black.copy(alpha = 0.08f), spotColor = Color.Black.copy(alpha = 0.10f))
            .height(46.dp)
            .clip(CircleShape)
            .background(NotesTheme.raised)
            .border(0.5.dp, NotesTheme.hairline, CircleShape)
            .pressable(pressedAlpha = 0.8f, onClick = onClick)
            .padding(start = 16.dp, end = 8.dp),
        verticalAlignment = Alignment.CenterVertically,
        horizontalArrangement = Arrangement.spacedBy(10.dp),
    ) {
        Icon(Icons.Rounded.AutoAwesome, null, tint = NotesTheme.accent, modifier = Modifier.size(18.dp))
        BasicText(placeholder, style = NotesTheme.body(15, NotesTheme.ink3), modifier = Modifier.weight(1f))
        Box(Modifier.size(30.dp).background(NotesTheme.black, CircleShape), contentAlignment = Alignment.Center) {
            Icon(Icons.Rounded.ArrowUpward, null, tint = Color.White, modifier = Modifier.size(16.dp))
        }
    }
}
