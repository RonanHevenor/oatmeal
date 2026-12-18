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
import androidx.compose.foundation.layout.fillMaxHeight
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.imePadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.widthIn
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.lazy.rememberLazyListState
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.BasicText
import androidx.compose.foundation.text.BasicTextField
import androidx.compose.foundation.text.selection.SelectionContainer
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.outlined.Close
import androidx.compose.material.icons.outlined.ContentCopy
import androidx.compose.material.icons.rounded.Add
import androidx.compose.material.icons.rounded.ArrowUpward
import androidx.compose.material.icons.rounded.AutoAwesome
import androidx.compose.material3.BottomSheetDefaults
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.Icon
import androidx.compose.material3.ModalBottomSheet
import androidx.compose.material3.rememberModalBottomSheetState
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateListOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.focus.FocusRequester
import androidx.compose.ui.focus.focusRequester
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.SolidColor
import androidx.compose.ui.platform.LocalClipboardManager
import androidx.compose.ui.text.AnnotatedString
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import dev.oatmeal.android.net.AskResult
import dev.oatmeal.android.net.ChatTurn
import dev.oatmeal.android.net.Recipe
import kotlinx.coroutines.launch

/** An Ask sheet to open: [seed] is sent straight away; [chatId] and [turns] continue an earlier chat. */
data class AskRequest(
    val target: AskTarget,
    val title: String,
    val seed: String? = null,
    val chatId: String? = null,
    val turns: List<ChatTurn> = emptyList(),
    val showRecipes: Boolean = true,
)

/** Chat about one note, all of them, or the note recording right now. */
@OptIn(ExperimentalMaterial3Api::class, ExperimentalFoundationApi::class)
@Composable
fun AskSheet(
    request: AskRequest,
    recipes: List<Recipe>,
    ask: suspend (AskTarget, String, List<ChatTurn>, String?) -> AskResult?,
    onSaveRecipe: (String?, String, String) -> Unit,
    onDeleteRecipe: (String) -> Unit,
    onDismiss: () -> Unit,
) {
    val state = rememberModalBottomSheetState(skipPartiallyExpanded = true)
    val scope = rememberCoroutineScope()
    val turns = remember(request) { mutableStateListOf<ChatTurn>().apply { addAll(request.turns) } }
    var chatId by remember(request) { mutableStateOf(request.chatId) }
    var input by remember(request) { mutableStateOf("") }
    var thinking by remember(request) { mutableStateOf(false) }
    var failed by remember(request) { mutableStateOf(false) }
    var editRecipe by remember { mutableStateOf<Recipe?>(null) }
    var creating by remember { mutableStateOf(false) }
    val list = rememberLazyListState()
    val focus = remember { FocusRequester() }
    val clipboard = LocalClipboardManager.current

    fun send(text: String) {
        val q = text.trim()
        if (q.isEmpty() || thinking) return
        val history = turns.toList()
        turns += ChatTurn("user", q)
        input = ""
        failed = false
        thinking = true
        scope.launch {
            val r = ask(request.target, q, history, chatId)
            thinking = false
            if (r != null) {
                turns += ChatTurn("assistant", r.answer)
                r.chatId?.let { chatId = it }
            } else {
                failed = true
            }
        }
    }

    LaunchedEffect(request) {
        if (request.seed != null) send(request.seed)
    }
    LaunchedEffect(turns.size, thinking, failed) {
        val last = list.layoutInfo.totalItemsCount - 1
        if (last >= 0) list.animateScrollToItem(last)
    }

    ModalBottomSheet(
        onDismissRequest = onDismiss,
        sheetState = state,
        containerColor = NotesTheme.surface,
        shape = RoundedCornerShape(topStart = 24.dp, topEnd = 24.dp),
        dragHandle = { BottomSheetDefaults.DragHandle(color = NotesTheme.ink4.copy(alpha = 0.5f)) },
    ) {
        Column(Modifier.fillMaxWidth().fillMaxHeight(0.94f).imePadding()) {
            Row(Modifier.fillMaxWidth().padding(start = 20.dp, end = 20.dp, bottom = 8.dp), verticalAlignment = Alignment.CenterVertically) {
                BasicText(
                    request.title,
                    style = NotesTheme.body(15, NotesTheme.ink, FontWeight.SemiBold),
                    maxLines = 1,
                    overflow = TextOverflow.Ellipsis,
                    modifier = Modifier.weight(1f),
                )
                RoundIcon(Icons.Outlined.Close, "Close") { scope.launch { state.hide() }.invokeOnCompletion { onDismiss() } }
            }
            LazyColumn(
                Modifier.weight(1f).fillMaxWidth(),
                state = list,
                contentPadding = PaddingValues(20.dp),
                verticalArrangement = Arrangement.spacedBy(16.dp),
            ) {
                if (turns.isEmpty() && !thinking && request.showRecipes) {
                    item(key = "recipes") {
                        Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
                            for (r in recipes) {
                                Row(
                                    Modifier
                                        .fillMaxWidth()
                                        .card(RoundedCornerShape(12.dp))
                                        .combinedClickable(
                                            onClick = { send(r.prompt) },
                                            onLongClick = { if (!r.builtin) editRecipe = r },
                                        )
                                        .padding(horizontal = 14.dp, vertical = 13.dp),
                                    verticalAlignment = Alignment.CenterVertically,
                                    horizontalArrangement = Arrangement.spacedBy(10.dp),
                                ) {
                                    Icon(Icons.Rounded.AutoAwesome, null, tint = NotesTheme.accent, modifier = Modifier.size(16.dp))
                                    BasicText(r.label, style = NotesTheme.body(15, NotesTheme.ink, FontWeight.Medium))
                                }
                            }
                            Row(
                                Modifier
                                    .fillMaxWidth()
                                    .clip(RoundedCornerShape(12.dp))
                                    .pressable { creating = true }
                                    .padding(horizontal = 14.dp, vertical = 13.dp),
                                verticalAlignment = Alignment.CenterVertically,
                                horizontalArrangement = Arrangement.spacedBy(10.dp),
                            ) {
                                Icon(Icons.Rounded.Add, null, tint = NotesTheme.ink3, modifier = Modifier.size(16.dp))
                                BasicText("Create recipe", style = NotesTheme.body(15, NotesTheme.ink3, FontWeight.Medium))
                            }
                        }
                    }
                }
                items(turns.size) { i ->
                    val t = turns[i]
                    if (t.role == "user") {
                        Row(Modifier.fillMaxWidth()) {
                            Spacer(Modifier.weight(1f).widthIn(min = 40.dp))
                            SelectionContainer {
                                BasicText(
                                    t.content,
                                    style = NotesTheme.body(15, NotesTheme.ink, line = 21.sp),
                                    modifier = Modifier
                                        .widthIn(max = 300.dp)
                                        .background(NotesTheme.soft, RoundedCornerShape(16.dp))
                                        .padding(horizontal = 14.dp, vertical = 10.dp),
                                )
                            }
                        }
                    } else {
                        Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
                            SelectionContainer { NoteBody(t.content) }
                            Icon(
                                Icons.Outlined.ContentCopy,
                                "Copy",
                                tint = NotesTheme.ink3,
                                modifier = Modifier.size(16.dp).pressable { clipboard.setText(AnnotatedString(t.content)) },
                            )
                        }
                    }
                }
                if (thinking) item(key = "thinking") { Spinner(size = 18.dp) }
                if (failed) {
                    item(key = "failed") {
                        BasicText("Couldn't reach your Mac. Try again.", style = NotesTheme.body(14, NotesTheme.ink3))
                    }
                }
            }
            AskInput(input, { input = it }, thinking, focus) { send(input) }
        }
    }

    if (creating || editRecipe != null) {
        val r = editRecipe
        RecipeDialog(
            recipe = r,
            onSave = { label, prompt ->
                onSaveRecipe(r?.id, label, prompt)
                creating = false
                editRecipe = null
            },
            onDelete = r?.let { { onDeleteRecipe(it.id); editRecipe = null } },
            onDismiss = {
                creating = false
                editRecipe = null
            },
        )
    }
}

@Composable
fun AskInput(input: String, onInput: (String) -> Unit, busy: Boolean, focus: FocusRequester, onSend: () -> Unit) {
    val canSend = input.isNotBlank() && !busy
    Row(
        Modifier
            .padding(start = 16.dp, end = 16.dp, bottom = 12.dp)
            .fillMaxWidth()
            .card(RoundedCornerShape(22.dp))
            .padding(start = 16.dp, end = 7.dp, top = 7.dp, bottom = 7.dp),
        verticalAlignment = Alignment.CenterVertically,
        horizontalArrangement = Arrangement.spacedBy(8.dp),
    ) {
        Box(Modifier.weight(1f).heightIn(min = 30.dp), contentAlignment = Alignment.CenterStart) {
            if (input.isEmpty()) BasicText("Ask anything", style = NotesTheme.body(15, NotesTheme.ink4))
            BasicTextField(
                input,
                onInput,
                Modifier.fillMaxWidth().focusRequester(focus),
                textStyle = NotesTheme.body(15, NotesTheme.ink, line = 21.sp),
                cursorBrush = SolidColor(NotesTheme.accent),
                maxLines = 5,
            )
        }
        Box(
            Modifier
                .size(32.dp)
                .clip(CircleShape)
                .background(if (canSend) NotesTheme.black else NotesTheme.ink4.copy(alpha = 0.6f))
                .pressable(enabled = canSend, onClick = onSend),
            contentAlignment = Alignment.Center,
        ) {
            Icon(Icons.Rounded.ArrowUpward, "Send", tint = Color.White, modifier = Modifier.size(16.dp))
        }
    }
}

@Composable
private fun RecipeDialog(recipe: Recipe?, onSave: (String, String) -> Unit, onDelete: (() -> Unit)?, onDismiss: () -> Unit) {
    var label by remember { mutableStateOf(recipe?.label ?: "") }
    var prompt by remember { mutableStateOf(recipe?.prompt ?: "") }
    FormDialog(
        title = if (recipe == null) "New recipe" else "Edit recipe",
        confirm = "Save",
        canConfirm = label.isNotBlank() && prompt.isNotBlank(),
        onConfirm = { onSave(label.trim(), prompt.trim()) },
        onDismiss = onDismiss,
        destructive = onDelete?.let { "Delete" to it },
    ) {
        FormField("Label", label, { label = it })
        FormField("Prompt", prompt, { prompt = it }, singleLine = false, minHeight = 110)
    }
}
