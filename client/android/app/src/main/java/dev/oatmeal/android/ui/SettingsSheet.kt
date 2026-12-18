package dev.oatmeal.android.ui

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.imePadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.BasicText
import androidx.compose.foundation.text.BasicTextField
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.material3.BottomSheetDefaults
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.ModalBottomSheet
import androidx.compose.material3.rememberModalBottomSheetState
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.mutableLongStateOf
import androidx.compose.foundation.layout.height
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.foundation.background
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.SolidColor
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.ImeAction
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.text.input.PasswordVisualTransformation
import androidx.compose.ui.text.input.VisualTransformation
import androidx.compose.ui.unit.dp
import dev.oatmeal.android.data.LANGUAGES
import dev.oatmeal.android.data.ServerSettings
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.rounded.ExpandMore
import androidx.compose.material3.Icon
import dev.oatmeal.android.logic.relativeTime
import kotlinx.coroutines.launch

@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun SettingsSheet(settings: ServerSettings, reachable: Boolean, onSave: (ServerSettings) -> Unit, onDismiss: () -> Unit) {
    var language by remember { mutableStateOf(settings.language) }
    var languageMenu by remember { mutableStateOf(false) }
    val state = rememberModalBottomSheetState(skipPartiallyExpanded = true)
    val scope = rememberCoroutineScope()
    var url by remember { mutableStateOf(settings.url) }
    var token by remember { mutableStateOf(settings.token) }

    ModalBottomSheet(
        onDismissRequest = onDismiss,
        sheetState = state,
        containerColor = NotesTheme.surface,
        shape = RoundedCornerShape(topStart = 24.dp, topEnd = 24.dp),
        dragHandle = { BottomSheetDefaults.DragHandle(color = NotesTheme.ink4.copy(alpha = 0.5f)) },
    ) {
        Column(
            Modifier.fillMaxWidth().imePadding().padding(start = 20.dp, end = 20.dp, bottom = 24.dp),
            verticalArrangement = Arrangement.spacedBy(14.dp),
        ) {
            Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(10.dp)) {
                BasicText("Settings", style = NotesTheme.display(26, 32), modifier = Modifier.weight(1f))
                Box(Modifier.size(8.dp).clip(CircleShape).background(if (reachable) Color(0xFF34C759) else NotesTheme.ink4.copy(alpha = 0.5f)))
                BasicText(if (reachable) "Connected" else "Offline", style = NotesTheme.body(13, NotesTheme.ink3))
            }
            Field("Server", url, { url = it }, KeyboardType.Uri, ImeAction.Next, VisualTransformation.None)
            Field("Token", token, { token = it }, KeyboardType.Password, ImeAction.Done, PasswordVisualTransformation())
            Column(verticalArrangement = Arrangement.spacedBy(6.dp)) {
                BasicText("Transcript language", style = NotesTheme.body(13, NotesTheme.ink3, FontWeight.Medium))
                Box {
                    Row(
                        Modifier.fillMaxWidth().card(RoundedCornerShape(12.dp)).pressable { languageMenu = true }.padding(horizontal = 14.dp, vertical = 13.dp),
                        verticalAlignment = Alignment.CenterVertically,
                    ) {
                        BasicText(LANGUAGES.firstOrNull { it.second == language }?.first ?: "Auto", style = NotesTheme.body(16, NotesTheme.ink), modifier = Modifier.weight(1f))
                        Icon(Icons.Rounded.ExpandMore, null, tint = NotesTheme.ink3, modifier = Modifier.size(18.dp))
                    }
                    OatMenu(languageMenu, { languageMenu = false }) {
                        for ((label, code) in LANGUAGES) OatMenuItem(label, checked = code == language) { language = code; languageMenu = false }
                    }
                }
            }
            PrimaryButton("Save", Modifier.fillMaxWidth().padding(top = 6.dp)) {
                onSave(ServerSettings(url, token, language))
                scope.launch { state.hide() }.invokeOnCompletion { onDismiss() }
            }
        }
    }
}

@Composable
private fun Field(
    label: String,
    value: String,
    onChange: (String) -> Unit,
    keyboard: KeyboardType,
    action: ImeAction,
    transformation: VisualTransformation,
) {
    Column(verticalArrangement = Arrangement.spacedBy(6.dp)) {
        BasicText(label, style = NotesTheme.body(13, NotesTheme.ink3, FontWeight.Medium))
        BasicTextField(
            value,
            onChange,
            Modifier.fillMaxWidth().card(RoundedCornerShape(12.dp)).padding(horizontal = 14.dp, vertical = 13.dp),
            singleLine = true,
            textStyle = NotesTheme.body(16, NotesTheme.ink),
            cursorBrush = SolidColor(NotesTheme.accent),
            visualTransformation = transformation,
            keyboardOptions = KeyboardOptions(keyboardType = keyboard, imeAction = action, autoCorrectEnabled = false),
        )
    }
}

/** Where the app sends notes, and whether it can reach it right now. */
@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun ConnectionSheet(connection: Connection, onCheck: () -> Unit, onDismiss: () -> Unit) {
    var now by remember { mutableLongStateOf(System.currentTimeMillis()) }
    LaunchedEffect(Unit) {
        while (true) {
            now = System.currentTimeMillis()
            kotlinx.coroutines.delay(1_000)
        }
    }
    ModalBottomSheet(
        onDismissRequest = onDismiss,
        sheetState = rememberModalBottomSheetState(skipPartiallyExpanded = true),
        containerColor = NotesTheme.surface,
        shape = RoundedCornerShape(topStart = 24.dp, topEnd = 24.dp),
        dragHandle = { BottomSheetDefaults.DragHandle(color = NotesTheme.ink4.copy(alpha = 0.5f)) },
    ) {
        Column(Modifier.fillMaxWidth().padding(start = 20.dp, end = 20.dp, bottom = 24.dp), verticalArrangement = Arrangement.spacedBy(14.dp)) {
            BasicText("Connection", style = NotesTheme.display(26, 32))
            Column(Modifier.fillMaxWidth().card(RoundedCornerShape(14.dp))) {
                InfoRow("Server", connection.host)
                InfoRow("Status", if (!connection.checked) "Checking" else if (connection.reachable) "Connected" else "Not connected") {
                    StatusDot(connection)
                }
                InfoRow("Last checked", connection.lastCheckedAt?.let { relativeTime(it, now) } ?: "Never")
                InfoRow("Latency", connection.latencyMs?.takeIf { connection.reachable }?.let { "$it ms" } ?: "—")
                InfoRow("Model", connection.model ?: "—", last = true)
            }
            Box(Modifier.fillMaxWidth()) {
                PrimaryButton(if (connection.checking) "Checking…" else "Check now", Modifier.fillMaxWidth(), onClick = onCheck)
            }
        }
    }
}

@Composable
fun StatusDot(c: Connection, size: androidx.compose.ui.unit.Dp = 8.dp) {
    val color = when {
        !c.checked -> NotesTheme.ink4.copy(alpha = 0.5f)
        c.reachable -> Color(0xFF34C759)
        else -> Color(0xFFE5484D)
    }
    Box(Modifier.size(size).clip(CircleShape).background(color))
}

@Composable
private fun InfoRow(label: String, value: String, last: Boolean = false, lead: @Composable (() -> Unit)? = null) {
    Column {
        Row(Modifier.fillMaxWidth().padding(horizontal = 14.dp, vertical = 13.dp), verticalAlignment = Alignment.CenterVertically) {
            BasicText(label, style = NotesTheme.body(15, NotesTheme.ink3), modifier = Modifier.weight(1f))
            Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                lead?.invoke()
                BasicText(value, style = NotesTheme.body(15, NotesTheme.ink, FontWeight.Medium), maxLines = 1)
            }
        }
        if (!last) Box(Modifier.fillMaxWidth().padding(start = 14.dp).height(0.5.dp).background(NotesTheme.hairline))
    }
}
