package com.nokk.mobile

import android.app.Application
import androidx.lifecycle.AndroidViewModel
import androidx.lifecycle.viewModelScope
import com.nokk.mobile.data.Bot
import com.nokk.mobile.data.ChatMessage
import com.nokk.mobile.data.SessionExpired
import com.nokk.mobile.data.normaliseBaseUrl
import com.nokk.mobile.widget.QuickChatWidget
import androidx.glance.appwidget.updateAll
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.flow.update
import kotlinx.coroutines.launch

data class UiState(
    val baseUrl: String = "",
    val username: String = "",
    val loggedIn: Boolean = false,
    val tab: Int = 0,
    val messages: List<ChatMessage> = emptyList(),
    val draft: String = "",
    val streaming: String = "",
    val sending: Boolean = false,
    val error: String? = null,
    val bots: List<Bot> = emptyList(),
    val botsError: String? = null,
    val selectedBot: Bot? = null,
    val busy: Boolean = false,
    val showBotForm: Boolean = false,
    val botSaving: Boolean = false,
    val botNotice: String? = null,
)

class ChatViewModel(app: Application) : AndroidViewModel(app) {
    private val application = app as NokkApplication
    private val prefs = application.prefs
    private val client = application.client

    private val _state = MutableStateFlow(
        UiState(
            baseUrl = prefs.baseUrl,
            username = prefs.username,
            loggedIn = prefs.loggedIn,
            selectedBot = prefs.selectedBotId
                .takeIf { it.isNotBlank() }
                ?.let { Bot(id = it, name = prefs.selectedBotName.ifBlank { "Bot" }, emoji = "🤖", role = "") },
        ),
    )
    val state: StateFlow<UiState> = _state.asStateFlow()

    init {
        if (prefs.loggedIn) refreshBots()
    }

    fun setTab(tab: Int) {
        _state.update { it.copy(tab = tab) }
    }

    fun setDraft(text: String) {
        _state.update { it.copy(draft = text) }
    }

    fun clearDraft() {
        _state.update { it.copy(draft = "") }
    }

    fun dismissError() {
        _state.update { it.copy(error = null) }
    }

    /** Testo arrivato da una condivisione, da un link o da una scorciatoia. */
    fun prefill(text: String) {
        if (text.isBlank()) return
        _state.update { it.copy(draft = text, tab = 0) }
    }

    fun newChat() {
        _state.update {
            it.copy(messages = emptyList(), streaming = "", error = null, draft = "")
        }
    }

    fun logout() {
        prefs.clearSession()
        _state.update {
            it.copy(
                loggedIn = false,
                messages = emptyList(),
                bots = emptyList(),
                selectedBot = null,
                showBotForm = false,
                botNotice = null,
            )
        }
    }

    fun login(baseUrl: String, username: String, password: String) {
        if (_state.value.busy) return
        val base = normaliseBaseUrl(baseUrl)
        if (base.isEmpty()) {
            _state.update { it.copy(error = "Inserisci l'indirizzo del server.") }
            return
        }
        if (password.isBlank()) {
            _state.update { it.copy(error = "Inserisci la password.") }
            return
        }
        _state.update { it.copy(busy = true, error = null) }
        viewModelScope.launch {
            val problem = client.login(base, username, password)
            if (problem != null) {
                _state.update { it.copy(busy = false, error = problem) }
                return@launch
            }
            _state.update {
                it.copy(
                    busy = false,
                    loggedIn = true,
                    baseUrl = base,
                    username = username.trim(),
                    error = null,
                )
            }
            refreshBots()
        }
    }

    fun refreshBots() {
        val base = prefs.baseUrl.ifBlank { _state.value.baseUrl }
        if (!_state.value.loggedIn || base.isBlank()) return
        viewModelScope.launch {
            try {
                val bots = client.bots(base)
                _state.update { current ->
                    val selected = current.selectedBot?.let { bot ->
                        bots.firstOrNull { it.id == bot.id }
                    }
                    current.copy(
                        bots = bots,
                        botsError = null,
                        selectedBot = selected ?: current.selectedBot,
                    )
                }
            } catch (error: SessionExpired) {
                expireSession()
            } catch (error: Exception) {
                _state.update { it.copy(botsError = error.message ?: "Bot non disponibili.") }
            }
        }
    }

    fun selectBot(bot: Bot?) {
        prefs.selectedBotId = bot?.id.orEmpty()
        prefs.selectedBotName = bot?.name.orEmpty()
        _state.update { it.copy(selectedBot = bot, tab = 0) }
    }

    fun openBotForm() {
        _state.update { it.copy(showBotForm = true, botsError = null, botNotice = null) }
    }

    fun closeBotForm() {
        _state.update { it.copy(showBotForm = false, botSaving = false) }
    }

    fun dismissBotNotice() {
        _state.update { it.copy(botNotice = null) }
    }

    /** Crea un bot sul server con nome, icona, ruolo e permesso terminale. */
    fun createBot(name: String, emoji: String, role: String, allowTerminal: Boolean) {
        val cleanName = name.trim()
        val current = _state.value
        if (current.botSaving) return
        if (cleanName.isEmpty()) {
            _state.update { it.copy(botsError = "Dai un nome al bot.") }
            return
        }
        if (!current.loggedIn) {
            _state.update { it.copy(botsError = "Accedi al server per creare un bot.") }
            return
        }
        _state.update { it.copy(botSaving = true, botsError = null) }
        viewModelScope.launch {
            try {
                val bots = client.createBot(
                    baseUrl = prefs.baseUrl,
                    name = cleanName,
                    emoji = emoji,
                    role = role,
                    allowTerminal = allowTerminal,
                )
                val created = bots.firstOrNull { it.name == cleanName }
                _state.update {
                    it.copy(
                        botSaving = false,
                        bots = bots,
                        showBotForm = false,
                        botsError = null,
                        botNotice = created?.let { bot -> "${bot.emoji} ${bot.name} è pronto" }
                            ?: "Bot creato",
                    )
                }
            } catch (expired: SessionExpired) {
                expireSession()
            } catch (error: Exception) {
                _state.update {
                    it.copy(
                        botSaving = false,
                        botsError = error.message ?: "Non sono riuscito a creare il bot.",
                    )
                }
            }
        }
    }

    fun send(text: String = _state.value.draft) {
        val message = text.trim()
        val current = _state.value
        if (message.isEmpty() || current.sending) return
        if (!current.loggedIn) {
            _state.update { it.copy(error = "Accedi al server NOKK nelle impostazioni.") }
            return
        }
        val history = current.messages + ChatMessage("user", message)
        _state.update {
            it.copy(messages = history, draft = "", sending = true, streaming = "", error = null)
        }
        viewModelScope.launch {
            try {
                val outcome = client.chat(
                    baseUrl = prefs.baseUrl,
                    messages = history,
                    botId = current.selectedBot?.id,
                ) { partial ->
                    _state.update { it.copy(streaming = partial) }
                }
                if (outcome.error != null) {
                    _state.update { it.copy(sending = false, streaming = "", error = outcome.error) }
                } else {
                    val reply = outcome.reply.ifBlank { "Nessuna risposta." }
                    prefs.lastReply = reply
                    _state.update {
                        it.copy(
                            messages = it.messages + ChatMessage("assistant", reply),
                            sending = false,
                            streaming = "",
                        )
                    }
                    QuickChatWidget().updateAll(application)
                }
            } catch (expired: SessionExpired) {
                expireSession()
            } catch (error: Exception) {
                _state.update {
                    it.copy(
                        sending = false,
                        streaming = "",
                        error = error.message ?: "Richiesta non riuscita.",
                    )
                }
            }
        }
    }

    private fun expireSession() {
        prefs.clearSession()
        _state.update {
            it.copy(
                loggedIn = false,
                sending = false,
                streaming = "",
                error = "Sessione scaduta: accedi di nuovo.",
            )
        }
    }
}
