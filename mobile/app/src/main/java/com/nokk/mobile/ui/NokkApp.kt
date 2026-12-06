@file:OptIn(androidx.compose.material3.ExperimentalMaterial3Api::class)

package com.nokk.mobile.ui

import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.layout.widthIn
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.lazy.rememberLazyListState
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.Face
import androidx.compose.material.icons.filled.Home
import androidx.compose.material.icons.filled.Refresh
import androidx.compose.material.icons.filled.Send
import androidx.compose.material.icons.filled.Settings
import androidx.compose.material3.AssistChip
import androidx.compose.material3.Button
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.FilledIconButton
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.ListItem
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.NavigationBar
import androidx.compose.material3.NavigationBarItem
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Scaffold
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.material3.TopAppBar
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.text.input.PasswordVisualTransformation
import androidx.compose.ui.unit.dp
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import com.nokk.mobile.ChatViewModel
import com.nokk.mobile.UiState
import com.nokk.mobile.data.ChatMessage

@Composable
fun NokkApp(viewModel: ChatViewModel) {
    val state by viewModel.state.collectAsStateWithLifecycle()
    if (!state.loggedIn) {
        LoginScreen(state, onLogin = viewModel::login)
        return
    }
    Scaffold(
        topBar = {
            TopAppBar(
                title = { Text("NOKK") },
                actions = {
                    IconButton(onClick = viewModel::newChat) {
                        Icon(Icons.Filled.Refresh, contentDescription = "Nuova chat")
                    }
                },
            )
        },
        bottomBar = {
            NavigationBar {
                NavigationBarItem(
                    selected = state.tab == 0,
                    onClick = { viewModel.setTab(0) },
                    icon = { Icon(Icons.Filled.Home, contentDescription = null) },
                    label = { Text("Chat") },
                )
                NavigationBarItem(
                    selected = state.tab == 1,
                    onClick = {
                        viewModel.setTab(1)
                        viewModel.refreshBots()
                    },
                    icon = { Icon(Icons.Filled.Face, contentDescription = null) },
                    label = { Text("Bot") },
                )
                NavigationBarItem(
                    selected = state.tab == 2,
                    onClick = { viewModel.setTab(2) },
                    icon = { Icon(Icons.Filled.Settings, contentDescription = null) },
                    label = { Text("Impostazioni") },
                )
            }
        },
    ) { padding ->
        Box(Modifier.fillMaxSize().padding(padding)) {
            when (state.tab) {
                0 -> ChatScreen(state, viewModel)
                1 -> BotsScreen(state, viewModel)
                else -> SettingsScreen(state, viewModel)
            }
        }
    }
}

@Composable
private fun LoginScreen(state: UiState, onLogin: (String, String, String) -> Unit) {
    var baseUrl by rememberSaveable { mutableStateOf(state.baseUrl) }
    var username by rememberSaveable { mutableStateOf(state.username) }
    var password by rememberSaveable { mutableStateOf("") }
    Surface(Modifier.fillMaxSize(), color = MaterialTheme.colorScheme.background) {
        Column(
            modifier = Modifier
                .fillMaxSize()
                .verticalScroll(rememberScrollState())
                .padding(24.dp),
            verticalArrangement = Arrangement.Center,
        ) {
            Text("NOKK", style = MaterialTheme.typography.headlineLarge, fontWeight = FontWeight.Bold)
            Text(
                "Collega il telefono al tuo server NOKK.",
                style = MaterialTheme.typography.bodyMedium,
                color = MaterialTheme.colorScheme.onSurfaceVariant,
            )
            Spacer(Modifier.height(24.dp))
            OutlinedTextField(
                value = baseUrl,
                onValueChange = { baseUrl = it },
                label = { Text("Indirizzo del server") },
                placeholder = { Text("http://192.168.1.10:8000") },
                singleLine = true,
                keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Uri),
                modifier = Modifier.fillMaxWidth(),
            )
            Spacer(Modifier.height(10.dp))
            OutlinedTextField(
                value = username,
                onValueChange = { username = it },
                label = { Text("Nome utente") },
                singleLine = true,
                modifier = Modifier.fillMaxWidth(),
            )
            Spacer(Modifier.height(10.dp))
            OutlinedTextField(
                value = password,
                onValueChange = { password = it },
                label = { Text("Password") },
                singleLine = true,
                visualTransformation = PasswordVisualTransformation(),
                keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Password),
                modifier = Modifier.fillMaxWidth(),
            )
            state.error?.let { error ->
                Spacer(Modifier.height(10.dp))
                Text(error, color = MaterialTheme.colorScheme.error, style = MaterialTheme.typography.bodySmall)
            }
            Spacer(Modifier.height(18.dp))
            Button(
                onClick = { onLogin(baseUrl, username, password) },
                enabled = !state.busy,
                modifier = Modifier.fillMaxWidth(),
            ) {
                if (state.busy) {
                    CircularProgressIndicator(Modifier.size(18.dp), strokeWidth = 2.dp)
                } else {
                    Text("Entra")
                }
            }
        }
    }
}

@Composable
private fun ChatScreen(state: UiState, viewModel: ChatViewModel) {
    val listState = rememberLazyListState()
    val bubbles = state.messages.size + if (state.sending) 1 else 0
    LaunchedEffect(bubbles) {
        if (bubbles > 0) listState.animateScrollToItem(bubbles - 1)
    }
    Column(Modifier.fillMaxSize()) {
        Row(
            modifier = Modifier.fillMaxWidth().padding(horizontal = 16.dp, vertical = 8.dp),
            verticalAlignment = Alignment.CenterVertically,
        ) {
            AssistChip(
                onClick = { viewModel.setTab(1) },
                label = {
                    Text(
                        state.selectedBot?.let { "${it.emoji} ${it.name}" } ?: "🤖 Scegli bot",
                    )
                },
            )
            Spacer(Modifier.width(8.dp))
            if (state.selectedBot != null) {
                Text(
                    "con bot",
                    style = MaterialTheme.typography.labelSmall,
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                )
            }
        }
        LazyColumn(
            state = listState,
            modifier = Modifier.weight(1f).fillMaxWidth(),
            contentPadding = PaddingValues(16.dp),
            verticalArrangement = Arrangement.spacedBy(10.dp),
        ) {
            if (state.messages.isEmpty() && !state.sending) {
                item {
                    Text(
                        "Chiedi qualcosa a NOKK oppure condividi un testo da un'altra app: lo trovi già scritto qui.",
                        style = MaterialTheme.typography.bodyMedium,
                        color = MaterialTheme.colorScheme.onSurfaceVariant,
                    )
                }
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
                modifier = Modifier.padding(horizontal = 16.dp),
            )
        }
        Row(
            modifier = Modifier.fillMaxWidth().padding(12.dp),
            verticalAlignment = Alignment.Bottom,
        ) {
            OutlinedTextField(
                value = state.draft,
                onValueChange = viewModel::setDraft,
                modifier = Modifier.weight(1f),
                placeholder = { Text("Scrivi a NOKK") },
                maxLines = 5,
            )
            Spacer(Modifier.width(8.dp))
            FilledIconButton(
                onClick = { viewModel.send() },
                enabled = !state.sending && state.draft.isNotBlank(),
            ) {
                Icon(Icons.Filled.Send, contentDescription = "Invia")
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
    ) {
        Surface(
            color = if (isUser) {
                MaterialTheme.colorScheme.primaryContainer
            } else {
                MaterialTheme.colorScheme.surfaceVariant
            },
            shape = MaterialTheme.shapes.large,
            modifier = Modifier.widthIn(max = 320.dp),
        ) {
            Text(
                message.content,
                modifier = Modifier.padding(12.dp),
                style = MaterialTheme.typography.bodyMedium,
            )
        }
    }
}

@Composable
private fun BotsScreen(state: UiState, viewModel: ChatViewModel) {
    Column(Modifier.fillMaxSize()) {
        Row(
            modifier = Modifier.fillMaxWidth().padding(16.dp),
            verticalAlignment = Alignment.CenterVertically,
        ) {
            Text("Bot", style = MaterialTheme.typography.titleLarge)
            Spacer(Modifier.weight(1f))
            IconButton(onClick = viewModel::refreshBots) {
                Icon(Icons.Filled.Refresh, contentDescription = "Aggiorna i bot")
            }
        }
        state.botsError?.let { error ->
            Text(
                error,
                color = MaterialTheme.colorScheme.error,
                style = MaterialTheme.typography.bodySmall,
                modifier = Modifier.padding(horizontal = 16.dp),
            )
        }
        LazyColumn(
            modifier = Modifier.weight(1f),
            contentPadding = PaddingValues(horizontal = 16.dp),
            verticalArrangement = Arrangement.spacedBy(6.dp),
        ) {
            item {
                ListItem(
                    headlineContent = { Text("Chat normale") },
                    supportingContent = { Text("Nessun bot: risponde NOKK") },
                    modifier = Modifier.clickable { viewModel.selectBot(null) },
                )
            }
            items(state.bots) { bot ->
                ListItem(
                    headlineContent = { Text("${bot.emoji} ${bot.name}") },
                    supportingContent = { Text(bot.role.ifBlank { "Bot NOKK" }) },
                    modifier = Modifier.clickable { viewModel.selectBot(bot) },
                )
            }
        }
        if (state.bots.isEmpty() && state.botsError == null) {
            Text(
                "Nessun bot: creane uno da NOKK sul computer.",
                style = MaterialTheme.typography.bodySmall,
                color = MaterialTheme.colorScheme.onSurfaceVariant,
                modifier = Modifier.padding(16.dp),
            )
        }
    }
}

@Composable
private fun SettingsScreen(state: UiState, viewModel: ChatViewModel) {
    Column(
        modifier = Modifier
            .fillMaxSize()
            .verticalScroll(rememberScrollState())
            .padding(20.dp),
        verticalArrangement = Arrangement.spacedBy(10.dp),
    ) {
        Text("Impostazioni", style = MaterialTheme.typography.titleLarge)
        Text("Server: ${state.baseUrl.ifBlank { "—" }}", style = MaterialTheme.typography.bodyMedium)
        Text(
            "Utente: ${state.username.ifBlank { "—" }}",
            style = MaterialTheme.typography.bodyMedium,
            color = MaterialTheme.colorScheme.onSurfaceVariant,
        )
        OutlinedButton(onClick = viewModel::refreshBots) {
            Text("Aggiorna elenco bot")
        }
        OutlinedButton(onClick = viewModel::logout) {
            Text("Esci da questo telefono")
        }
        HorizontalDivider(Modifier.padding(vertical = 6.dp))
        Text("Widget", style = MaterialTheme.typography.titleMedium)
        Text(
            "Tieni premuto sulla home, scegli Widget e aggiungi “NOKK · chat rapida”: mostra l'ultima risposta e apre chat o bot con un tocco.",
            style = MaterialTheme.typography.bodySmall,
        )
        Text("Condivisione", style = MaterialTheme.typography.titleMedium)
        Text(
            "Da qualsiasi app: Condividi → NOKK. Anche il testo selezionato può essere inviato a NOKK dal menu di selezione.",
            style = MaterialTheme.typography.bodySmall,
        )
        Text("Scorciatoie", style = MaterialTheme.typography.titleMedium)
        Text(
            "Tieni premuta l'icona per “Nuova chat” e “Bot”.",
            style = MaterialTheme.typography.bodySmall,
        )
        Text("Approvazioni", style = MaterialTheme.typography.titleMedium)
        Text(
            "I comandi che richiedono conferma restano da approvare sul computer: il telefono ti avvisa e si ferma.",
            style = MaterialTheme.typography.bodySmall,
        )
    }
}
