@file:OptIn(
    androidx.compose.material3.ExperimentalMaterial3Api::class,
    androidx.compose.foundation.layout.ExperimentalLayoutApi::class,
)

package com.nokk.mobile.ui

import androidx.compose.foundation.lazy.LazyRow
import androidx.compose.material.icons.filled.Search
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.DropdownMenu
import androidx.compose.material3.DropdownMenuItem
import androidx.compose.material3.FilterChip
import androidx.compose.material3.HorizontalDivider
import androidx.compose.runtime.remember
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.platform.LocalSoftwareKeyboardController
import androidx.compose.ui.text.style.TextOverflow
import android.content.Intent
import com.nokk.mobile.data.Bot
import com.nokk.mobile.data.BotTemplate
import com.nokk.mobile.data.Pipeline
import com.nokk.mobile.data.PlannerItem
import com.nokk.mobile.data.Providers
import kotlinx.coroutines.delay
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.WindowInsets
import androidx.compose.foundation.layout.imePadding
import androidx.compose.foundation.layout.isImeVisible
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.layout.widthIn
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.lazy.rememberLazyListState
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.filled.Send
import androidx.compose.material.icons.filled.Add
import androidx.compose.material.icons.filled.Build
import androidx.compose.material.icons.filled.Check
import androidx.compose.material.icons.filled.Close
import androidx.compose.material.icons.filled.DateRange
import androidx.compose.material.icons.filled.Face
import androidx.compose.material.icons.filled.List
import androidx.compose.material.icons.filled.Home
import androidx.compose.material.icons.filled.Person
import androidx.compose.material.icons.filled.Refresh
import androidx.compose.material.icons.filled.Settings
import androidx.compose.material.icons.filled.Share
import androidx.compose.material.icons.filled.Warning
import androidx.compose.material3.Button
import androidx.compose.material3.ButtonDefaults
import androidx.compose.material3.Card
import androidx.compose.material3.Checkbox
import androidx.compose.material3.CardDefaults
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.FilledIconButton
import androidx.compose.material3.FilledTonalButton
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.LinearProgressIndicator
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.NavigationBar
import androidx.compose.material3.NavigationBarItem
import androidx.compose.material3.NavigationBarItemDefaults
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Scaffold
import androidx.compose.material3.SuggestionChip
import androidx.compose.material3.Surface
import androidx.compose.material3.Switch
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.focus.FocusRequester
import androidx.compose.ui.focus.focusRequester
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.text.input.PasswordVisualTransformation
import androidx.compose.ui.unit.dp
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import com.nokk.mobile.ChatViewModel
import com.nokk.mobile.UiState
import com.nokk.mobile.data.ChatMessage

private val AccentGradient = listOf(Color(0xFF9A8CFF), Color(0xFF5FD3C4))

@Composable
fun NokkApp(viewModel: ChatViewModel) {
    val state by viewModel.state.collectAsStateWithLifecycle()
    if (!state.loggedIn) {
        LoginScreen(state, onLogin = viewModel::login)
        return
    }
    Scaffold(
        modifier = Modifier.imePadding(),
        containerColor = MaterialTheme.colorScheme.background,
        bottomBar = {
            NavigationBar(containerColor = MaterialTheme.colorScheme.surfaceContainer) {
                if (state.can("chat")) {
                    NavigationBarItem(
                        selected = state.tab == ChatViewModel.TAB_CHAT,
                        onClick = { viewModel.setTab(ChatViewModel.TAB_CHAT) },
                        icon = { Icon(Icons.Filled.Home, contentDescription = null) },
                        label = { Text("Chat") },
                        colors = navColors(),
                    )
                }
                if (state.can("planner")) {
                    NavigationBarItem(
                        selected = state.tab == ChatViewModel.TAB_PLAN,
                        onClick = { viewModel.setTab(ChatViewModel.TAB_PLAN) },
                        icon = { Icon(Icons.Filled.DateRange, contentDescription = null) },
                        label = { Text("Piano") },
                        colors = navColors(),
                    )
                }
                if (state.can("bots")) {
                    NavigationBarItem(
                        selected = state.tab == ChatViewModel.TAB_BOTS,
                        onClick = { viewModel.setTab(ChatViewModel.TAB_BOTS) },
                        icon = { Icon(Icons.Filled.Face, contentDescription = null) },
                        label = { Text("Bot") },
                        colors = navColors(),
                    )
                }
                NavigationBarItem(
                    selected = state.tab == ChatViewModel.TAB_SETTINGS,
                    onClick = { viewModel.setTab(ChatViewModel.TAB_SETTINGS) },
                    icon = { Icon(Icons.Filled.Settings, contentDescription = null) },
                    label = { Text("Impostazioni") },
                    colors = navColors(),
                )
            }
        },
    ) { padding ->
        Column(Modifier.fillMaxSize().padding(padding)) {
            UpdateBanner(state, viewModel)
            Box(Modifier.fillMaxWidth().weight(1f)) {
                when (state.tab) {
                    ChatViewModel.TAB_CHAT -> ChatScreen(state, viewModel)
                    ChatViewModel.TAB_PLAN -> PlanScreen(state, viewModel)
                    ChatViewModel.TAB_BOTS -> BotsScreen(state, viewModel)
                    else -> SettingsScreen(state, viewModel)
                }
            }
        }
    }
}

@Composable
private fun navColors() = NavigationBarItemDefaults.colors(
    selectedIconColor = MaterialTheme.colorScheme.onPrimaryContainer,
    selectedTextColor = MaterialTheme.colorScheme.onSurface,
    indicatorColor = MaterialTheme.colorScheme.primaryContainer,
    unselectedIconColor = MaterialTheme.colorScheme.onSurfaceVariant,
    unselectedTextColor = MaterialTheme.colorScheme.onSurfaceVariant,
)

/** Marchio NOKK: cerchio con gradiente e iniziale. */
@Composable
private fun NokkLogo(size: Int = 56) {
    Box(
        modifier = Modifier
            .size(size.dp)
            .clip(CircleShape)
            .background(Brush.linearGradient(AccentGradient)),
        contentAlignment = Alignment.Center,
    ) {
        Text(
            "N",
            color = Color(0xFF171223),
            fontWeight = FontWeight.Black,
            style = MaterialTheme.typography.headlineSmall,
        )
    }
}

@Composable
private fun LoginScreen(state: UiState, onLogin: (String, String, String) -> Unit) {
    var baseUrl by rememberSaveable { mutableStateOf(state.baseUrl) }
    var username by rememberSaveable { mutableStateOf(state.username) }
    var password by rememberSaveable { mutableStateOf("") }
    Surface(Modifier.fillMaxSize(), color = MaterialTheme.colorScheme.background) {
        Box(
            Modifier
                .fillMaxSize()
                .imePadding()
                .background(
                    Brush.verticalGradient(
                        listOf(
                            MaterialTheme.colorScheme.primaryContainer.copy(alpha = 0.55f),
                            MaterialTheme.colorScheme.background,
                            MaterialTheme.colorScheme.background,
                        ),
                    ),
                ),
        ) {
            Column(
                modifier = Modifier
                    .fillMaxSize()
                    .verticalScroll(rememberScrollState())
                    .padding(horizontal = 24.dp, vertical = 40.dp),
                verticalArrangement = Arrangement.Center,
            ) {
                NokkLogo(64)
                Spacer(Modifier.height(18.dp))
                Text(
                    "NOKK",
                    style = MaterialTheme.typography.headlineLarge,
                    fontWeight = FontWeight.Black,
                )
                Text(
                    "Il tuo assistente, sui bot che hai già creato.",
                    style = MaterialTheme.typography.bodyMedium,
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                )
                Spacer(Modifier.height(28.dp))
                Card(
                    colors = CardDefaults.cardColors(
                        containerColor = MaterialTheme.colorScheme.surfaceContainer,
                    ),
                    shape = MaterialTheme.shapes.large,
                ) {
                    Column(Modifier.padding(18.dp)) {
                        Text(
                            "Collega il telefono",
                            style = MaterialTheme.typography.titleMedium,
                            fontWeight = FontWeight.SemiBold,
                        )
                        Spacer(Modifier.height(4.dp))
                        Text(
                            "Usa lo stesso indirizzo e le stesse credenziali di NOKK.",
                            style = MaterialTheme.typography.bodySmall,
                            color = MaterialTheme.colorScheme.onSurfaceVariant,
                        )
                        Spacer(Modifier.height(16.dp))
                        OutlinedTextField(
                            value = baseUrl,
                            onValueChange = { baseUrl = it },
                            label = { Text("Indirizzo del server") },
                            placeholder = { Text("http://192.168.1.10:8000") },
                            singleLine = true,
                            shape = RoundedCornerShape(16.dp),
                            keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Uri),
                            modifier = Modifier.fillMaxWidth(),
                        )
                        Spacer(Modifier.height(10.dp))
                        OutlinedTextField(
                            value = username,
                            onValueChange = { username = it },
                            label = { Text("Nome utente") },
                            singleLine = true,
                            shape = RoundedCornerShape(16.dp),
                            modifier = Modifier.fillMaxWidth(),
                        )
                        Spacer(Modifier.height(10.dp))
                        OutlinedTextField(
                            value = password,
                            onValueChange = { password = it },
                            label = { Text("Password") },
                            singleLine = true,
                            shape = RoundedCornerShape(16.dp),
                            visualTransformation = PasswordVisualTransformation(),
                            keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Password),
                            modifier = Modifier.fillMaxWidth(),
                        )
                        state.error?.let { error ->
                            Spacer(Modifier.height(10.dp))
                            Text(
                                error,
                                color = MaterialTheme.colorScheme.error,
                                style = MaterialTheme.typography.bodySmall,
                            )
                        }
                        Spacer(Modifier.height(18.dp))
                        Button(
                            onClick = { onLogin(baseUrl, username, password) },
                            enabled = !state.busy,
                            shape = RoundedCornerShape(16.dp),
                            modifier = Modifier.fillMaxWidth().height(52.dp),
                        ) {
                            if (state.busy) {
                                CircularProgressIndicator(Modifier.size(20.dp), strokeWidth = 2.dp)
                            } else {
                                Text("Entra", fontWeight = FontWeight.SemiBold)
                            }
                        }
                    }
                }
            }
        }
    }
}

@Composable
private fun ScreenHeader(
    title: String,
    subtitle: String? = null,
    trailing: @Composable () -> Unit = {},
) {
    Row(
        modifier = Modifier.fillMaxWidth().padding(start = 20.dp, end = 12.dp, top = 14.dp, bottom = 6.dp),
        verticalAlignment = Alignment.CenterVertically,
    ) {
        Column(Modifier.weight(1f)) {
            Text(title, style = MaterialTheme.typography.headlineSmall, fontWeight = FontWeight.Bold)
            if (subtitle != null) {
                Text(
                    subtitle,
                    style = MaterialTheme.typography.bodySmall,
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                )
            }
        }
        trailing()
    }
}

@Composable
private fun ChatScreen(state: UiState, viewModel: ChatViewModel) {
    val listState = rememberLazyListState()
    val bubbles = state.messages.size + if (state.sending) 1 else 0
    val imeVisible = WindowInsets.isImeVisible
    // Con la tastiera aperta l'ultimo messaggio resterebbe coperto: lo riportiamo in vista.
    LaunchedEffect(bubbles, imeVisible) {
        if (bubbles > 0) listState.animateScrollToItem(bubbles - 1)
    }
    var showChats by remember { mutableStateOf(false) }
    val composer = remember { FocusRequester() }
    val keyboard = LocalSoftwareKeyboardController.current
    LaunchedEffect(state.focusComposer) {
        if (state.focusComposer) {
            composer.requestFocus()
            keyboard?.show()
            viewModel.consumeComposerFocus()
        }
    }
    if (showChats) {
        AlertDialog(
            onDismissRequest = { showChats = false },
            title = { Text("Le tue chat") },
            text = {
                LazyColumn(
                    modifier = Modifier.heightIn(max = 340.dp),
                    verticalArrangement = Arrangement.spacedBy(2.dp),
                ) {
                    items(state.conversations) { chat ->
                        Row(
                            modifier = Modifier
                                .fillMaxWidth()
                                .clickable {
                                    showChats = false
                                    viewModel.selectChat(chat.id)
                                }
                                .padding(vertical = 6.dp),
                            verticalAlignment = Alignment.CenterVertically,
                        ) {
                            Column(Modifier.weight(1f)) {
                                Text(
                                    chat.title,
                                    maxLines = 1,
                                    overflow = TextOverflow.Ellipsis,
                                    style = MaterialTheme.typography.bodyMedium,
                                )
                                Text(
                                    if (chat.messages.isEmpty()) "Vuota" else "${chat.messages.size} messaggi",
                                    style = MaterialTheme.typography.labelSmall,
                                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                                )
                            }
                            if (chat.id == state.activeChatId) {
                                Icon(
                                    Icons.Filled.Check,
                                    contentDescription = "Aperta",
                                    tint = MaterialTheme.colorScheme.primary,
                                )
                            }
                            IconButton(onClick = { viewModel.deleteChat(chat.id) }) {
                                Icon(
                                    Icons.Filled.Close,
                                    contentDescription = "Elimina ${chat.title}",
                                    modifier = Modifier.size(18.dp),
                                )
                            }
                        }
                    }
                }
            },
            confirmButton = {
                TextButton(onClick = {
                    showChats = false
                    viewModel.newChat()
                }) { Text("Nuova chat") }
            },
            dismissButton = {
                TextButton(onClick = { showChats = false }) { Text("Chiudi") }
            },
        )
    }
    Column(Modifier.fillMaxSize()) {
        ScreenHeader(
            title = state.activeConversation?.title ?: "Chat",
            subtitle = state.selectedBot?.let { "Stai parlando con ${it.name}" } ?: "Nessun bot selezionato",
        ) {
            IconButton(onClick = { showChats = true }) {
                Icon(Icons.Filled.List, contentDescription = "Le tue chat")
            }
            IconButton(onClick = viewModel::newChat) {
                Icon(Icons.Filled.Add, contentDescription = "Nuova chat")
            }
        }
        Row(
            modifier = Modifier.fillMaxWidth().padding(horizontal = 20.dp, vertical = 2.dp),
            verticalAlignment = Alignment.CenterVertically,
        ) {
            Surface(
                onClick = { if (state.can("bots")) viewModel.setTab(ChatViewModel.TAB_BOTS) },
                shape = RoundedCornerShape(50),
                color = MaterialTheme.colorScheme.surfaceContainerHigh,
            ) {
                Row(
                    Modifier.padding(horizontal = 14.dp, vertical = 8.dp),
                    verticalAlignment = Alignment.CenterVertically,
                ) {
                    Text(
                        state.selectedBot?.emoji ?: "🪄",
                        style = MaterialTheme.typography.bodyMedium,
                    )
                    Spacer(Modifier.width(8.dp))
                    Text(
                        state.selectedBot?.name ?: "Scegli un bot",
                        style = MaterialTheme.typography.labelLarge,
                        fontWeight = FontWeight.Medium,
                    )
                }
            }
        }
        LazyColumn(
            state = listState,
            modifier = Modifier.weight(1f).fillMaxWidth(),
            contentPadding = PaddingValues(horizontal = 16.dp, vertical = 14.dp),
            verticalArrangement = Arrangement.spacedBy(12.dp),
        ) {
            if (state.messages.isEmpty() && !state.sending) {
                item { ChatIntro(onSuggestion = viewModel::setDraft) }
            }
            items(state.messages) { message -> MessageBubble(message) }
            if (state.sending) {
                item {
                    MessageBubble(
                        ChatMessage(
                            role = "assistant",
                            content = state.streaming.ifBlank { "Sto pensando…" },
                        ),
                    )
                }
            }
        }
        state.error?.let { error ->
            Text(
                error,
                color = MaterialTheme.colorScheme.error,
                style = MaterialTheme.typography.bodySmall,
                modifier = Modifier.padding(horizontal = 20.dp),
            )
        }
        Row(
            modifier = Modifier.fillMaxWidth().padding(start = 14.dp, end = 14.dp, top = 6.dp, bottom = 12.dp),
            verticalAlignment = Alignment.Bottom,
        ) {
            OutlinedTextField(
                value = state.draft,
                onValueChange = viewModel::setDraft,
                modifier = Modifier.weight(1f).height(46.dp).focusRequester(composer),
                placeholder = { Text("Scrivi a NOKK") },
                textStyle = MaterialTheme.typography.bodyMedium,
                singleLine = true,
                shape = RoundedCornerShape(14.dp),
            )
            Spacer(Modifier.width(8.dp))
            FilledIconButton(
                onClick = { viewModel.send() },
                enabled = !state.sending && state.draft.isNotBlank(),
                modifier = Modifier.size(44.dp),
                shape = CircleShape,
            ) {
                if (state.sending) {
                    CircularProgressIndicator(Modifier.size(20.dp), strokeWidth = 2.dp)
                } else {
                    Icon(Icons.AutoMirrored.Filled.Send, contentDescription = "Invia")
                }
            }
        }
    }
}

@Composable
private fun ChatIntro(onSuggestion: (String) -> Unit) {
    Column(
        modifier = Modifier.fillMaxWidth().padding(top = 24.dp),
        horizontalAlignment = Alignment.CenterHorizontally,
    ) {
        NokkLogo(52)
        Spacer(Modifier.height(14.dp))
        Text(
            "Cosa facciamo adesso?",
            style = MaterialTheme.typography.titleMedium,
            fontWeight = FontWeight.SemiBold,
        )
        Spacer(Modifier.height(4.dp))
        Text(
            "Scrivi un messaggio, condividi un testo da un'altra app o parti da un'idea.",
            style = MaterialTheme.typography.bodySmall,
            color = MaterialTheme.colorScheme.onSurfaceVariant,
            modifier = Modifier.padding(horizontal = 24.dp),
        )
        Spacer(Modifier.height(16.dp))
        Column(
            verticalArrangement = Arrangement.spacedBy(8.dp),
            horizontalAlignment = Alignment.CenterHorizontally,
        ) {
            for (suggestion in listOf(
                "Cosa posso migliorare in NOKK?",
                "Riassumi i compiti di oggi",
                "Preparami un piano di studio",
            )) {
                SuggestionChip(
                    onClick = { onSuggestion(suggestion) },
                    label = { Text(suggestion) },
                )
            }
        }
    }
}

@Composable
private fun MessageBubble(message: ChatMessage) {
    val isUser = message.role == "user"
    Row(
        modifier = Modifier.fillMaxWidth(),
        horizontalArrangement = if (isUser) Arrangement.End else Arrangement.Start,
        verticalAlignment = Alignment.Top,
    ) {
        if (!isUser) {
            Box(
                modifier = Modifier
                    .padding(top = 2.dp)
                    .size(28.dp)
                    .clip(CircleShape)
                    .background(MaterialTheme.colorScheme.primaryContainer),
                contentAlignment = Alignment.Center,
            ) {
                Text("N", style = MaterialTheme.typography.labelMedium, fontWeight = FontWeight.Bold)
            }
            Spacer(Modifier.width(8.dp))
        }
        Surface(
            color = if (isUser) {
                MaterialTheme.colorScheme.primary
            } else {
                MaterialTheme.colorScheme.surfaceContainerHigh
            },
            contentColor = if (isUser) {
                MaterialTheme.colorScheme.onPrimary
            } else {
                MaterialTheme.colorScheme.onSurface
            },
            shape = RoundedCornerShape(
                topStart = if (isUser) 20.dp else 6.dp,
                topEnd = if (isUser) 6.dp else 20.dp,
                bottomStart = 20.dp,
                bottomEnd = 20.dp,
            ),
            modifier = Modifier.widthIn(max = 320.dp),
        ) {
            Text(
                message.content,
                modifier = Modifier.padding(horizontal = 14.dp, vertical = 10.dp),
                style = MaterialTheme.typography.bodyMedium,
            )
        }
    }
}

private fun plannerDate(text: String): String = text.replace("T", " ").take(16)

@Composable
private fun PlanScreen(state: UiState, viewModel: ChatViewModel) {
    var section by rememberSaveable { mutableStateOf(0) }
    var title by rememberSaveable { mutableStateOf("") }
    var whenText by rememberSaveable { mutableStateOf("") }
    var details by rememberSaveable { mutableStateOf("") }
    val visible = if (section == 0) {
        state.plannerTasks.sortedBy { it.dueDate }
    } else {
        state.plannerEvents.sortedBy { it.startsAt }
    }

    Column(Modifier.fillMaxSize()) {
        ScreenHeader(
            title = "Piano",
            subtitle = "Attività e calendario personale",
        ) {
            IconButton(onClick = viewModel::refreshPlanner) {
                Icon(Icons.Filled.Refresh, contentDescription = "Aggiorna il piano")
            }
        }
        Row(
            modifier = Modifier.fillMaxWidth().padding(horizontal = 18.dp),
            horizontalArrangement = Arrangement.spacedBy(8.dp),
        ) {
            FilterChip(
                selected = section == 0,
                onClick = { section = 0 },
                label = { Text("Attività ${state.plannerTasks.size}") },
            )
            FilterChip(
                selected = section == 1,
                onClick = { section = 1 },
                label = { Text("Calendario ${state.plannerEvents.size}") },
            )
        }
        state.plannerNotice?.let { message ->
            Text(
                message,
                style = MaterialTheme.typography.bodySmall,
                color = MaterialTheme.colorScheme.secondary,
                modifier = Modifier.padding(horizontal = 20.dp, vertical = 2.dp),
            )
        }
        state.plannerError?.let { message ->
            Text(
                message,
                style = MaterialTheme.typography.bodySmall,
                color = MaterialTheme.colorScheme.error,
                modifier = Modifier.padding(horizontal = 20.dp, vertical = 2.dp),
            )
        }

        LazyColumn(
            modifier = Modifier.weight(1f).fillMaxWidth(),
            contentPadding = PaddingValues(horizontal = 16.dp, vertical = 8.dp),
            verticalArrangement = Arrangement.spacedBy(8.dp),
        ) {
            item(key = "plan-form") {
                SettingsCard {
                    Text(
                        if (section == 0) "Nuova attività" else "Nuovo evento",
                        style = MaterialTheme.typography.titleSmall,
                        fontWeight = FontWeight.SemiBold,
                    )
                    Spacer(Modifier.height(8.dp))
                    OutlinedTextField(
                        value = title,
                        onValueChange = { title = it },
                        label = { Text("Titolo") },
                        singleLine = true,
                        shape = RoundedCornerShape(14.dp),
                        modifier = Modifier.fillMaxWidth(),
                    )
                    Spacer(Modifier.height(8.dp))
                    OutlinedTextField(
                        value = whenText,
                        onValueChange = { whenText = it },
                        label = {
                            Text(if (section == 0) "Scadenza" else "Data e ora")
                        },
                        placeholder = {
                            Text(if (section == 0) "12/03/2026" else "12/03/2026 18:00")
                        },
                        singleLine = true,
                        shape = RoundedCornerShape(14.dp),
                        modifier = Modifier.fillMaxWidth(),
                    )
                    Spacer(Modifier.height(8.dp))
                    OutlinedTextField(
                        value = details,
                        onValueChange = { details = it },
                        label = { Text("Note (facoltative)") },
                        minLines = 2,
                        maxLines = 4,
                        shape = RoundedCornerShape(14.dp),
                        modifier = Modifier.fillMaxWidth(),
                    )
                    Spacer(Modifier.height(10.dp))
                    Button(
                        onClick = {
                            viewModel.addPlannerItem(
                                if (section == 0) "task" else "event",
                                title,
                                whenText,
                                details,
                            )
                            if (title.isNotBlank() && whenText.isNotBlank()) {
                                title = ""
                                whenText = ""
                                details = ""
                            }
                        },
                        enabled = !state.plannerSaving,
                        shape = RoundedCornerShape(14.dp),
                        modifier = Modifier.fillMaxWidth().height(48.dp),
                    ) {
                        Text(
                            when {
                                state.plannerSaving -> "Salvo…"
                                section == 0 -> "Aggiungi attività"
                                else -> "Aggiungi evento"
                            },
                            fontWeight = FontWeight.SemiBold,
                        )
                    }
                }
            }
            if (visible.isEmpty()) {
                item(key = "plan-empty") {
                    Text(
                        if (section == 0) {
                            "Nessuna attività: aggiungine una qui sopra. La vedi anche sul computer."
                        } else {
                            "Nessun evento nel calendario: aggiungine uno qui sopra."
                        },
                        style = MaterialTheme.typography.bodySmall,
                        color = MaterialTheme.colorScheme.onSurfaceVariant,
                    )
                }
            }
            items(visible, key = { it.id }) { entry ->
                Card(
                    colors = CardDefaults.cardColors(
                        containerColor = MaterialTheme.colorScheme.surfaceContainer,
                    ),
                    shape = RoundedCornerShape(18.dp),
                    modifier = Modifier.fillMaxWidth(),
                ) {
                    Row(
                        modifier = Modifier.padding(horizontal = 12.dp, vertical = 10.dp),
                        verticalAlignment = Alignment.CenterVertically,
                    ) {
                        if (!entry.isEvent) {
                            Checkbox(
                                checked = entry.completed,
                                onCheckedChange = { viewModel.togglePlannerTask(entry) },
                            )
                        }
                        Column(Modifier.weight(1f)) {
                            Text(
                                entry.title,
                                style = MaterialTheme.typography.titleSmall,
                                fontWeight = FontWeight.SemiBold,
                            )
                            val whenLabel = if (entry.isEvent) entry.startsAt else entry.dueDate
                            if (whenLabel.isNotBlank()) {
                                Text(
                                    plannerDate(whenLabel),
                                    style = MaterialTheme.typography.labelSmall,
                                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                                )
                            }
                            if (entry.description.isNotBlank()) {
                                Text(
                                    entry.description,
                                    style = MaterialTheme.typography.bodySmall,
                                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                                    maxLines = 2,
                                    overflow = TextOverflow.Ellipsis,
                                )
                            }
                        }
                        IconButton(onClick = { viewModel.deletePlannerItem(entry) }) {
                            Icon(
                                Icons.Filled.Close,
                                contentDescription = "Elimina ${entry.title}",
                                modifier = Modifier.size(18.dp),
                            )
                        }
                    }
                }
            }
        }
    }
}

@Composable
private fun BotsScreen(state: UiState, viewModel: ChatViewModel) {
    if (state.showBotForm) {
        BotForm(state, viewModel)
        return
    }
    var search by rememberSaveable { mutableStateOf("") }
    var pendingDelete by remember { mutableStateOf<Bot?>(null) }

    pendingDelete?.let { bot ->
        AlertDialog(
            onDismissRequest = { pendingDelete = null },
            title = { Text("Eliminare ${bot.name}?") },
            text = { Text("La memoria del bot andrà persa. La conversazione in corso resta.") },
            confirmButton = {
                TextButton(onClick = {
                    pendingDelete = null
                    viewModel.deleteBot(bot)
                }) {
                    Text("Elimina", color = MaterialTheme.colorScheme.error)
                }
            },
            dismissButton = {
                TextButton(onClick = { pendingDelete = null }) { Text("Annulla") }
            },
        )
    }

    Column(Modifier.fillMaxSize()) {
        ScreenHeader(
            title = "Bot e pipeline",
            subtitle = if (state.botSection == 0) {
                "${state.bots.size} sul server · tocca per usarlo"
            } else {
                "${state.pipelines.size} pipeline · idee, sviluppo, revisione"
            },
        ) {
            IconButton(onClick = viewModel::refreshBots) {
                Icon(Icons.Filled.Refresh, contentDescription = "Aggiorna i bot")
            }
        }
        Row(
            modifier = Modifier.fillMaxWidth().padding(horizontal = 18.dp),
            horizontalArrangement = Arrangement.spacedBy(8.dp),
        ) {
            FilterChip(
                selected = state.botSection == 0,
                onClick = { viewModel.setBotSection(0) },
                label = { Text("Bot") },
            )
            FilterChip(
                selected = state.botSection == 1,
                onClick = { viewModel.setBotSection(1) },
                label = { Text("Pipeline") },
            )
        }
        state.botNotice?.let { notice -> NoticeCard(notice) { viewModel.dismissBotNotice() } }
        state.pipelineNotice?.let { notice -> NoticeCard(notice) { viewModel.dismissBotNotice() } }
        state.botsError?.let { error -> ErrorLine(error) }

        if (state.botSection == 0) {
            BotsList(
                state = state,
                viewModel = viewModel,
                search = search,
                onSearch = { search = it },
                onDelete = { pendingDelete = it },
                modifier = Modifier.weight(1f),
            )
        } else {
            PipelinesPanel(state, viewModel, Modifier.weight(1f))
        }
    }
}

@Composable
private fun NoticeCard(text: String, onDismiss: () -> Unit) {
    Surface(
        color = MaterialTheme.colorScheme.secondaryContainer,
        shape = RoundedCornerShape(16.dp),
        modifier = Modifier
            .fillMaxWidth()
            .padding(horizontal = 16.dp, vertical = 6.dp)
            .clickable(onClick = onDismiss),
    ) {
        Row(
            Modifier.padding(horizontal = 14.dp, vertical = 10.dp),
            verticalAlignment = Alignment.CenterVertically,
        ) {
            Icon(
                Icons.Filled.Check,
                contentDescription = null,
                tint = MaterialTheme.colorScheme.onSecondaryContainer,
            )
            Spacer(Modifier.width(10.dp))
            Text(
                text,
                style = MaterialTheme.typography.bodySmall,
                color = MaterialTheme.colorScheme.onSecondaryContainer,
            )
        }
    }
}

@Composable
private fun ErrorLine(error: String) {
    Text(
        error,
        color = MaterialTheme.colorScheme.error,
        style = MaterialTheme.typography.bodySmall,
        modifier = Modifier.padding(horizontal = 20.dp, vertical = 4.dp),
    )
}

@Composable
private fun BotsList(
    state: UiState,
    viewModel: ChatViewModel,
    search: String,
    onSearch: (String) -> Unit,
    onDelete: (Bot) -> Unit,
    modifier: Modifier = Modifier,
) {
    val context = LocalContext.current
    val term = search.trim().lowercase()
    val visible = if (term.isEmpty()) {
        state.bots
    } else {
        state.bots.filter { bot ->
            listOf(bot.name, bot.emoji, bot.role, bot.scheduleTime)
                .joinToString(" ")
                .lowercase()
                .contains(term)
        }
    }
    LazyColumn(
        modifier = modifier.fillMaxWidth(),
        contentPadding = PaddingValues(horizontal = 16.dp, vertical = 8.dp),
        verticalArrangement = Arrangement.spacedBy(10.dp),
    ) {
        item(key = "search") {
            OutlinedTextField(
                value = search,
                onValueChange = onSearch,
                placeholder = { Text("Cerca un bot") },
                leadingIcon = { Icon(Icons.Filled.Search, contentDescription = null) },
                singleLine = true,
                shape = RoundedCornerShape(18.dp),
                modifier = Modifier.fillMaxWidth(),
            )
        }
        item(key = "new") {
            Button(
                onClick = { viewModel.openBotForm() },
                shape = RoundedCornerShape(18.dp),
                modifier = Modifier.fillMaxWidth().height(50.dp),
            ) {
                Icon(Icons.Filled.Add, contentDescription = null)
                Spacer(Modifier.width(8.dp))
                Text("Nuovo bot", fontWeight = FontWeight.SemiBold)
            }
        }
        if (state.botTemplates.isNotEmpty()) {
            item(key = "templates") {
                Column {
                    Text(
                        "Parti da un modello",
                        style = MaterialTheme.typography.labelMedium,
                        color = MaterialTheme.colorScheme.onSurfaceVariant,
                    )
                    Spacer(Modifier.height(6.dp))
                    LazyRow(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                        items(state.botTemplates) { template ->
                            SuggestionChip(
                                onClick = { viewModel.openBotForm(template.asBot()) },
                                label = { Text("${template.emoji} ${template.name}") },
                            )
                        }
                    }
                }
            }
        }
        item(key = "none") {
            BotCard(
                emoji = "💬",
                name = "Chat normale",
                role = "Nessun bot: risponde NOKK",
                selected = state.selectedBot == null,
                badges = emptyList(),
                onSelect = { viewModel.selectBot(null) },
            )
        }
        items(visible, key = { it.id }) { bot ->
            BotCard(
                emoji = bot.emoji,
                name = bot.name,
                role = bot.role.ifBlank { "Bot NOKK" },
                selected = state.selectedBot?.id == bot.id,
                badges = botBadges(bot),
                footnote = bot.lastRun?.let { run ->
                    "Ultimo controllo ${run.at.replace("T", " ").take(16)}"
                        .let { line -> if (run.status.isBlank()) line else "$line · ${run.status}" }
                },
                onSelect = { viewModel.selectBot(bot) },
                onShare = {
                    val send = Intent(Intent.ACTION_SEND).apply {
                        type = "text/plain"
                        putExtra(Intent.EXTRA_SUBJECT, "Bot NOKK: ${bot.name}")
                        putExtra(Intent.EXTRA_TEXT, viewModel.exportBot(bot))
                    }
                    context.startActivity(Intent.createChooser(send, "Condividi ${bot.name}"))
                },
                actions = {
                    TextButton(onClick = { viewModel.openBotForm(bot) }) { Text("Modifica") }
                    TextButton(onClick = { viewModel.runBot(bot) }) { Text("Esegui") }
                    TextButton(onClick = { viewModel.duplicateBot(bot) }) { Text("Duplica") }
                    TextButton(onClick = { onDelete(bot) }) {
                        Text("Elimina", color = MaterialTheme.colorScheme.error)
                    }
                },
            )
        }
        if (state.bots.isEmpty()) {
            item(key = "empty") {
                Card(
                    colors = CardDefaults.cardColors(
                        containerColor = MaterialTheme.colorScheme.surfaceContainer,
                    ),
                    shape = RoundedCornerShape(18.dp),
                ) {
                    Column(Modifier.padding(16.dp)) {
                        Text(
                            "Nessun bot sul server",
                            style = MaterialTheme.typography.titleSmall,
                            fontWeight = FontWeight.SemiBold,
                        )
                        Spacer(Modifier.height(4.dp))
                        Text(
                            "Creane uno qui o parti da un modello: lo trovi anche sul computer.",
                            style = MaterialTheme.typography.bodySmall,
                            color = MaterialTheme.colorScheme.onSurfaceVariant,
                        )
                    }
                }
            }
        }
        if (state.bots.isNotEmpty() && visible.isEmpty()) {
            item(key = "no-match") {
                Text(
                    "Nessun bot per «${search.trim()}».",
                    style = MaterialTheme.typography.bodySmall,
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                )
            }
        }
    }
}

private fun botBadges(bot: Bot): List<String> {
    val badges = mutableListOf<String>()
    if (bot.scheduleEnabled) badges.add("Auto ${bot.scheduleTime}")
    if (bot.terminal) badges.add("Comandi")
    if (bot.memory.isNotEmpty()) badges.add("${bot.memory.size} ricordi")
    return badges
}

private fun BotTemplate.asBot(): Bot = Bot(
    id = "",
    name = name,
    emoji = emoji,
    role = role,
    terminal = terminal,
    appTools = appTools,
    schedulePrompt = schedulePrompt,
)

@Composable
private fun BotCard(
    emoji: String,
    name: String,
    role: String,
    selected: Boolean,
    badges: List<String>,
    onSelect: () -> Unit,
    footnote: String? = null,
    onShare: (() -> Unit)? = null,
    actions: (@Composable () -> Unit)? = null,
) {
    Card(
        colors = CardDefaults.cardColors(
            containerColor = if (selected) {
                MaterialTheme.colorScheme.primaryContainer
            } else {
                MaterialTheme.colorScheme.surfaceContainer
            },
        ),
        shape = RoundedCornerShape(20.dp),
        modifier = Modifier
            .fillMaxWidth()
            .let {
                if (selected) {
                    it.border(1.dp, MaterialTheme.colorScheme.primary, RoundedCornerShape(20.dp))
                } else {
                    it
                }
            },
    ) {
        Column(Modifier.padding(14.dp)) {
            Row(
                modifier = Modifier.fillMaxWidth().clickable(onClick = onSelect),
                verticalAlignment = Alignment.CenterVertically,
            ) {
                Box(
                    modifier = Modifier
                        .size(44.dp)
                        .clip(RoundedCornerShape(14.dp))
                        .background(MaterialTheme.colorScheme.surfaceContainerHighest),
                    contentAlignment = Alignment.Center,
                ) {
                    Text(emoji, style = MaterialTheme.typography.titleLarge)
                }
                Spacer(Modifier.width(14.dp))
                Column(Modifier.weight(1f)) {
                    Text(
                        name,
                        style = MaterialTheme.typography.titleSmall,
                        fontWeight = FontWeight.SemiBold,
                    )
                    Text(
                        role,
                        style = MaterialTheme.typography.bodySmall,
                        color = MaterialTheme.colorScheme.onSurfaceVariant,
                        maxLines = 2,
                    )
                }
                if (selected) {
                    Icon(
                        Icons.Filled.Check,
                        contentDescription = "In uso",
                        tint = MaterialTheme.colorScheme.primary,
                    )
                }
                if (onShare != null) {
                    IconButton(onClick = onShare, modifier = Modifier.size(32.dp)) {
                        Icon(
                            Icons.Filled.Share,
                            contentDescription = "Condividi ${name}",
                            modifier = Modifier.size(18.dp),
                        )
                    }
                }
            }
            if (badges.isNotEmpty()) {
                Spacer(Modifier.height(8.dp))
                Row(horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                    badges.forEach { badge ->
                        Surface(
                            color = MaterialTheme.colorScheme.surfaceContainerHighest,
                            shape = RoundedCornerShape(50),
                        ) {
                            Text(
                                badge,
                                style = MaterialTheme.typography.labelSmall,
                                color = MaterialTheme.colorScheme.onSurfaceVariant,
                                modifier = Modifier.padding(horizontal = 9.dp, vertical = 4.dp),
                            )
                        }
                    }
                }
            }
            if (footnote != null) {
                Spacer(Modifier.height(6.dp))
                Text(
                    footnote,
                    style = MaterialTheme.typography.labelSmall,
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                )
            }
            if (actions != null) {
                Spacer(Modifier.height(2.dp))
                Row(horizontalArrangement = Arrangement.spacedBy(2.dp)) { actions() }
            }
        }
    }
}

@Composable
private fun BotForm(state: UiState, viewModel: ChatViewModel) {
    val editing = state.editingBot
    var name by rememberSaveable(editing?.id) { mutableStateOf(editing?.name.orEmpty()) }
    var emoji by rememberSaveable(editing?.id) { mutableStateOf(editing?.emoji ?: "🤖") }
    var role by rememberSaveable(editing?.id) { mutableStateOf(editing?.role.orEmpty()) }
    var terminal by rememberSaveable(editing?.id) { mutableStateOf(editing?.terminal ?: false) }
    var appTools by rememberSaveable(editing?.id) { mutableStateOf(editing?.appTools ?: true) }
    var scheduleOn by rememberSaveable(editing?.id) { mutableStateOf(editing?.scheduleEnabled ?: false) }
    var scheduleTime by rememberSaveable(editing?.id) { mutableStateOf(editing?.scheduleTime ?: "08:00") }
    var schedulePrompt by rememberSaveable(editing?.id) { mutableStateOf(editing?.schedulePrompt.orEmpty()) }
    var memory by rememberSaveable(editing?.id) { mutableStateOf(editing?.memory?.joinToString("\n").orEmpty()) }
    var webhook by rememberSaveable(editing?.id) { mutableStateOf(editing?.webhook.orEmpty()) }
    var days by rememberSaveable(editing?.id) {
        mutableStateOf(editing?.scheduleDays?.joinToString(",").orEmpty())
    }
    var confirmDelete by remember { mutableStateOf(false) }
    val selectedDays = days.split(",").mapNotNull { it.toIntOrNull() }.toSet()

    if (confirmDelete && editing != null) {
        AlertDialog(
            onDismissRequest = { confirmDelete = false },
            title = { Text("Eliminare ${editing.name}?") },
            text = { Text("La memoria del bot andrà persa.") },
            confirmButton = {
                TextButton(onClick = {
                    confirmDelete = false
                    viewModel.deleteBot(editing)
                }) {
                    Text("Elimina", color = MaterialTheme.colorScheme.error)
                }
            },
            dismissButton = { TextButton(onClick = { confirmDelete = false }) { Text("Annulla") } },
        )
    }

    Column(
        modifier = Modifier
            .fillMaxSize()
            .imePadding()
            .verticalScroll(rememberScrollState())
            .padding(20.dp),
        verticalArrangement = Arrangement.spacedBy(12.dp),
    ) {
        Row(verticalAlignment = Alignment.CenterVertically) {
            IconButton(onClick = viewModel::closeBotForm) {
                Icon(Icons.Filled.Close, contentDescription = "Chiudi")
            }
            Text(
                if (editing == null) "Nuovo bot" else "Modifica bot",
                style = MaterialTheme.typography.headlineSmall,
                fontWeight = FontWeight.Bold,
            )
        }
        Text(
            "Il bot vive sul server: lo trovi anche da computer e dagli altri telefoni.",
            style = MaterialTheme.typography.bodySmall,
            color = MaterialTheme.colorScheme.onSurfaceVariant,
        )
        Row(verticalAlignment = Alignment.CenterVertically) {
            OutlinedTextField(
                value = emoji,
                onValueChange = { emoji = it.take(4) },
                label = { Text("Icona") },
                singleLine = true,
                shape = RoundedCornerShape(16.dp),
                modifier = Modifier.width(110.dp),
            )
            Spacer(Modifier.width(12.dp))
            OutlinedTextField(
                value = name,
                onValueChange = { name = it },
                label = { Text("Nome") },
                placeholder = { Text("Es. Tutor di matematica") },
                singleLine = true,
                shape = RoundedCornerShape(16.dp),
                modifier = Modifier.weight(1f),
            )
        }
        OutlinedTextField(
            value = role,
            onValueChange = { role = it },
            label = { Text("Cosa deve fare") },
            placeholder = { Text("Spiega i passaggi, controlla i compiti…") },
            minLines = 3,
            maxLines = 6,
            shape = RoundedCornerShape(16.dp),
            modifier = Modifier.fillMaxWidth(),
        )

        SettingsCard {
            SwitchRow(
                title = "Comandi sul computer",
                detail = "Off: ragiona e scrive soltanto. Accendilo solo se deve eseguire comandi con approvazione.",
                checked = terminal,
                onChange = { terminal = it },
            )
            HorizontalDivider(Modifier.padding(vertical = 10.dp))
            SwitchRow(
                title = "Strumenti NOKK",
                detail = "Calendario, attività, procedure e ricerca web.",
                checked = appTools,
                onChange = { appTools = it },
            )
        }

        SettingsCard {
            SwitchRow(
                title = "Si avvia da solo",
                detail = "Il server lo avvia all'orario scelto e ti avvisa.",
                checked = scheduleOn,
                onChange = { scheduleOn = it },
            )
            if (scheduleOn) {
                Spacer(Modifier.height(10.dp))
                OutlinedTextField(
                    value = scheduleTime,
                    onValueChange = { scheduleTime = it.take(5) },
                    label = { Text("Ora (HH:MM)") },
                    singleLine = true,
                    shape = RoundedCornerShape(14.dp),
                    modifier = Modifier.width(150.dp),
                )
                Spacer(Modifier.height(8.dp))
                Row(horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                    val labels = listOf("L", "M", "M", "G", "V", "S", "D")
                    labels.forEachIndexed { index, label ->
                        FilterChip(
                            selected = selectedDays.contains(index),
                            onClick = {
                                val next = selectedDays.toMutableSet()
                                if (!next.add(index)) next.remove(index)
                                days = next.sorted().joinToString(",")
                            },
                            label = { Text(label) },
                        )
                    }
                }
                Text(
                    "Nessun giorno = tutti i giorni",
                    style = MaterialTheme.typography.labelSmall,
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                )
                Spacer(Modifier.height(8.dp))
                OutlinedTextField(
                    value = schedulePrompt,
                    onValueChange = { schedulePrompt = it },
                    label = { Text("Cosa fa quando parte da solo") },
                    minLines = 2,
                    maxLines = 4,
                    shape = RoundedCornerShape(14.dp),
                    modifier = Modifier.fillMaxWidth(),
                )
            }
        }

        SettingsCard {
            Text(
                "Memoria del bot",
                style = MaterialTheme.typography.titleSmall,
                fontWeight = FontWeight.SemiBold,
            )
            Text(
                "Una voce per riga: preferenze, obiettivi, contesto stabile.",
                style = MaterialTheme.typography.bodySmall,
                color = MaterialTheme.colorScheme.onSurfaceVariant,
            )
            Spacer(Modifier.height(8.dp))
            OutlinedTextField(
                value = memory,
                onValueChange = { memory = it },
                minLines = 3,
                maxLines = 6,
                shape = RoundedCornerShape(14.dp),
                modifier = Modifier.fillMaxWidth(),
            )
            Spacer(Modifier.height(10.dp))
            OutlinedTextField(
                value = webhook,
                onValueChange = { webhook = it },
                label = { Text("Webhook Slack/Teams/Discord (opzionale)") },
                singleLine = true,
                shape = RoundedCornerShape(14.dp),
                modifier = Modifier.fillMaxWidth(),
            )
        }

        state.botsError?.let { error -> ErrorLine(error) }
        Button(
            onClick = {
                viewModel.saveBot(
                    Bot(
                        id = editing?.id.orEmpty(),
                        name = name,
                        emoji = emoji,
                        role = role,
                        terminal = terminal,
                        appTools = appTools,
                        scheduleEnabled = scheduleOn,
                        scheduleTime = scheduleTime.ifBlank { "08:00" },
                        scheduleDays = selectedDays.sorted(),
                        schedulePrompt = schedulePrompt,
                        memory = memory.split("\n").map { it.trim() }.filter { it.isNotEmpty() },
                        webhook = webhook,
                    ),
                )
            },
            enabled = !state.botSaving && name.isNotBlank(),
            shape = RoundedCornerShape(16.dp),
            modifier = Modifier.fillMaxWidth().height(52.dp),
        ) {
            if (state.botSaving) {
                CircularProgressIndicator(Modifier.size(20.dp), strokeWidth = 2.dp)
            } else {
                Text(if (editing == null) "Crea bot" else "Salva modifiche", fontWeight = FontWeight.SemiBold)
            }
        }
        if (editing != null) {
            OutlinedButton(
                onClick = { confirmDelete = true },
                shape = RoundedCornerShape(16.dp),
                colors = ButtonDefaults.outlinedButtonColors(
                    contentColor = MaterialTheme.colorScheme.error,
                ),
                modifier = Modifier.fillMaxWidth().height(48.dp),
            ) {
                Text("Elimina bot")
            }
        }
        TextButton(onClick = viewModel::closeBotForm, modifier = Modifier.fillMaxWidth()) {
            Text("Annulla")
        }
    }
}

@Composable
private fun SwitchRow(
    title: String,
    detail: String,
    checked: Boolean,
    onChange: (Boolean) -> Unit,
) {
    Row(verticalAlignment = Alignment.CenterVertically) {
        Column(Modifier.weight(1f)) {
            Text(title, style = MaterialTheme.typography.titleSmall, fontWeight = FontWeight.SemiBold)
            Text(
                detail,
                style = MaterialTheme.typography.bodySmall,
                color = MaterialTheme.colorScheme.onSurfaceVariant,
            )
        }
        Spacer(Modifier.width(8.dp))
        Switch(checked = checked, onCheckedChange = onChange)
    }
}

@Composable
private fun PipelinesPanel(
    state: UiState,
    viewModel: ChatViewModel,
    modifier: Modifier = Modifier,
) {
    var topic by rememberSaveable { mutableStateOf("") }
    var allowTerminal by rememberSaveable { mutableStateOf(false) }
    var ideaBot by rememberSaveable { mutableStateOf("") }
    var buildBot by rememberSaveable { mutableStateOf("") }
    var reviewBot by rememberSaveable { mutableStateOf("") }
    var pendingDelete by remember { mutableStateOf<Pipeline?>(null) }
    val bots = state.bots

    LaunchedEffect(Unit) {
        while (true) {
            delay(6000)
            viewModel.refreshPipelines()
        }
    }

    pendingDelete?.let { pipeline ->
        AlertDialog(
            onDismissRequest = { pendingDelete = null },
            title = { Text("Eliminare la pipeline?") },
            text = { Text("«${pipeline.topic}» verrà rimossa dal server.") },
            confirmButton = {
                TextButton(onClick = {
                    pendingDelete = null
                    viewModel.deletePipeline(pipeline)
                }) {
                    Text("Elimina", color = MaterialTheme.colorScheme.error)
                }
            },
            dismissButton = { TextButton(onClick = { pendingDelete = null }) { Text("Annulla") } },
        )
    }

    val ideaId = ideaBot.ifBlank { bots.getOrNull(0)?.id.orEmpty() }
    val buildId = buildBot.ifBlank { bots.getOrNull(1)?.id.orEmpty() }
    val reviewId = reviewBot.ifBlank { bots.getOrNull(2)?.id.orEmpty() }

    LazyColumn(
        modifier = modifier.fillMaxWidth(),
        contentPadding = PaddingValues(horizontal = 16.dp, vertical = 8.dp),
        verticalArrangement = Arrangement.spacedBy(10.dp),
    ) {
        item(key = "new-pipeline") {
            SettingsCard {
                Text(
                    "Nuova pipeline",
                    style = MaterialTheme.typography.titleSmall,
                    fontWeight = FontWeight.SemiBold,
                )
                Text(
                    "Tre bot in fila: uno propone le idee, uno sviluppa quella che scegli, l'ultimo controlla e scrive il report.",
                    style = MaterialTheme.typography.bodySmall,
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                )
                Spacer(Modifier.height(10.dp))
                OutlinedTextField(
                    value = topic,
                    onValueChange = { topic = it },
                    label = { Text("Cosa vuoi aggiungere a NOKK?") },
                    minLines = 2,
                    maxLines = 3,
                    shape = RoundedCornerShape(14.dp),
                    modifier = Modifier.fillMaxWidth(),
                )
                Spacer(Modifier.height(8.dp))
                BotPicker("Bot delle idee", bots, ideaId) { ideaBot = it }
                BotPicker("Bot dello sviluppo", bots, buildId) { buildBot = it }
                BotPicker("Bot della revisione", bots, reviewId) { reviewBot = it }
                SwitchRow(
                    title = "Consenti comandi",
                    detail = "Sviluppo e revisione eseguono comandi senza conferma.",
                    checked = allowTerminal,
                    onChange = { allowTerminal = it },
                )
                Spacer(Modifier.height(10.dp))
                Button(
                    onClick = {
                        viewModel.createPipeline(topic, ideaId, buildId, reviewId, allowTerminal)
                        topic = ""
                    },
                    enabled = bots.size >= 3 && !state.pipelineSaving && topic.isNotBlank(),
                    shape = RoundedCornerShape(16.dp),
                    modifier = Modifier.fillMaxWidth().height(48.dp),
                ) {
                    if (state.pipelineSaving) {
                        CircularProgressIndicator(Modifier.size(20.dp), strokeWidth = 2.dp)
                    } else {
                        Text("Avvia pipeline", fontWeight = FontWeight.SemiBold)
                    }
                }
                if (bots.size < 3) {
                    Spacer(Modifier.height(6.dp))
                    Text(
                        "Servono tre bot diversi per avviare una pipeline.",
                        style = MaterialTheme.typography.labelSmall,
                        color = MaterialTheme.colorScheme.onSurfaceVariant,
                    )
                }
            }
        }
        state.pipelinesError?.let { error -> item(key = "error") { ErrorLine(error) } }
        if (state.pipelines.isEmpty()) {
            item(key = "empty-pipelines") {
                Text(
                    "Nessuna pipeline: avviane una qui sopra.",
                    style = MaterialTheme.typography.bodySmall,
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                )
            }
        }
        items(state.pipelines.reversed(), key = { it.id }) { pipeline ->
            PipelineCard(
                pipeline = pipeline,
                onChoose = { number -> viewModel.chooseIdea(pipeline, number) },
                onDelete = { pendingDelete = pipeline },
            )
        }
    }
}

@Composable
private fun BotPicker(
    label: String,
    bots: List<Bot>,
    selectedId: String,
    onSelect: (String) -> Unit,
) {
    var expanded by remember { mutableStateOf(false) }
    val selected = bots.firstOrNull { it.id == selectedId }
    Row(
        modifier = Modifier.fillMaxWidth().padding(vertical = 3.dp),
        verticalAlignment = Alignment.CenterVertically,
    ) {
        Text(
            label,
            style = MaterialTheme.typography.labelMedium,
            color = MaterialTheme.colorScheme.onSurfaceVariant,
            modifier = Modifier.weight(1f),
        )
        Box {
            OutlinedButton(onClick = { expanded = true }, shape = RoundedCornerShape(12.dp)) {
                Text(
                    selected?.let { "${it.emoji} ${it.name}" } ?: "Scegli",
                    maxLines = 1,
                    overflow = TextOverflow.Ellipsis,
                )
            }
            DropdownMenu(expanded = expanded, onDismissRequest = { expanded = false }) {
                bots.forEach { bot ->
                    DropdownMenuItem(
                        text = { Text("${bot.emoji} ${bot.name}") },
                        onClick = {
                            expanded = false
                            onSelect(bot.id)
                        },
                    )
                }
            }
        }
    }
}

private fun pipelineStepIndex(status: String): Int? = when (status) {
    "ideas_running", "choosing" -> 0
    "build_running" -> 1
    "review_running" -> 2
    "done" -> 3
    else -> null
}

@Composable
private fun PipelineSteps(status: String) {
    val current = pipelineStepIndex(status)
    val labels = listOf("Idee", "Sviluppo", "Revisione", "Report")
    Row(horizontalArrangement = Arrangement.spacedBy(6.dp)) {
        labels.forEachIndexed { index, label ->
            val done = current != null && index < current
            val active = current == index
            Surface(
                color = when {
                    active -> MaterialTheme.colorScheme.primaryContainer
                    done -> MaterialTheme.colorScheme.secondaryContainer
                    else -> MaterialTheme.colorScheme.surfaceContainerHighest
                },
                shape = RoundedCornerShape(50),
            ) {
                Row(
                    Modifier.padding(horizontal = 9.dp, vertical = 5.dp),
                    verticalAlignment = Alignment.CenterVertically,
                ) {
                    Text(
                        if (done) "✓" else "${index + 1}",
                        style = MaterialTheme.typography.labelSmall,
                        fontWeight = FontWeight.Bold,
                    )
                    Spacer(Modifier.width(5.dp))
                    Text(
                        label,
                        style = MaterialTheme.typography.labelSmall,
                        color = when {
                            active -> MaterialTheme.colorScheme.onPrimaryContainer
                            done -> MaterialTheme.colorScheme.onSecondaryContainer
                            else -> MaterialTheme.colorScheme.onSurfaceVariant
                        },
                    )
                }
            }
        }
    }
}

private fun pipelineStatusLabel(status: String): String = when (status) {
    "ideas_running" -> "Idee in corso"
    "choosing" -> "Scegli un'idea"
    "build_running" -> "Sviluppo in corso"
    "review_running" -> "Revisione in corso"
    "done" -> "Completata"
    "error" -> "Errore"
    else -> status.ifBlank { "In attesa" }
}

@Composable
private fun PipelineCard(
    pipeline: Pipeline,
    onChoose: (Int) -> Unit,
    onDelete: () -> Unit,
) {
    var openStage by rememberSaveable(pipeline.id) { mutableStateOf("") }
    Card(
        colors = CardDefaults.cardColors(
            containerColor = MaterialTheme.colorScheme.surfaceContainer,
        ),
        shape = RoundedCornerShape(20.dp),
        modifier = Modifier.fillMaxWidth(),
    ) {
        Column(Modifier.padding(14.dp)) {
            Row(verticalAlignment = Alignment.CenterVertically) {
                Text(
                    pipeline.topic.ifBlank { "Pipeline" },
                    style = MaterialTheme.typography.titleSmall,
                    fontWeight = FontWeight.SemiBold,
                    modifier = Modifier.weight(1f),
                )
                Surface(
                    color = MaterialTheme.colorScheme.surfaceContainerHighest,
                    shape = RoundedCornerShape(50),
                ) {
                    Text(
                        pipelineStatusLabel(pipeline.status),
                        style = MaterialTheme.typography.labelSmall,
                        modifier = Modifier.padding(horizontal = 10.dp, vertical = 5.dp),
                    )
                }
            }
            Spacer(Modifier.height(8.dp))
            PipelineSteps(pipeline.status)
            Spacer(Modifier.height(6.dp))
            Text(
                "${pipeline.names["idea"] ?: "Bot"} → ${pipeline.names["build"] ?: "Bot"} → ${pipeline.names["review"] ?: "Bot"}",
                style = MaterialTheme.typography.labelSmall,
                color = MaterialTheme.colorScheme.onSurfaceVariant,
            )
            if (pipeline.choice.isNotBlank()) {
                Text(
                    "Idea scelta: ${pipeline.choice.take(120)}",
                    style = MaterialTheme.typography.bodySmall,
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                )
            }
            if (pipeline.error.isNotBlank()) {
                Text(
                    pipeline.error,
                    style = MaterialTheme.typography.bodySmall,
                    color = MaterialTheme.colorScheme.error,
                )
            }
            if (pipeline.isChoosing && pipeline.ideas.isNotEmpty()) {
                Spacer(Modifier.height(8.dp))
                pipeline.ideas.forEach { (number, text) ->
                    Row(
                        modifier = Modifier.fillMaxWidth().padding(vertical = 2.dp),
                        verticalAlignment = Alignment.CenterVertically,
                    ) {
                        Text(
                            "$number. $text",
                            style = MaterialTheme.typography.bodySmall,
                            modifier = Modifier.weight(1f),
                        )
                        TextButton(onClick = { onChoose(number) }) { Text("Scegli") }
                    }
                }
            }
            val stages = listOf(
                "build" to "Sviluppo",
                "review" to "Revisione",
                "report" to "Report finale",
            ).mapNotNull { (key, label) ->
                val text = if (key == "report") pipeline.report else pipeline.stages[key].orEmpty()
                if (text.isBlank()) null else Triple(key, label, text)
            }
            stages.forEach { (key, label, text) ->
                TextButton(onClick = { openStage = if (openStage == key) "" else key }) {
                    Text(if (openStage == key) "Nascondi $label" else "Mostra $label")
                }
                if (openStage == key) {
                    Surface(
                        color = MaterialTheme.colorScheme.surfaceContainerHighest,
                        shape = RoundedCornerShape(12.dp),
                        modifier = Modifier.fillMaxWidth(),
                    ) {
                        Text(
                            text,
                            style = MaterialTheme.typography.bodySmall,
                            modifier = Modifier.padding(10.dp),
                        )
                    }
                    Spacer(Modifier.height(6.dp))
                }
            }
            TextButton(onClick = onDelete) {
                Text("Elimina pipeline", color = MaterialTheme.colorScheme.error)
            }
        }
    }
}

@Composable
private fun SettingsScreen(state: UiState, viewModel: ChatViewModel) {
    val context = LocalContext.current
    var showChannel by remember { mutableStateOf(false) }
    var channelDraft by remember { mutableStateOf("") }

    if (showChannel) {
        AlertDialog(
            onDismissRequest = { showChannel = false },
            title = { Text("Canale di aggiornamento") },
            text = {
                Column {
                    Text(
                        "Indirizzo della release più recente, con l'APK allegato.",
                        style = MaterialTheme.typography.bodySmall,
                    )
                    Spacer(Modifier.height(8.dp))
                    OutlinedTextField(
                        value = channelDraft,
                        onValueChange = { channelDraft = it },
                        singleLine = false,
                        minLines = 2,
                        label = { Text("URL") },
                    )
                }
            },
            confirmButton = {
                TextButton(onClick = {
                    showChannel = false
                    viewModel.setUpdateChannel(channelDraft)
                }) {
                    Text("Salva e controlla")
                }
            },
            dismissButton = {
                TextButton(onClick = { showChannel = false }) { Text("Annulla") }
            },
        )
    }

    Column(
        modifier = Modifier
            .fillMaxSize()
            .verticalScroll(rememberScrollState())
            .padding(horizontal = 20.dp, vertical = 14.dp),
        verticalArrangement = Arrangement.spacedBy(14.dp),
    ) {
        ScreenHeader(title = "Impostazioni")

        SettingsCard {
            Row(verticalAlignment = Alignment.CenterVertically) {
                Box(
                    modifier = Modifier
                        .size(44.dp)
                        .clip(CircleShape)
                        .background(MaterialTheme.colorScheme.primaryContainer),
                    contentAlignment = Alignment.Center,
                ) {
                    Icon(
                        Icons.Filled.Person,
                        contentDescription = null,
                        tint = MaterialTheme.colorScheme.onPrimaryContainer,
                    )
                }
                Spacer(Modifier.width(14.dp))
                Column(Modifier.weight(1f)) {
                    Text(
                        state.username.ifBlank { "Utente NOKK" },
                        style = MaterialTheme.typography.titleMedium,
                        fontWeight = FontWeight.SemiBold,
                    )
                    Text(
                        state.baseUrl.ifBlank { "Server non impostato" },
                        style = MaterialTheme.typography.bodySmall,
                        color = MaterialTheme.colorScheme.onSurfaceVariant,
                        maxLines = 1,
                    )
                }
                Surface(
                    color = MaterialTheme.colorScheme.secondaryContainer,
                    shape = RoundedCornerShape(50),
                ) {
                    Text(
                        "Connesso",
                        style = MaterialTheme.typography.labelSmall,
                        color = MaterialTheme.colorScheme.onSecondaryContainer,
                        modifier = Modifier.padding(horizontal = 10.dp, vertical = 5.dp),
                    )
                }
            }
        }

        SettingsCard {
            Text("Tema", style = MaterialTheme.typography.titleSmall, fontWeight = FontWeight.SemiBold)
            Text(
                "Segui sfondo prende i colori dello sfondo del telefono (Android 12+). Gli altri temi sono fissi, chiari o scuri.",
                style = MaterialTheme.typography.bodySmall,
                color = MaterialTheme.colorScheme.onSurfaceVariant,
            )
            Spacer(Modifier.height(10.dp))
            LazyRow(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                items(ThemeChoice.values().toList()) { theme ->
                    FilterChip(
                        selected = state.theme == theme,
                        onClick = { viewModel.setTheme(theme) },
                        label = { Text(theme.label) },
                        leadingIcon = {
                            Box(
                                Modifier
                                    .size(16.dp)
                                    .clip(CircleShape)
                                    .background(Color(theme.preview)),
                            )
                        },
                    )
                }
            }
            Spacer(Modifier.height(6.dp))
            Text(
                state.theme.detail,
                style = MaterialTheme.typography.labelSmall,
                color = MaterialTheme.colorScheme.onSurfaceVariant,
            )
        }

        if (state.can("connection")) {
            ProviderCard(state, viewModel)
        }

        if (state.can("bots")) {
            SettingsCard {
            SettingsRow(
                icon = { Icon(Icons.Filled.Face, contentDescription = null) },
                title = "Bot",
                detail = "${state.bots.size} disponibili · crea un bot anche da qui",
            ) {
                FilledTonalButton(
                    onClick = {
                        viewModel.setTab(ChatViewModel.TAB_BOTS)
                        viewModel.openBotForm()
                    },
                    shape = RoundedCornerShape(14.dp),
                ) {
                    Text("Crea")
                }
            }
            Spacer(Modifier.height(8.dp))
            OutlinedButton(
                onClick = viewModel::refreshBots,
                shape = RoundedCornerShape(14.dp),
                modifier = Modifier.fillMaxWidth(),
            ) {
                Icon(Icons.Filled.Refresh, contentDescription = null, modifier = Modifier.size(18.dp))
                Spacer(Modifier.width(8.dp))
                Text("Aggiorna elenco bot")
            }
            Spacer(Modifier.height(8.dp))
            OutlinedButton(
                onClick = viewModel::enableBrowserForBots,
                shape = RoundedCornerShape(14.dp),
                modifier = Modifier.fillMaxWidth(),
            ) {
                Icon(Icons.Filled.Build, contentDescription = null, modifier = Modifier.size(18.dp))
                Spacer(Modifier.width(8.dp))
                Text("Abilita browser per i bot")
            }
            Text(
                "Installa il server Playwright (MCP) sul computer: i bot potranno aprire e leggere pagine web, come dal pannello web.",
                style = MaterialTheme.typography.bodySmall,
                color = MaterialTheme.colorScheme.onSurfaceVariant,
            )
            }
        }

        SettingsCard {
            SettingsRow(
                icon = { Icon(Icons.Filled.Refresh, contentDescription = null) },
                title = "Aggiornamenti app",
                detail = "Versione ${state.installedVersion} installata · ${state.update?.let { "disponibile ${it.versionName}" } ?: "aggiornata"}",
            ) {
                TextButton(
                    onClick = { viewModel.checkForUpdates() },
                    enabled = !state.updateChecking,
                ) {
                    Text(if (state.updateChecking) "Controllo…" else "Controlla")
                }
            }
            if (state.update != null) {
                Spacer(Modifier.height(8.dp))
                Button(
                    onClick = { startUpdate(context, state, viewModel) },
                    shape = RoundedCornerShape(14.dp),
                    modifier = Modifier.fillMaxWidth(),
                    enabled = state.updateProgress == null,
                ) {
                    Text(
                        when {
                            state.updateProgress != null -> "Download ${state.updateProgress}%"
                            state.updateReady != null -> "Installa aggiornamento"
                            else -> "Scarica e installa"
                        },
                    )
                }
            }
            state.updateError?.let { message ->
                Spacer(Modifier.height(6.dp))
                Text(
                    message,
                    style = MaterialTheme.typography.bodySmall,
                    color = MaterialTheme.colorScheme.error,
                )
            }
            Spacer(Modifier.height(6.dp))
            OutlinedButton(
                onClick = {
                    channelDraft = state.updateChannel
                    showChannel = true
                },
                shape = RoundedCornerShape(14.dp),
                modifier = Modifier.fillMaxWidth(),
            ) {
                Text("Cambia canale di aggiornamento")
            }
        }

        SettingsCard {
            SettingsRow(
                icon = { Icon(Icons.Filled.Home, contentDescription = null) },
                title = "Widget sulla home",
                detail = "Quattro widget: “chiedi” come una barra di ricerca che apre subito la chat, “chat rapida” con l'ultima risposta, “bot” con i tuoi bot e “pipeline” con lo stato più recente. Tieni premuto sulla home → Widget → NOKK.",
            )
        }

        SettingsCard {
            SettingsRow(
                icon = { Icon(Icons.Filled.Share, contentDescription = null) },
                title = "Condivisione e scorciatoie",
                detail = "Condividi un testo o un link da qualsiasi app. Dal menu di selezione scegli NOKK. Tieni premuta l'icona per “Nuova chat” e “Bot”.",
            )
        }

        SettingsCard {
            SettingsRow(
                icon = { Icon(Icons.Filled.Warning, contentDescription = null) },
                title = "Approvazioni",
                detail = "I comandi che richiedono conferma si fermano e vanno approvati sul computer: il telefono ti avvisa.",
            )
        }

        OutlinedButton(
            onClick = viewModel::logout,
            shape = RoundedCornerShape(16.dp),
            colors = ButtonDefaults.outlinedButtonColors(
                contentColor = MaterialTheme.colorScheme.error,
            ),
            modifier = Modifier.fillMaxWidth().height(48.dp),
        ) {
            Text("Esci da questo telefono")
        }
        Spacer(Modifier.height(8.dp))
    }
}

@Composable
private fun ProviderCard(state: UiState, viewModel: ChatViewModel) {
    val loaded = state.provider.isNotBlank()
    val startProvider = state.provider.ifBlank { "openai" }
    var provider by remember(loaded) { mutableStateOf(startProvider) }
    var model by remember(loaded) {
        mutableStateOf(state.providerModel.ifBlank { Providers.modelFor(startProvider) })
    }
    var apiUrl by remember(loaded) { mutableStateOf(state.providerBaseUrl) }
    var apiKey by remember { mutableStateOf("") }
    var showProviders by remember { mutableStateOf(false) }
    var showModels by remember { mutableStateOf(false) }
    val option = Providers.byId(provider)
    val keyOptional = option?.keyOptional == true
    val hasSavedKey = provider in state.providerConfiguredProviders

    LaunchedEffect(state.providerNotice) {
        if (state.providerNotice != null) apiKey = ""
    }

    SettingsCard {
        Row(verticalAlignment = Alignment.CenterVertically) {
            Column(Modifier.weight(1f)) {
                Text(
                    "Connessione AI",
                    style = MaterialTheme.typography.titleSmall,
                    fontWeight = FontWeight.SemiBold,
                )
                Text(
                    "Provider, modello e chiave: le stesse impostazioni del pannello web.",
                    style = MaterialTheme.typography.bodySmall,
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                )
            }
            if (state.providerLoading) {
                CircularProgressIndicator(Modifier.size(18.dp), strokeWidth = 2.dp)
            }
        }
        if (state.provider.isNotBlank()) {
            Spacer(Modifier.height(6.dp))
            Text(
                "In uso: ${Providers.label(state.provider)} · ${state.providerModel}",
                style = MaterialTheme.typography.labelSmall,
                color = MaterialTheme.colorScheme.onSurfaceVariant,
            )
        }

        Spacer(Modifier.height(10.dp))
        Box {
            OutlinedButton(
                onClick = { showProviders = true },
                shape = RoundedCornerShape(14.dp),
                modifier = Modifier.fillMaxWidth(),
            ) {
                Text(
                    "Provider: ${Providers.label(provider)}",
                    maxLines = 1,
                    overflow = TextOverflow.Ellipsis,
                )
            }
            DropdownMenu(expanded = showProviders, onDismissRequest = { showProviders = false }) {
                Providers.all.forEach { item ->
                    DropdownMenuItem(
                        text = { Text(item.label) },
                        onClick = {
                            showProviders = false
                            provider = item.id
                            model = Providers.modelFor(item.id, state.providerModels)
                            apiKey = ""
                        },
                    )
                }
            }
        }

        Spacer(Modifier.height(8.dp))
        Box {
            OutlinedTextField(
                value = model,
                onValueChange = { model = it.take(120) },
                label = { Text("Modello") },
                placeholder = { Text(option?.defaultModel.orEmpty().ifBlank { "es. gpt-4o-mini" }) },
                singleLine = true,
                shape = RoundedCornerShape(14.dp),
                modifier = Modifier.fillMaxWidth(),
                trailingIcon = if (state.providerCheckedModels.isEmpty()) {
                    null
                } else {
                    {
                        IconButton(onClick = { showModels = true }) {
                            Icon(Icons.Filled.Search, contentDescription = "Scegli tra i modelli disponibili")
                        }
                    }
                },
            )
            DropdownMenu(expanded = showModels, onDismissRequest = { showModels = false }) {
                state.providerCheckedModels.take(60).forEach { name ->
                    DropdownMenuItem(
                        text = { Text(name, maxLines = 1, overflow = TextOverflow.Ellipsis) },
                        onClick = {
                            showModels = false
                            model = name
                        },
                    )
                }
            }
        }

        if (Providers.needsBaseUrl(provider)) {
            Spacer(Modifier.height(8.dp))
            OutlinedTextField(
                value = apiUrl,
                onValueChange = { apiUrl = it.take(300) },
                label = { Text("Indirizzo API") },
                placeholder = {
                    Text(
                        if (provider == "ollama") {
                            "http://localhost:11434/v1"
                        } else {
                            "https://api.example.com/v1"
                        },
                    )
                },
                singleLine = true,
                shape = RoundedCornerShape(14.dp),
                keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Uri),
                modifier = Modifier.fillMaxWidth(),
            )
        }

        Spacer(Modifier.height(8.dp))
        OutlinedTextField(
            value = apiKey,
            onValueChange = { apiKey = it },
            label = { Text("Chiave API") },
            placeholder = {
                Text(
                    when {
                        keyOptional -> "Non richiesta: Ollama gira in locale"
                        hasSavedKey -> "Chiave salvata · lascia vuoto per mantenerla"
                        else -> "Incolla la chiave API"
                    },
                )
            },
            singleLine = true,
            shape = RoundedCornerShape(14.dp),
            visualTransformation = PasswordVisualTransformation(),
            keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Password),
            modifier = Modifier.fillMaxWidth(),
        )
        Text(
            "La chiave resta sul server e non viene mai rimandata al telefono.",
            style = MaterialTheme.typography.labelSmall,
            color = MaterialTheme.colorScheme.onSurfaceVariant,
        )

        Spacer(Modifier.height(10.dp))
        Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            Button(
                onClick = { viewModel.saveProvider(provider, model, apiUrl, apiKey) },
                enabled = !state.providerSaving,
                shape = RoundedCornerShape(14.dp),
                modifier = Modifier.weight(1f).height(48.dp),
            ) {
                if (state.providerSaving) {
                    CircularProgressIndicator(Modifier.size(18.dp), strokeWidth = 2.dp)
                } else {
                    Text("Salva connessione", fontWeight = FontWeight.SemiBold)
                }
            }
            OutlinedButton(
                onClick = { viewModel.checkProvider(provider, model, apiUrl) },
                enabled = !state.providerChecking,
                shape = RoundedCornerShape(14.dp),
                modifier = Modifier.height(48.dp),
            ) {
                Text(if (state.providerChecking) "Verifico…" else "Verifica")
            }
        }

        state.providerNotice?.let { message ->
            Spacer(Modifier.height(6.dp))
            Text(
                message,
                style = MaterialTheme.typography.bodySmall,
                color = MaterialTheme.colorScheme.secondary,
            )
        }
        state.providerCheck?.let { message ->
            Spacer(Modifier.height(6.dp))
            Text(
                message,
                style = MaterialTheme.typography.bodySmall,
                color = MaterialTheme.colorScheme.onSurfaceVariant,
            )
        }
        state.providerError?.let { message ->
            Spacer(Modifier.height(6.dp))
            Text(
                message,
                style = MaterialTheme.typography.bodySmall,
                color = MaterialTheme.colorScheme.error,
            )
        }
    }
}

@Composable
private fun SettingsCard(content: @Composable () -> Unit) {
    Card(
        colors = CardDefaults.cardColors(
            containerColor = MaterialTheme.colorScheme.surfaceContainer,
        ),
        shape = RoundedCornerShape(22.dp),
        modifier = Modifier.fillMaxWidth(),
    ) {
        Column(Modifier.padding(16.dp)) { content() }
    }
}

@Composable
private fun UpdateBanner(state: UiState, viewModel: ChatViewModel) {
    val release = state.update ?: return
    if (state.updateDismissed) return
    val context = LocalContext.current
    Card(
        colors = CardDefaults.cardColors(
            containerColor = MaterialTheme.colorScheme.primaryContainer,
        ),
        shape = RoundedCornerShape(18.dp),
        modifier = Modifier
            .fillMaxWidth()
            .padding(horizontal = 16.dp, vertical = 8.dp),
    ) {
        Column(Modifier.padding(14.dp)) {
            Row(verticalAlignment = Alignment.CenterVertically) {
                Icon(
                    Icons.Filled.Refresh,
                    contentDescription = null,
                    tint = MaterialTheme.colorScheme.onPrimaryContainer,
                )
                Spacer(Modifier.width(10.dp))
                Column(Modifier.weight(1f)) {
                    Text(
                        "Aggiornamento ${release.versionName}",
                        style = MaterialTheme.typography.titleSmall,
                        fontWeight = FontWeight.SemiBold,
                    )
                    Text(
                        if (release.notes.isBlank()) "Una nuova versione di NOKK è pronta." else release.notes,
                        style = MaterialTheme.typography.bodySmall,
                        maxLines = 3,
                        overflow = TextOverflow.Ellipsis,
                    )
                }
            }
            if (state.updateProgress != null) {
                Spacer(Modifier.height(10.dp))
                LinearProgressIndicator(
                    progress = { (state.updateProgress ?: 0) / 100f },
                    modifier = Modifier.fillMaxWidth(),
                )
            }
            state.updateError?.let { message ->
                Spacer(Modifier.height(6.dp))
                Text(
                    message,
                    style = MaterialTheme.typography.bodySmall,
                    color = MaterialTheme.colorScheme.error,
                )
            }
            Spacer(Modifier.height(6.dp))
            Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                Button(
                    onClick = { startUpdate(context, state, viewModel) },
                    enabled = state.updateProgress == null,
                    shape = RoundedCornerShape(14.dp),
                ) {
                    Text(
                        when {
                            state.updateProgress != null -> "${state.updateProgress}%"
                            state.updateReady != null -> "Installa"
                            else -> "Aggiorna"
                        },
                    )
                }
                TextButton(onClick = viewModel::dismissUpdate) { Text("Più tardi") }
            }
        }
    }
}

/** Scarica l'APK; se è già pronto chiede il permesso e apre l'installer. */
private fun startUpdate(context: android.content.Context, state: UiState, viewModel: ChatViewModel) {
    val ready = state.updateReady
    if (ready == null) {
        viewModel.downloadUpdate()
        return
    }
    if (!canInstallApk(context)) {
        openInstallPermission(context)
        return
    }
    installApk(context, ready)
}

@Composable
private fun SettingsRow(
    icon: @Composable () -> Unit,
    title: String,
    detail: String,
    trailing: @Composable () -> Unit = {},
) {
    Row(verticalAlignment = Alignment.CenterVertically) {
        Box(
            modifier = Modifier
                .size(38.dp)
                .clip(RoundedCornerShape(12.dp))
                .background(MaterialTheme.colorScheme.surfaceContainerHighest),
            contentAlignment = Alignment.Center,
        ) {
            androidx.compose.runtime.CompositionLocalProvider(
                androidx.compose.material3.LocalContentColor provides MaterialTheme.colorScheme.onSurfaceVariant,
            ) { icon() }
        }
        Spacer(Modifier.width(12.dp))
        Column(Modifier.weight(1f)) {
            Text(
                title,
                style = MaterialTheme.typography.titleSmall,
                fontWeight = FontWeight.SemiBold,
            )
            Text(
                detail,
                style = MaterialTheme.typography.bodySmall,
                color = MaterialTheme.colorScheme.onSurfaceVariant,
            )
        }
        trailing()
    }
}
