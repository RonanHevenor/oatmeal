package dev.oatmeal.android.ui

import androidx.compose.foundation.ExperimentalFoundationApi
import androidx.compose.foundation.background
import androidx.compose.foundation.combinedClickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.imePadding
import androidx.compose.foundation.layout.navigationBarsPadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.statusBarsPadding
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.lazy.itemsIndexed
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.BasicText
import androidx.compose.foundation.text.BasicTextField
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.outlined.ChatBubbleOutline
import androidx.compose.material.icons.outlined.Dashboard
import androidx.compose.material.icons.outlined.EditNote
import androidx.compose.material.icons.rounded.Add
import androidx.compose.material.icons.rounded.ArrowBackIosNew
import androidx.compose.material.icons.rounded.ChevronRight
import androidx.compose.material.icons.rounded.Close
import androidx.compose.material3.Icon
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateListOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.SolidColor
import androidx.compose.ui.text.TextStyle
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import dev.oatmeal.android.logic.NoteDates
import dev.oatmeal.android.net.ChatSummary
import dev.oatmeal.android.net.NoteTemplate
import dev.oatmeal.android.net.TemplateSection
import java.time.LocalDate

@Composable
private fun PageHeader(title: String, onBack: () -> Unit, trailing: @Composable () -> Unit = {}) {
    Column {
        Row(Modifier.fillMaxWidth().padding(top = 10.dp), verticalAlignment = Alignment.CenterVertically) {
            RoundIcon(Icons.Rounded.ArrowBackIosNew, "Back", onClick = onBack)
            Spacer(Modifier.weight(1f))
            trailing()
        }
        BasicText(title, style = NotesTheme.display(34, 40), modifier = Modifier.padding(top = 18.dp, bottom = 8.dp))
    }
}

/** Past Ask conversations, newest first, and a way to start a new one. */
@OptIn(ExperimentalFoundationApi::class)
@Composable
fun ChatsScreen(chats: List<ChatSummary>, onBack: () -> Unit, onNew: () -> Unit, onOpen: (ChatSummary) -> Unit, onDelete: (String) -> Unit) {
    var confirm by remember { mutableStateOf<ChatSummary?>(null) }
    Box(Modifier.fillMaxSize().background(NotesTheme.surface)) {
        LazyColumn(Modifier.fillMaxSize().statusBarsPadding(), contentPadding = PaddingValues(start = 20.dp, end = 20.dp, bottom = 140.dp)) {
            item { PageHeader("Chats", onBack) }
            if (chats.isNotEmpty()) item { SectionLabel("Recent") }
            items(chats, key = { it.id }) { c ->
                Row(
                    Modifier
                        .padding(bottom = 8.dp)
                        .fillMaxWidth()
                        .card()
                        .combinedClickable(onClick = { onOpen(c) }, onLongClick = { confirm = c })
                        .padding(12.dp),
                    verticalAlignment = Alignment.CenterVertically,
                    horizontalArrangement = Arrangement.spacedBy(12.dp),
                ) {
                    Box(Modifier.size(38.dp).background(NotesTheme.accentFill, RoundedCornerShape(10.dp)), contentAlignment = Alignment.Center) {
                        Icon(Icons.Outlined.ChatBubbleOutline, null, tint = NotesTheme.accentInk, modifier = Modifier.size(18.dp))
                    }
                    Column(Modifier.weight(1f), verticalArrangement = Arrangement.spacedBy(2.dp)) {
                        BasicText(
                            c.title ?: c.preview ?: "Chat",
                            style = NotesTheme.body(15, NotesTheme.ink, FontWeight.SemiBold, 20.sp),
                            maxLines = 1,
                            overflow = TextOverflow.Ellipsis,
                        )
                        val sub = listOfNotNull(
                            c.noteTitle ?: if (c.noteId == null) "All notes" else null,
                            c.updatedAt?.let { NoteDates.parse(it) }?.let { NoteDates.dayAndTime(it, LocalDate.now()) },
                        ).joinToString(" · ")
                        BasicText(sub, style = NotesTheme.body(13, NotesTheme.ink3, line = 18.sp), maxLines = 1, overflow = TextOverflow.Ellipsis)
                    }
                    Icon(Icons.Rounded.ChevronRight, null, tint = NotesTheme.ink4, modifier = Modifier.size(18.dp))
                }
            }
        }
        PrimaryButton(
            "New chat",
            Modifier.align(Alignment.BottomCenter).navigationBarsPadding().padding(bottom = 14.dp),
            icon = Icons.Outlined.EditNote,
            height = 50.dp,
            onClick = onNew,
        )
    }
    confirm?.let { c ->
        FormDialog(
            title = "Delete this chat?",
            confirm = "Delete",
            canConfirm = true,
            onConfirm = { onDelete(c.id); confirm = null },
            onDismiss = { confirm = null },
        ) {}
    }
}

/** Every template: tap to edit, + to make one. */
@Composable
fun TemplatesScreen(templates: List<NoteTemplate>, onBack: () -> Unit, onOpen: (String?) -> Unit) {
    LazyColumn(
        Modifier.fillMaxSize().background(NotesTheme.surface).statusBarsPadding(),
        contentPadding = PaddingValues(start = 20.dp, end = 20.dp, bottom = 60.dp),
    ) {
        item { PageHeader("Templates", onBack) { RoundIcon(Icons.Rounded.Add, "New template") { onOpen(null) } } }
        items(templates, key = { it.id }) { t ->
            Row(
                Modifier.padding(bottom = 8.dp).fillMaxWidth().card().pressable { onOpen(t.id) }.padding(12.dp),
                verticalAlignment = Alignment.CenterVertically,
                horizontalArrangement = Arrangement.spacedBy(12.dp),
            ) {
                Box(Modifier.size(38.dp).background(NotesTheme.soft, RoundedCornerShape(10.dp)), contentAlignment = Alignment.Center) {
                    Icon(Icons.Outlined.Dashboard, null, tint = NotesTheme.ink2, modifier = Modifier.size(18.dp))
                }
                Column(Modifier.weight(1f), verticalArrangement = Arrangement.spacedBy(2.dp)) {
                    BasicText(t.name, style = NotesTheme.body(15, NotesTheme.ink, FontWeight.SemiBold, 20.sp), maxLines = 1)
                    BasicText(
                        t.sections.joinToString(" · ") { it.heading },
                        style = NotesTheme.body(13, NotesTheme.ink3, line = 18.sp),
                        maxLines = 1,
                        overflow = TextOverflow.Ellipsis,
                    )
                }
                if (t.builtin) BasicText("Built-in", style = NotesTheme.body(12, NotesTheme.ink4))
                Icon(Icons.Rounded.ChevronRight, null, tint = NotesTheme.ink4, modifier = Modifier.size(18.dp))
            }
        }
    }
}

/** Name and sections (heading + guidance) of one template. Built-ins can't be deleted. */
@Composable
fun TemplateEditScreen(
    template: NoteTemplate?,
    onBack: () -> Unit,
    onSave: (String, List<TemplateSection>) -> Unit,
    onDelete: (() -> Unit)?,
) {
    var name by remember(template?.id) { mutableStateOf(template?.name ?: "") }
    val sections = remember(template?.id) {
        mutableStateListOf<TemplateSection>().apply { addAll(template?.sections ?: listOf(TemplateSection("", ""))) }
    }
    var confirm by remember { mutableStateOf(false) }
    val canSave = name.isNotBlank() && sections.any { it.heading.isNotBlank() }
    LazyColumn(
        Modifier.fillMaxSize().background(NotesTheme.surface).statusBarsPadding().imePadding(),
        contentPadding = PaddingValues(start = 20.dp, end = 20.dp, bottom = 60.dp),
        verticalArrangement = Arrangement.spacedBy(12.dp),
    ) {
        item {
            Column {
                Row(Modifier.fillMaxWidth().padding(top = 10.dp), verticalAlignment = Alignment.CenterVertically) {
                    RoundIcon(Icons.Rounded.ArrowBackIosNew, "Back", onClick = onBack)
                    Spacer(Modifier.weight(1f))
                    PrimaryButton("Save", height = 38.dp) {
                        if (canSave) onSave(name.trim(), sections.filter { it.heading.isNotBlank() }.map { TemplateSection(it.heading.trim(), it.guidance.trim()) })
                    }
                }
                Box(Modifier.padding(top = 18.dp)) {
                    if (name.isEmpty()) BasicText("Template name", style = NotesTheme.display(30, 36).copy(color = NotesTheme.ink4))
                    BasicTextField(name, { name = it.replace("\n", "") }, Modifier.fillMaxWidth(), textStyle = NotesTheme.display(30, 36), cursorBrush = SolidColor(NotesTheme.accent))
                }
            }
        }
        item { SectionLabel("Sections") }
        itemsIndexed(sections) { i, sec ->
            Column(Modifier.fillMaxWidth().card().padding(14.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
                Row(verticalAlignment = Alignment.CenterVertically) {
                    PlainField(sec.heading, "Heading", NotesTheme.body(16, NotesTheme.ink, FontWeight.SemiBold, 22.sp), Modifier.weight(1f)) {
                        sections[i] = sec.copy(heading = it.replace("\n", ""))
                    }
                    if (sections.size > 1) {
                        Icon(Icons.Rounded.Close, "Remove section", tint = NotesTheme.ink4, modifier = Modifier.size(18.dp).pressable { sections.removeAt(i) })
                    }
                }
                PlainField(sec.guidance, "What to capture", NotesTheme.body(14, NotesTheme.ink2, line = 20.sp), Modifier.fillMaxWidth().heightIn(min = 20.dp)) {
                    sections[i] = sec.copy(guidance = it)
                }
            }
        }
        item {
            Row(
                Modifier.clip(RoundedCornerShape(12.dp)).pressable { sections.add(TemplateSection("", "")) }.padding(vertical = 10.dp),
                verticalAlignment = Alignment.CenterVertically,
                horizontalArrangement = Arrangement.spacedBy(8.dp),
            ) {
                Icon(Icons.Rounded.Add, null, tint = NotesTheme.ink3, modifier = Modifier.size(16.dp))
                BasicText("Add section", style = NotesTheme.body(15, NotesTheme.ink3, FontWeight.Medium))
            }
        }
        if (onDelete != null) {
            item {
                BasicText(
                    "Delete template",
                    style = NotesTheme.body(15, DANGER, FontWeight.Medium),
                    modifier = Modifier.padding(top = 16.dp).pressable { confirm = true }.padding(vertical = 8.dp),
                )
            }
        }
    }
    if (confirm && onDelete != null) {
        FormDialog("Delete this template?", "Delete", true, { confirm = false; onDelete() }, { confirm = false }) {}
    }
}

@Composable
private fun PlainField(value: String, placeholder: String, style: TextStyle, modifier: Modifier, onChange: (String) -> Unit) {
    Box(modifier) {
        if (value.isEmpty()) BasicText(placeholder, style = style.copy(color = NotesTheme.ink4))
        BasicTextField(value, onChange, Modifier.fillMaxWidth(), textStyle = style, cursorBrush = SolidColor(NotesTheme.accent))
    }
}
