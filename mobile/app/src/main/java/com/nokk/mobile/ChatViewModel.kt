package com.nokk.mobile

import android.app.Application
import androidx.glance.appwidget.updateAll
import androidx.lifecycle.AndroidViewModel
import androidx.lifecycle.viewModelScope
import com.nokk.mobile.data.AppRelease
import com.nokk.mobile.data.Bot
import com.nokk.mobile.data.BotTemplate
import com.nokk.mobile.data.isNewerVersion
import com.nokk.mobile.data.ChatMessage
import com.nokk.mobile.data.Conversation
import com.nokk.mobile.data.Pipeline
import com.nokk.mobile.data.PlannerItem
import com.nokk.mobile.data.Providers
import com.nokk.mobile.data.SessionExpired
import com.nokk.mobile.data.normaliseBaseUrl
import com.nokk.mobile.data.providerFormProblem
import com.nokk.mobile.ui.ThemeChoice
import com.nokk.mobile.widget.BotsWidget
import com.nokk.mobile.widget.PipelineWidget
import com.nokk.mobile.widget.QuickChatWidget
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.flow.update
import kotlinx.coroutines.launch
import org.json.JSONArray
import org.json.JSONObject

data class UiState(
    val baseUrl: String = "",
    val username: String = "",
    val loggedIn: Boolean = false,
    val tab: Int = 0,
    val conversations: List<Conversation> = emptyList(),
    val activeChatId: String = "",
    val draft: String = "",
    val streaming: String = "",
    val sending: Boolean = false,
    val error: String? = null,
    val bots: List<Bot> = emptyList(),
    val botTemplates: List<BotTemplate> = emptyList(),
    val botsError: String? = null,
    val selectedBot: Bot? = null,
    val busy: Boolean = false,
    val showBotForm: Boolean = false,
    val editingBot: Bot? = null,
    val botSaving: Boolean = false,
    val botNotice: String? = null,
    val botSection: Int = 0,
    val pipelines: List<Pipeline> = emptyList(),
    val pipelinesError: String? = null,
    val pipelineSaving: Boolean = false,
    val pipelineNotice: String? = null,
    val installedVersion: String = BuildConfig.VERSION_NAME,
    val updateChannel: String = "",
    val update: AppRelease? = null,
    val updateChecking: Boolean = false,
    val updateProgress: Int? = null,
    val updateError: String? = null,
    val updateDismissed: Boolean = false,
    val updateReady: java.io.File? = null,
    val theme: ThemeChoice = ThemeChoice.SYSTEM,
    val provider: String = "",
    val providerModel: String = "",
    val providerBaseUrl: String = "",
    val providerConfigured: Boolean = false,
    val providerConfiguredProviders: Set<String> = emptySet(),
    val providerModels: Map<String, String> = emptyMap(),
    val providerLoading: Boolean = false,
    val providerSaving: Boolean = false,
    val providerChecking: Boolean = false,
    val providerError: String? = null,
    val providerNotice: String? = null,
    val providerCheck: String? = null,
    val providerCheckedModels: List<String> = emptyList(),
    val permissions: Set<String> = emptySet(),
    val knownPermissions: Set<String> = emptySet(),
    val focusComposer: Boolean = false,
    val plannerEvents: List<PlannerItem> = emptyList(),
    val plannerTasks: List<PlannerItem> = emptyList(),
    val plannerLoading: Boolean = false,
    val plannerSaving: Boolean = false,
    val plannerError: String? = null,
    val plannerNotice: String? = null,
) {
    val activeConversation: Conversation?
        get() = conversations.firstOrNull { it.id == activeChatId }

    val messages: List<ChatMessage> get() = activeConversation?.messages.orEmpty()

    /**
     * Vero se l'utente può usare l'area. Con permessi non ancora letti, o con un
     * server che non conosce ancora il permesso, non si nasconde nulla.
     */
    fun can(permission: String): Boolean =
        permissions.isEmpty() || permissions.contains(permission) || permission !in knownPermissions
}

class ChatViewModel(app: Application) : AndroidViewModel(app) {
    private val application = app as NokkApplication
    private val prefs = application.prefs
    private val client = application.client
    private val updater = application.updater

    private val _state = MutableStateFlow(
        UiState(
            baseUrl = prefs.baseUrl,
            username = prefs.username,
            loggedIn = prefs.loggedIn,
            theme = ThemeChoice.fromId(prefs.theme),
            selectedBot = prefs.selectedBotId
                .takeIf { it.isNotBlank() }
                ?.let { Bot(id = it, name = prefs.selectedBotName.ifBlank { "Bot" }, emoji = "🤖", role = "") },
            conversations = storedConversations(),
        ),
    )
    val state: StateFlow<UiState> = _state.asStateFlow()

    init {
        _state.update { it.copy(updateChannel = prefs.updateChannel) }
        val saved = _state.value.conversations
        if (saved.isEmpty()) {
            val first = newConversation()
            commitConversations(listOf(first), first.id)
        } else {
            val active = prefs.activeConversation.takeIf { id -> saved.any { it.id == id } }
                ?: saved.first().id
            commitConversations(saved, active)
        }
        if (prefs.loggedIn) {
            refreshBots()
            loadProviderSettings()
            refreshSession()
            refreshPlanner()
        }
        checkForUpdates(manual = false)
    }

    private fun storedConversations(): List<Conversation> {
        val raw = prefs.conversations
        if (raw.isBlank()) return emptyList()
        return runCatching {
            val array = JSONArray(raw)
            buildList {
                for (index in 0 until array.length()) {
                    val item = array.optJSONObject(index) ?: continue
                    val id = item.optString("id")
                    if (id.isEmpty()) continue
                    val messages = mutableListOf<ChatMessage>()
                    item.optJSONArray("messages")?.let { saved ->
                        for (position in 0 until saved.length()) {
                            val message = saved.optJSONObject(position) ?: continue
                            val role = message.optString("role")
                            if (role.isNotEmpty()) {
                                messages.add(ChatMessage(role, message.optString("content")))
                            }
                        }
                    }
                    add(
                        Conversation(
                            id = id,
                            title = item.optString("title", "Nuova chat"),
                            messages = messages,
                            updatedAt = item.optLong("updated_at", 0L),
                        ),
                    )
                }
            }
        }.getOrDefault(emptyList())
    }

    private fun newConversation() = Conversation(
        id = java.util.UUID.randomUUID().toString(),
        title = "Nuova chat",
        updatedAt = System.currentTimeMillis(),
    )

    private fun persistConversations(list: List<Conversation>, activeId: String) {
        val array = JSONArray()
        for (conversation in list) {
            val messages = JSONArray()
            for (message in conversation.messages) {
                messages.put(JSONObject().put("role", message.role).put("content", message.content))
            }
            array.put(
                JSONObject()
                    .put("id", conversation.id)
                    .put("title", conversation.title)
                    .put("messages", messages)
                    .put("updated_at", conversation.updatedAt),
            )
        }
        prefs.conversations = array.toString()
        prefs.activeConversation = activeId
    }

    private fun commitConversations(list: List<Conversation>, activeId: String) {
        persistConversations(list, activeId)
        _state.update { it.copy(conversations = list, activeChatId = activeId) }
    }

    /** Apre una chat diversa; la cronologia di quella corrente resta salvata. */
    fun selectChat(id: String) {
        val current = _state.value
        if (current.sending || current.conversations.none { it.id == id }) return
        commitConversations(current.conversations, id)
        _state.update { it.copy(draft = "", streaming = "", error = null) }
    }

    /** Crea una chat nuova, in cima all'elenco. */
    fun newChat() {
        val current = _state.value
        if (current.sending) return
        val fresh = newConversation()
        commitConversations(listOf(fresh) + current.conversations, fresh.id)
        _state.update { it.copy(draft = "", streaming = "", error = null) }
    }

    fun deleteChat(id: String) {
        val current = _state.value
        if (current.sending) return
        val remaining = current.conversations.filterNot { it.id == id }.ifEmpty { listOf(newConversation()) }
        val active = if (current.activeChatId == id) remaining.first().id else current.activeChatId
        commitConversations(remaining, active)
        _state.update { it.copy(draft = "", streaming = "", error = null) }
    }

    /** Apre subito la casella di scrittura, come dal widget di ricerca. */
    fun openQuickAsk() {
        _state.update { it.copy(tab = TAB_CHAT, focusComposer = true) }
    }

    fun consumeComposerFocus() {
        _state.update { it.copy(focusComposer = false) }
    }

    /**
     * Controlla l'ultima release. Automatico una volta al giorno, oppure
     * subito quando l'utente preme "Controlla".
     */
    fun checkForUpdates(manual: Boolean = true) {
        if (_state.value.updateChecking) return
        val last = prefs.lastUpdateCheck
        val fresh = System.currentTimeMillis() - last < DAY_MILLIS
        if (!manual && last != 0L && fresh) return
        _state.update { it.copy(updateChecking = true, updateError = null) }
        viewModelScope.launch {
            try {
                val release = updater.latest(prefs.updateChannel)
                prefs.lastUpdateCheck = System.currentTimeMillis()
                val newer = release?.takeIf { isNewerVersion(it.versionName, BuildConfig.VERSION_NAME) }
                _state.update {
                    it.copy(
                        updateChecking = false,
                        update = newer,
                        updateDismissed = newer == null || newer.versionName == prefs.skippedUpdate,
                        updateError = null,
                    )
                }
            } catch (error: Exception) {
                _state.update {
                    it.copy(
                        updateChecking = false,
                        updateError = error.message ?: "Aggiornamenti non disponibili.",
                    )
                }
            }
        }
    }

    /** Cambia il canale di aggiornamento e ricontrolla subito. */
    fun setUpdateChannel(url: String) {
        prefs.updateChannel = url
        _state.update { it.copy(updateChannel = prefs.updateChannel) }
        checkForUpdates(manual = true)
    }

    /** L'utente rimanda: non riproponiamo questa versione a ogni avvio. */
    fun dismissUpdate() {
        prefs.skippedUpdate = _state.value.update?.versionName.orEmpty()
        _state.update { it.copy(updateDismissed = true) }
    }

    /** Scarica l'APK con verifica di dimensione e SHA-256. */
    fun downloadUpdate() {
        val release = _state.value.update ?: return
        if (_state.value.updateProgress != null) return
        _state.update { it.copy(updateProgress = 0, updateError = null, updateReady = null) }
        viewModelScope.launch {
            try {
                val file = updater.download(
                    release,
                    java.io.File(getApplication<Application>().cacheDir, "updates/nokk-${release.versionName}.apk"),
                ) { percent -> _state.update { it.copy(updateProgress = percent) } }
                _state.update { it.copy(updateProgress = null, updateReady = file) }
            } catch (error: Exception) {
                _state.update {
                    it.copy(
                        updateProgress = null,
                        updateError = error.message ?: "Download non riuscito.",
                    )
                }
            }
        }
    }

    /** Cambia tema e lo ricorda: vale anche al prossimo avvio e al login. */
    fun setTheme(theme: ThemeChoice) {
        prefs.theme = theme.id
        _state.update { it.copy(theme = theme) }
    }

    fun setTab(tab: Int) {
        _state.update { it.copy(tab = tab) }
        when (tab) {
            TAB_PLAN -> refreshPlanner()
            TAB_BOTS -> refreshBots()
            TAB_SETTINGS -> {
                loadProviderSettings()
                refreshSession()
            }
        }
    }

    /** Carica ruolo e permessi: le sezioni non consentite spariscono dall'app. */
    fun refreshSession() {
        val base = prefs.baseUrl.ifBlank { _state.value.baseUrl }
        if (!_state.value.loggedIn || base.isBlank()) return
        viewModelScope.launch {
            try {
                val info = client.session(base)
                _state.update {
                    it.copy(
                        permissions = info.permissions,
                        knownPermissions = info.knownPermissions,
                    )
                }
            } catch (expired: SessionExpired) {
                expireSession()
            } catch (_: Exception) {
                // Senza permessi leggibili l'app resta completa, il server decide.
            }
        }
    }

    /** Attività e calendario dal server. */
    fun refreshPlanner() {
        val base = prefs.baseUrl.ifBlank { _state.value.baseUrl }
        if (!_state.value.loggedIn || base.isBlank() || _state.value.plannerLoading) return
        _state.update { it.copy(plannerLoading = true, plannerError = null) }
        viewModelScope.launch {
            try {
                val payload = client.planner(base)
                _state.update {
                    it.copy(
                        plannerEvents = payload.events,
                        plannerTasks = payload.tasks,
                        plannerLoading = false,
                        plannerError = null,
                    )
                }
            } catch (expired: SessionExpired) {
                expireSession()
            } catch (error: Exception) {
                _state.update {
                    it.copy(
                        plannerLoading = false,
                        plannerError = error.message ?: "Piano non disponibile.",
                    )
                }
            }
        }
    }

    /** Aggiunge un'attività o un evento al piano personale. */
    fun addPlannerItem(kind: String, title: String, whenText: String, description: String) {
        val current = _state.value
        if (current.plannerSaving) return
        val cleanTitle = title.trim()
        val cleanWhen = whenText.trim()
        if (cleanTitle.isEmpty()) {
            _state.update { it.copy(plannerError = "Dai un titolo all'elemento.") }
            return
        }
        if (cleanWhen.isEmpty()) {
            _state.update {
                it.copy(
                    plannerError = if (kind == "event") {
                        "Scrivi data e ora dell'evento, per esempio 12/03/2026 18:00."
                    } else {
                        "Scrivi la scadenza, per esempio 12/03/2026."
                    },
                )
            }
            return
        }
        val base = prefs.baseUrl.ifBlank { current.baseUrl }
        if (base.isBlank()) {
            _state.update { it.copy(plannerError = "Accedi al server prima di salvare.") }
            return
        }
        _state.update { it.copy(plannerSaving = true, plannerError = null, plannerNotice = null) }
        viewModelScope.launch {
            try {
                val payload = if (kind == "event") {
                    client.saveEvent(base, null, cleanTitle, cleanWhen, description)
                } else {
                    client.saveTask(base, null, cleanTitle, cleanWhen, false, description)
                }
                _state.update {
                    it.copy(
                        plannerEvents = payload.events,
                        plannerTasks = payload.tasks,
                        plannerSaving = false,
                        plannerNotice = if (kind == "event") "Evento salvato." else "Attività salvata.",
                    )
                }
            } catch (expired: SessionExpired) {
                expireSession()
            } catch (error: Exception) {
                _state.update {
                    it.copy(
                        plannerSaving = false,
                        plannerError = error.message ?: "Salvataggio non riuscito.",
                    )
                }
            }
        }
    }

    /** Spunta o toglie la spunta a un'attività. */
    fun togglePlannerTask(item: PlannerItem) {
        val base = prefs.baseUrl.ifBlank { _state.value.baseUrl }
        if (base.isBlank() || _state.value.plannerSaving) return
        _state.update { it.copy(plannerSaving = true, plannerError = null) }
        viewModelScope.launch {
            try {
                val payload = client.saveTask(
                    base,
                    item.id,
                    item.title,
                    item.dueDate,
                    !item.completed,
                    item.description,
                )
                _state.update {
                    it.copy(
                        plannerEvents = payload.events,
                        plannerTasks = payload.tasks,
                        plannerSaving = false,
                    )
                }
            } catch (expired: SessionExpired) {
                expireSession()
            } catch (error: Exception) {
                _state.update {
                    it.copy(plannerSaving = false, plannerError = error.message ?: "Attività non aggiornata.")
                }
            }
        }
    }

    fun deletePlannerItem(item: PlannerItem) {
        val base = prefs.baseUrl.ifBlank { _state.value.baseUrl }
        if (base.isBlank() || _state.value.plannerSaving) return
        _state.update { it.copy(plannerSaving = true, plannerError = null, plannerNotice = null) }
        viewModelScope.launch {
            try {
                val payload = client.deletePlannerItem(base, item)
                _state.update {
                    it.copy(
                        plannerEvents = payload.events,
                        plannerTasks = payload.tasks,
                        plannerSaving = false,
                        plannerNotice = "Elemento eliminato.",
                    )
                }
            } catch (expired: SessionExpired) {
                expireSession()
            } catch (error: Exception) {
                _state.update {
                    it.copy(plannerSaving = false, plannerError = error.message ?: "Elemento non eliminato.")
                }
            }
        }
    }

    /** Legge provider, modello e provider configurati dal server. */
    fun loadProviderSettings() {
        val base = prefs.baseUrl.ifBlank { _state.value.baseUrl }
        val current = _state.value
        if (!current.loggedIn || base.isBlank() || current.providerLoading) return
        _state.update { it.copy(providerLoading = true, providerError = null) }
        viewModelScope.launch {
            try {
                val settings = client.providerSettings(base)
                _state.update {
                    it.copy(
                        provider = settings.provider,
                        providerModel = settings.model,
                        providerBaseUrl = settings.baseUrl,
                        providerConfigured = settings.configured,
                        providerConfiguredProviders = settings.configuredProviders,
                        providerModels = settings.models,
                        providerLoading = false,
                        providerError = null,
                    )
                }
            } catch (expired: SessionExpired) {
                expireSession()
            } catch (error: Exception) {
                _state.update {
                    it.copy(
                        providerLoading = false,
                        providerError = error.message ?: "Configurazione non disponibile.",
                    )
                }
            }
        }
    }

    /** Salva la connessione AI: provider, modello, indirizzo e chiave (se scritta). */
    fun saveProvider(provider: String, model: String, apiUrl: String, apiKey: String) {
        val current = _state.value
        if (current.providerSaving) return
        val problem = providerFormProblem(provider, model, apiKey, current.providerConfiguredProviders)
        if (problem != null) {
            _state.update { it.copy(providerError = problem, providerNotice = null) }
            return
        }
        val base = prefs.baseUrl.ifBlank { current.baseUrl }
        if (base.isBlank()) {
            _state.update { it.copy(providerError = "Accedi al server prima di salvare.") }
            return
        }
        _state.update {
            it.copy(
                providerSaving = true,
                providerError = null,
                providerNotice = null,
                providerCheck = null,
                providerCheckedModels = emptyList(),
            )
        }
        viewModelScope.launch {
            try {
                val saved = client.saveProvider(base, provider, model, apiUrl, apiKey)
                _state.update {
                    it.copy(
                        providerSaving = false,
                        provider = saved.provider,
                        providerModel = saved.model,
                        providerBaseUrl = saved.baseUrl,
                        providerConfigured = saved.configured,
                        providerConfiguredProviders = saved.configuredProviders,
                        providerModels = saved.models,
                        providerNotice = "Connessione salvata: NOKK usa ${Providers.label(saved.provider)} · ${saved.model}.",
                        providerError = null,
                    )
                }
            } catch (expired: SessionExpired) {
                expireSession()
            } catch (error: Exception) {
                _state.update {
                    it.copy(
                        providerSaving = false,
                        providerError = error.message ?: "Configurazione non salvata.",
                    )
                }
            }
        }
    }

    /** Verifica la connessione e scarica l'elenco modelli del provider. */
    fun checkProvider(provider: String, model: String, apiUrl: String) {
        val current = _state.value
        if (current.providerChecking) return
        val base = prefs.baseUrl.ifBlank { current.baseUrl }
        if (base.isBlank()) {
            _state.update { it.copy(providerError = "Accedi al server prima di verificare.") }
            return
        }
        _state.update {
            it.copy(
                providerChecking = true,
                providerError = null,
                providerNotice = null,
                providerCheck = null,
                providerCheckedModels = emptyList(),
            )
        }
        viewModelScope.launch {
            try {
                val result = client.testProvider(base, provider, model, apiUrl)
                _state.update {
                    it.copy(
                        providerChecking = false,
                        providerCheck = result.message,
                        providerCheckedModels = result.models,
                    )
                }
            } catch (expired: SessionExpired) {
                expireSession()
            } catch (error: Exception) {
                _state.update {
                    it.copy(
                        providerChecking = false,
                        providerError = error.message ?: "Verifica non riuscita.",
                    )
                }
            }
        }
    }

    fun setBotSection(section: Int) {
        _state.update { it.copy(botSection = section.coerceIn(0, 1)) }
        if (section == 1) refreshPipelines()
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
        _state.update { it.copy(draft = text, tab = TAB_CHAT, focusComposer = true) }
    }

    fun logout() {
        prefs.clearSession()
        val fresh = newConversation()
        commitConversations(listOf(fresh), fresh.id)
        _state.update {
            it.copy(
                loggedIn = false,
                permissions = emptySet(),
                bots = emptyList(),
                botTemplates = emptyList(),
                selectedBot = null,
                showBotForm = false,
                editingBot = null,
                botNotice = null,
                pipelines = emptyList(),
                pipelinesError = null,
                pipelineNotice = null,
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
                val payload = client.botsPayload(base)
                cacheBots(payload.bots)
                _state.update { current ->
                    val selected = current.selectedBot?.let { bot ->
                        payload.bots.firstOrNull { it.id == bot.id }
                    }
                    current.copy(
                        bots = payload.bots,
                        botTemplates = payload.templates,
                        botsError = null,
                        selectedBot = selected ?: current.selectedBot,
                    )
                }
                refreshWidgets()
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
        _state.update { it.copy(selectedBot = bot, tab = TAB_CHAT, botNotice = null) }
    }

    fun openBotForm(bot: Bot? = null) {
        _state.update {
            it.copy(
                tab = TAB_BOTS,
                botSection = 0,
                showBotForm = true,
                editingBot = bot,
                botsError = null,
                botNotice = null,
            )
        }
    }

    fun closeBotForm() {
        _state.update { it.copy(showBotForm = false, editingBot = null, botSaving = false) }
    }

    fun dismissBotNotice() {
        _state.update { it.copy(botNotice = null, pipelineNotice = null) }
    }

    /** Crea o aggiorna un bot sul server con tutti i campi del pannello web. */
    fun saveBot(draft: Bot) {
        val cleanName = draft.name.trim()
        val current = _state.value
        if (current.botSaving) return
        if (cleanName.isEmpty()) {
            _state.update { it.copy(botsError = "Dai un nome al bot.") }
            return
        }
        if (draft.scheduleEnabled && draft.schedulePrompt.isBlank()) {
            _state.update {
                it.copy(botsError = "Scrivi cosa deve fare il bot quando parte da solo.")
            }
            return
        }
        if (!current.loggedIn) {
            _state.update { it.copy(botsError = "Accedi al server per salvare un bot.") }
            return
        }
        _state.update { it.copy(botSaving = true, botsError = null) }
        val editing = current.editingBot != null
        viewModelScope.launch {
            try {
                val payload = client.saveBot(prefs.baseUrl, draft.copy(name = cleanName))
                cacheBots(payload.bots)
                val saved = payload.bots.firstOrNull { it.name == cleanName }
                _state.update {
                    it.copy(
                        botSaving = false,
                        bots = payload.bots,
                        botTemplates = payload.templates,
                        showBotForm = false,
                        editingBot = null,
                        botsError = null,
                        botNotice = (if (editing) "Bot aggiornato: ${saved?.name ?: cleanName}"
                        else "Bot creato: ${saved?.name ?: cleanName}"),
                    )
                }
                if (saved != null && !editing) selectQuietly(saved)
                refreshWidgets()
            } catch (expired: SessionExpired) {
                expireSession()
            } catch (error: Exception) {
                _state.update {
                    it.copy(
                        botSaving = false,
                        botsError = error.message ?: "Non sono riuscito a salvare il bot.",
                    )
                }
            }
        }
    }

    fun deleteBot(bot: Bot) {
        if (_state.value.botSaving) return
        _state.update { it.copy(botSaving = true, botsError = null) }
        viewModelScope.launch {
            try {
                val payload = client.deleteBot(prefs.baseUrl, bot.id)
                cacheBots(payload.bots)
                _state.update { current ->
                    val selected = current.selectedBot?.takeIf { it.id != bot.id }
                    current.copy(
                        bots = payload.bots,
                        botTemplates = payload.templates,
                        botSaving = false,
                        showBotForm = false,
                        editingBot = null,
                        selectedBot = selected,
                        botNotice = "Bot eliminato: ${bot.name}",
                    )
                }
                if (_state.value.selectedBot == null) {
                    prefs.selectedBotId = ""
                    prefs.selectedBotName = ""
                }
                refreshWidgets()
            } catch (expired: SessionExpired) {
                expireSession()
            } catch (error: Exception) {
                _state.update {
                    it.copy(
                        botSaving = false,
                        botsError = error.message ?: "Non sono riuscito a eliminare il bot.",
                    )
                }
            }
        }
    }

    fun duplicateBot(bot: Bot) {
        val copy = bot.copy(
            id = "",
            name = "${bot.name.take(52)} (copia)",
            runs = emptyList(),
        )
        saveBot(copy)
    }

    fun runBot(bot: Bot) {
        if (!_state.value.loggedIn) return
        viewModelScope.launch {
            try {
                val payload = client.runBot(prefs.baseUrl, bot.id)
                cacheBots(payload.bots)
                _state.update {
                    it.copy(bots = payload.bots, botNotice = "Avviato ${bot.name}: il risultato arriva tra poco.")
                }
                refreshWidgets()
            } catch (expired: SessionExpired) {
                expireSession()
            } catch (error: Exception) {
                _state.update { it.copy(botsError = error.message ?: "Non sono riuscito ad avviare il bot.") }
            }
        }
    }

    /** Abilita il browser Playwright per i bot, come dal pannello web. */
    fun enableBrowserForBots() {
        viewModelScope.launch {
            try {
                val message = client.addPlaywrightMcp(prefs.baseUrl)
                _state.update { it.copy(botNotice = message, botsError = null) }
            } catch (expired: SessionExpired) {
                expireSession()
            } catch (error: Exception) {
                _state.update {
                    it.copy(botsError = error.message ?: "Browser non aggiunto.")
                }
            }
        }
    }

    /** JSON del bot da condividere con un'altra persona. */
    fun exportBot(bot: Bot): String = client.botExport(bot)

    fun refreshPipelines() {
        val base = prefs.baseUrl.ifBlank { _state.value.baseUrl }
        if (!_state.value.loggedIn || base.isBlank()) return
        viewModelScope.launch {
            try {
                val pipelines = client.pipelines(base)
                cachePipeline(pipelines)
                _state.update {
                    it.copy(pipelines = pipelines, pipelinesError = null)
                }
                refreshWidgets()
            } catch (expired: SessionExpired) {
                expireSession()
            } catch (error: Exception) {
                _state.update {
                    it.copy(pipelinesError = error.message ?: "Pipeline non disponibili.")
                }
            }
        }
    }

    fun createPipeline(
        topic: String,
        ideaBot: String,
        buildBot: String,
        reviewBot: String,
        allowTerminal: Boolean,
    ) {
        if (topic.isBlank()) {
            _state.update { it.copy(pipelinesError = "Scrivi su cosa deve lavorare la pipeline.") }
            return
        }
        if (_state.value.pipelineSaving) return
        _state.update { it.copy(pipelineSaving = true, pipelinesError = null) }
        viewModelScope.launch {
            try {
                val pipelines = client.createPipeline(
                    prefs.baseUrl, topic, ideaBot, buildBot, reviewBot, allowTerminal,
                )
                cachePipeline(pipelines)
                _state.update {
                    it.copy(
                        pipelines = pipelines,
                        pipelineSaving = false,
                        pipelinesError = null,
                        pipelineNotice = "Pipeline avviata: le idee arrivano tra poco.",
                    )
                }
                refreshWidgets()
            } catch (expired: SessionExpired) {
                expireSession()
            } catch (error: Exception) {
                _state.update {
                    it.copy(
                        pipelineSaving = false,
                        pipelinesError = error.message ?: "Non sono riuscito ad avviare la pipeline.",
                    )
                }
            }
        }
    }

    fun chooseIdea(pipeline: Pipeline, number: Int) {
        viewModelScope.launch {
            try {
                val pipelines = client.chooseIdea(prefs.baseUrl, pipeline.id, number)
                cachePipeline(pipelines)
                _state.update {
                    it.copy(
                        pipelines = pipelines,
                        pipelinesError = null,
                        pipelineNotice = "Idea $number scelta: lo sviluppo è in corso.",
                    )
                }
                refreshWidgets()
            } catch (expired: SessionExpired) {
                expireSession()
            } catch (error: Exception) {
                _state.update { it.copy(pipelinesError = error.message ?: "Scelta non registrata.") }
            }
        }
    }

    fun deletePipeline(pipeline: Pipeline) {
        viewModelScope.launch {
            try {
                val pipelines = client.deletePipeline(prefs.baseUrl, pipeline.id)
                cachePipeline(pipelines)
                _state.update {
                    it.copy(
                        pipelines = pipelines,
                        pipelinesError = null,
                        pipelineNotice = "Pipeline eliminata.",
                    )
                }
                refreshWidgets()
            } catch (expired: SessionExpired) {
                expireSession()
            } catch (error: Exception) {
                _state.update { it.copy(pipelinesError = error.message ?: "Pipeline non eliminata.") }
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
        val chatId = current.activeChatId
        val history = current.messages + ChatMessage("user", message)
        val title = current.activeConversation?.let { conversation ->
            if (conversation.messages.isEmpty()) {
                message.lineSequence().first().take(40).ifBlank { "Nuova chat" }
            } else {
                conversation.title
            }
        } ?: "Nuova chat"
        val withUser = current.conversations.map { conversation ->
            if (conversation.id == chatId) {
                conversation.copy(
                    messages = history,
                    title = title,
                    updatedAt = System.currentTimeMillis(),
                )
            } else {
                conversation
            }
        }
        persistConversations(withUser, chatId)
        _state.update {
            it.copy(conversations = withUser, draft = "", sending = true, streaming = "", error = null)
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
                    _state.update { state ->
                        val updated = state.conversations.map { conversation ->
                            if (conversation.id == chatId) {
                                conversation.copy(
                                    messages = conversation.messages + ChatMessage("assistant", reply),
                                    updatedAt = System.currentTimeMillis(),
                                )
                            } else {
                                conversation
                            }
                        }
                        persistConversations(updated, state.activeChatId)
                        state.copy(conversations = updated, sending = false, streaming = "")
                    }
                    refreshWidgets()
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

    private fun selectQuietly(bot: Bot) {
        prefs.selectedBotId = bot.id
        prefs.selectedBotName = bot.name
        _state.update { it.copy(selectedBot = bot) }
    }

    private fun cacheBots(bots: List<Bot>) {
        prefs.botsSummary = bots
            .take(5)
            .joinToString("\n") { "${it.emoji}|${it.name}" }
    }

    private fun cachePipeline(pipelines: List<Pipeline>) {
        val latest = pipelines.lastOrNull()
        prefs.pipelineSummary = latest?.let { "${it.topic}|${it.status}" }.orEmpty()
    }

    private fun refreshWidgets() {
        viewModelScope.launch {
            runCatching { QuickChatWidget().updateAll(application) }
            runCatching { BotsWidget().updateAll(application) }
            runCatching { PipelineWidget().updateAll(application) }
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

    companion object {
        const val TAB_CHAT = 0
        const val TAB_PLAN = 1
        const val TAB_BOTS = 2
        const val TAB_SETTINGS = 3

        /** Un controllo automatico al giorno è sufficiente. */
        private const val DAY_MILLIS = 24L * 60 * 60 * 1000
    }
}
