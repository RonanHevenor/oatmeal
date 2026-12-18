package dev.oatmeal.android.ui

import androidx.activity.compose.BackHandler
import androidx.compose.animation.AnimatedContent
import androidx.compose.animation.core.FastOutSlowInEasing
import androidx.compose.animation.core.tween
import androidx.compose.animation.fadeIn
import androidx.compose.animation.fadeOut
import androidx.compose.animation.slideInHorizontally
import androidx.compose.animation.slideOutHorizontally
import androidx.compose.animation.togetherWith
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.SideEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import dev.oatmeal.android.calendar.UpcomingEvent
import dev.oatmeal.android.net.ChatSummary
import dev.oatmeal.android.notes.SearchRow
import dev.oatmeal.android.notes.groupNotes
import dev.oatmeal.android.notes.searchRows
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch
import java.time.LocalDate

/**
 * Everything on screen. [requestMic] runs its callback once the mic permission is granted;
 * [requestCalendar] asks for calendar access.
 */
@Composable
fun AppRoot(vm: MainViewModel, requestMic: (() -> Unit) -> Unit, requestCalendar: () -> Unit) {
    val stack by vm.stack.collectAsStateWithLifecycle()
    val session by vm.session.collectAsStateWithLifecycle()
    val draft by vm.draft.collectAsStateWithLifecycle()
    val items by vm.items.collectAsStateWithLifecycle()
    val details by vm.details.collectAsStateWithLifecycle()
    val refreshing by vm.refreshing.collectAsStateWithLifecycle()
    val waiting by vm.waiting.collectAsStateWithLifecycle()
    val ended by vm.ended.collectAsStateWithLifecycle()
    val events by vm.events.collectAsStateWithLifecycle()
    val access by vm.calendarAccess.collectAsStateWithLifecycle()
    val settings by vm.settings.collectAsStateWithLifecycle()
    val reachable by vm.reachable.collectAsStateWithLifecycle()
    val connection by vm.connection.collectAsStateWithLifecycle()
    val templates by vm.templates.collectAsStateWithLifecycle()
    val recipes by vm.recipes.collectAsStateWithLifecycle()
    val folders by vm.folders.collectAsStateWithLifecycle()
    val folder by vm.folder.collectAsStateWithLifecycle()
    val chats by vm.chats.collectAsStateWithLifecycle()
    val scope = rememberCoroutineScope()

    var query by rememberSaveable { mutableStateOf("") }
    var results by remember { mutableStateOf<List<SearchRow>?>(null) }
    var ask by remember { mutableStateOf<AskRequest?>(null) }
    var showSettings by remember { mutableStateOf(false) }
    var showConnection by remember { mutableStateOf(false) }
    var showTranscript by remember { mutableStateOf(false) }

    // Server search, 300 ms after typing stops; the local title filter when the server can't be reached.
    LaunchedEffect(query) {
        val q = query.trim()
        if (q.isEmpty()) {
            results = null
            return@LaunchedEffect
        }
        delay(300)
        results = searchRows(vm.search(q), items + waiting, q)
    }

    val days = remember(items, waiting, folder) {
        val inFolder = if (folder == null) items else items.filter { it.folder == folder }
        groupNotes(inFolder, if (folder == null) waiting else emptyList(), LocalDate.now())
    }

    BackHandler(enabled = stack.size > 1) { vm.back() }
    LaunchedEffect(session == null, stack.last()) {
        if (session == null && stack.last() == Screen.Live) vm.back()
    }

    val start = { title: String, attendees: List<String> ->
        if (session != null) vm.open(Screen.Live) else requestMic { vm.startNote(title, attendees) }
    }

    fun openChat(c: ChatSummary) {
        scope.launch {
            val d = vm.chat(c.id)
            val target = c.noteId?.let { AskTarget.Note(it) } ?: AskTarget.All
            ask = AskRequest(target, c.noteTitle ?: c.title ?: "Chat", chatId = c.id, turns = d?.turns ?: emptyList(), showRecipes = false)
        }
    }

    val top = stack.last()
    var prevSize by remember { mutableIntStateOf(stack.size) }
    val forward = stack.size >= prevSize
    SideEffect { prevSize = stack.size }
    AnimatedContent(
        targetState = top,
        modifier = Modifier.fillMaxSize().background(NotesTheme.surface),
        transitionSpec = {
            val dur = 320
            if (forward) {
                (slideInHorizontally(tween(dur, easing = FastOutSlowInEasing)) { it / 3 } + fadeIn(tween(dur)))
                    .togetherWith(slideOutHorizontally(tween(dur, easing = FastOutSlowInEasing)) { -it / 6 } + fadeOut(tween(dur / 2)))
            } else {
                (slideInHorizontally(tween(dur, easing = FastOutSlowInEasing)) { -it / 6 } + fadeIn(tween(dur)))
                    .togetherWith(slideOutHorizontally(tween(dur, easing = FastOutSlowInEasing)) { it / 3 } + fadeOut(tween(dur / 2)))
            }
        },
        label = "screens",
    ) { screen ->
        Box(Modifier.fillMaxSize().background(NotesTheme.surface)) {
            when (screen) {
                Screen.Home -> HomeScreen(
                    days = days,
                    query = query,
                    onQuery = { query = it },
                    refreshing = refreshing,
                    onRefresh = vm::refresh,
                    events = events,
                    calendarAccess = access,
                    onConnectCalendar = requestCalendar,
                    session = session,
                    draft = draft,
                    onOpenNote = { vm.open(Screen.Note(it)) },
                    onNewNote = { start("", emptyList()) },
                    onStartEvent = { e: UpcomingEvent -> start(e.title, e.attendees) },
                    onOpenLive = { vm.open(Screen.Live) },
                    onAsk = { vm.open(Screen.Chats) },
                    onSettings = { showSettings = true },
                    connection = connection,
                    onConnection = {
                        showConnection = true
                        vm.checkNow()
                    },
                    folders = folders,
                    folder = folder,
                    onFolder = vm::selectFolder,
                    onNewFolder = vm::createFolder,
                    onRenameFolder = vm::renameFolder,
                    onDeleteFolder = vm::deleteFolder,
                    results = results,
                )
                Screen.Live -> {
                    // Keeps the last session on screen while the page animates away after End.
                    var shown by remember { mutableStateOf(session) }
                    session?.let { shown = it }
                    shown?.let { s ->
                        LiveNoteScreen(
                            s,
                            draft,
                            vm::updateDraft,
                            vm::back,
                            vm::togglePause,
                            vm::endNote,
                            templates = templates,
                            onEditTemplates = { vm.open(Screen.Templates) },
                            onAsk = { seed -> ask = AskRequest(AskTarget.Live(s.id), draft.title.ifBlank { "New note" }, seed, showRecipes = false) },
                            onTranscript = { showTranscript = true },
                        )
                    }
                }
                is Screen.Note -> {
                    val id = screen.id
                    val summary = items.firstOrNull { it.id == id } ?: waiting.firstOrNull { it.id == id } ?: ended[id]
                    var lastChat by remember(id) { mutableStateOf<ChatSummary?>(null) }
                    LaunchedEffect(id, chats) { lastChat = vm.chatsFor(id).maxByOrNull { it.updatedAt ?: "" } }
                    NoteScreen(
                        id = id,
                        summary = summary,
                        detail = details[id],
                        onServer = details[id] != null || items.any { it.id == id },
                        onBack = vm::back,
                        onRename = { vm.rename(id, it) },
                        onRegenerate = { vm.regenerate(id) },
                        onDelete = { vm.delete(id) },
                        onAsk = { ask = it },
                        recipes = recipes,
                        templates = templates,
                        folders = folders,
                        onSaveNotes = { vm.saveNotes(id, it) },
                        onPickTemplate = { vm.useTemplate(id, it) },
                        onEditTemplates = { vm.open(Screen.Templates) },
                        onMoveToFolder = { vm.moveToFolder(id, it) },
                        lastChat = lastChat,
                        onContinueChat = ::openChat,
                    )
                }
                Screen.Chats -> ChatsScreen(
                    chats = chats,
                    onBack = vm::back,
                    onNew = { ask = AskRequest(AskTarget.All, "All notes") },
                    onOpen = ::openChat,
                    onDelete = vm::deleteChat,
                )
                Screen.Templates -> TemplatesScreen(templates, vm::back) { vm.open(Screen.TemplateEdit(it)) }
                is Screen.TemplateEdit -> {
                    val t = templates.firstOrNull { it.id == screen.id }
                    TemplateEditScreen(
                        template = t,
                        onBack = vm::back,
                        onSave = { name, sections -> vm.saveTemplate(screen.id, name, sections) },
                        onDelete = if (t != null && !t.builtin) ({ vm.deleteTemplate(t.id) }) else null,
                    )
                }
            }
        }
    }

    ask?.let { req ->
        AskSheet(req, recipes, vm::ask, vm::saveRecipe, vm::deleteRecipe) { ask = null }
    }
    val live = session
    if (showTranscript && live != null) LiveTranscriptSheet(live.id, vm::live) { showTranscript = false }
    if (showSettings) SettingsSheet(settings, reachable, vm::saveSettings) { showSettings = false }
    if (showConnection) ConnectionSheet(connection, vm::checkNow) { showConnection = false }
}
