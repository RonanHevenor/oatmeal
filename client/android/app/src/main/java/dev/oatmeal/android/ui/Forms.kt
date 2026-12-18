package dev.oatmeal.android.ui

import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.border
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.ColumnScope
import androidx.compose.foundation.layout.size
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.outlined.Dashboard
import androidx.compose.material.icons.outlined.Edit
import androidx.compose.material.icons.rounded.Check
import androidx.compose.material.icons.rounded.ExpandMore
import androidx.compose.material3.DropdownMenu
import androidx.compose.material3.DropdownMenuItem
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.Icon
import androidx.compose.material3.MenuDefaults
import androidx.compose.ui.Alignment
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.vector.ImageVector
import dev.oatmeal.android.net.NoteTemplate
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.BasicText
import androidx.compose.foundation.text.BasicTextField
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.SolidColor
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp

val DANGER = Color(0xFFD1342F)

/** A small white dialog with a serif title, fields, and Cancel / confirm (and optionally a destructive action). */
@Composable
fun FormDialog(
    title: String,
    confirm: String,
    canConfirm: Boolean,
    onConfirm: () -> Unit,
    onDismiss: () -> Unit,
    destructive: Pair<String, () -> Unit>? = null,
    content: @Composable () -> Unit,
) {
    AlertDialog(
        onDismissRequest = onDismiss,
        containerColor = NotesTheme.surface,
        shape = RoundedCornerShape(24.dp),
        title = { Text(title, style = NotesTheme.display(22, 28)) },
        text = { Column(verticalArrangement = Arrangement.spacedBy(14.dp)) { content() } },
        confirmButton = {
            Row {
                destructive?.let { (label, action) ->
                    TextButton(action) { Text(label, color = DANGER, fontWeight = FontWeight.SemiBold) }
                    Spacer(Modifier.weight(1f))
                }
                TextButton(onDismiss) { Text("Cancel", color = NotesTheme.ink2) }
                TextButton(onConfirm, enabled = canConfirm) {
                    Text(confirm, color = if (canConfirm) NotesTheme.ink else NotesTheme.ink4, fontWeight = FontWeight.SemiBold)
                }
            }
        },
    )
}

@Composable
fun FormField(label: String, value: String, onChange: (String) -> Unit, singleLine: Boolean = true, minHeight: Int = 0) {
    Column(verticalArrangement = Arrangement.spacedBy(6.dp)) {
        BasicText(label, style = NotesTheme.body(13, NotesTheme.ink3, FontWeight.Medium))
        BasicTextField(
            value,
            onChange,
            Modifier
                .fillMaxWidth()
                .heightIn(min = minHeight.dp)
                .card(RoundedCornerShape(12.dp))
                .padding(horizontal = 14.dp, vertical = 12.dp),
            singleLine = singleLine,
            textStyle = NotesTheme.body(16, NotesTheme.ink, line = 22.sp),
            cursorBrush = SolidColor(NotesTheme.accent),
        )
    }
}

/** Asks for one name, e.g. for a folder. */
@Composable
fun NameDialog(title: String, initial: String, confirm: String, onConfirm: (String) -> Unit, onDismiss: () -> Unit, onDelete: (() -> Unit)? = null) {
    var name by remember { mutableStateOf(initial) }
    FormDialog(
        title = title,
        confirm = confirm,
        canConfirm = name.isNotBlank(),
        onConfirm = { onConfirm(name.trim()) },
        onDismiss = onDismiss,
        destructive = onDelete?.let { "Delete" to it },
    ) {
        FormField("Name", name, { name = it })
    }
}

@Composable
fun OatMenu(expanded: Boolean, onDismiss: () -> Unit, content: @Composable ColumnScope.() -> Unit) {
    DropdownMenu(
        expanded,
        onDismiss,
        shape = RoundedCornerShape(14.dp),
        containerColor = NotesTheme.raised,
        border = BorderStroke(0.5.dp, NotesTheme.hairline),
        content = content,
    )
}

@Composable
fun OatMenuItem(text: String, icon: ImageVector? = null, color: Color = NotesTheme.ink, checked: Boolean = false, onClick: () -> Unit) {
    DropdownMenuItem(
        { Text(text, fontWeight = if (checked) FontWeight.SemiBold else null) },
        onClick,
        leadingIcon = icon?.let { { Icon(it, null, Modifier.size(18.dp)) } },
        trailingIcon = if (checked) {
            { Icon(Icons.Rounded.Check, null, Modifier.size(18.dp), tint = NotesTheme.accent) }
        } else {
            null
        },
        colors = MenuDefaults.itemColors(textColor = color, leadingIconColor = if (color == NotesTheme.ink) NotesTheme.ink2 else color),
    )
}

@Composable
fun OatMenuDivider() = HorizontalDivider(color = NotesTheme.hairline, thickness = 0.5.dp)

/** "Auto" or the template's name, with a chevron, opening the template menu. */
@Composable
fun TemplateChip(current: String, templates: List<NoteTemplate>, onPick: (String) -> Unit, onEdit: () -> Unit) {
    var open by remember { mutableStateOf(false) }
    val name = if (current == "auto") "Auto" else templates.firstOrNull { it.id == current }?.name ?: "Auto"
    Box {
        Row(
            Modifier
                .border(0.5.dp, NotesTheme.hairline, RoundedCornerShape(8.dp))
                .clip(RoundedCornerShape(8.dp))
                .pressable { open = true }
                .padding(start = 10.dp, end = 6.dp, top = 6.dp, bottom = 6.dp),
            verticalAlignment = Alignment.CenterVertically,
            horizontalArrangement = Arrangement.spacedBy(5.dp),
        ) {
            Icon(Icons.Outlined.Dashboard, null, tint = NotesTheme.ink2, modifier = Modifier.size(13.dp))
            BasicText(name, style = NotesTheme.body(13, NotesTheme.ink2, line = 18.sp), maxLines = 1)
            Icon(Icons.Rounded.ExpandMore, null, tint = NotesTheme.ink3, modifier = Modifier.size(16.dp))
        }
        OatMenu(open, { open = false }) {
            OatMenuItem("Auto", checked = current == "auto") { open = false; onPick("auto") }
            for (t in templates) OatMenuItem(t.name, checked = current == t.id) { open = false; onPick(t.id) }
            OatMenuDivider()
            OatMenuItem("Edit templates…", Icons.Outlined.Edit) { open = false; onEdit() }
        }
    }
}
