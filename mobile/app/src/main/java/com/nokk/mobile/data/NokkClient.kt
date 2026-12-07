package com.nokk.mobile.data

import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.delay
import kotlinx.coroutines.withContext
import okhttp3.Cookie
import okhttp3.CookieJar
import okhttp3.HttpUrl
import okhttp3.MediaType.Companion.toMediaType
import okhttp3.OkHttpClient
import okhttp3.Request
import okhttp3.RequestBody.Companion.toRequestBody
import org.json.JSONArray
import org.json.JSONObject
import java.util.concurrent.TimeUnit

data class ChatMessage(val role: String, val content: String)

/** Una conversazione dell'app: più chat separate, ognuna con la sua cronologia. */
data class Conversation(
    val id: String,
    val title: String = "Nuova chat",
    val messages: List<ChatMessage> = emptyList(),
    val updatedAt: Long = 0L,
)

/** Voce del piano personale: un'attività o un evento di calendario. */
data class PlannerItem(
    val id: String,
    val title: String,
    val kind: String,
    val startsAt: String = "",
    val dueDate: String = "",
    val completed: Boolean = false,
    val description: String = "",
) {
    val isEvent: Boolean get() = kind == "event"
}

data class PlannerPayload(
    val events: List<PlannerItem> = emptyList(),
    val tasks: List<PlannerItem> = emptyList(),
) {
    val all: List<PlannerItem> get() = events + tasks
}

data class SessionInfo(
    val username: String = "",
    val role: String = "",
    val permissions: Set<String> = emptySet(),
    val knownPermissions: Set<String> = emptySet(),
)

data class BotRun(
    val at: String = "",
    val status: String = "",
    val text: String = "",
)

data class Bot(
    val id: String,
    val name: String,
    val emoji: String,
    val role: String,
    val terminal: Boolean = false,
    val appTools: Boolean = true,
    val scheduleEnabled: Boolean = false,
    val scheduleTime: String = "08:00",
    val scheduleDays: List<Int> = emptyList(),
    val schedulePrompt: String = "",
    val memory: List<String> = emptyList(),
    val webhook: String = "",
    val runs: List<BotRun> = emptyList(),
) {
    val lastRun: BotRun? get() = runs.lastOrNull()
}

data class BotTemplate(
    val name: String,
    val emoji: String,
    val role: String,
    val terminal: Boolean = false,
    val appTools: Boolean = true,
    val schedulePrompt: String = "",
)

data class BotsPayload(
    val bots: List<Bot> = emptyList(),
    val templates: List<BotTemplate> = emptyList(),
)

data class Pipeline(
    val id: String,
    val topic: String,
    val status: String,
    val names: Map<String, String> = emptyMap(),
    val stages: Map<String, String> = emptyMap(),
    val choice: String = "",
    val report: String = "",
    val error: String = "",
    val updatedAt: String = "",
    val allowTerminal: Boolean = false,
) {
    /** Le idee numerate proposte dal primo bot. */
    val ideas: List<Pair<Int, String>>
        get() = stages["ideas"].orEmpty()
            .lineSequence()
            .mapNotNull { line ->
                val match = Regex("^\\s*(\\d{1,2})[.)]\\s+(.+)$").find(line)
                val number = match?.groupValues?.get(1)?.toIntOrNull()
                val text = match?.groupValues?.get(2)?.trim()
                if (number != null && !text.isNullOrBlank()) number to text else null
            }
            .toList()

    val isChoosing: Boolean get() = status == "choosing"
    val isDone: Boolean get() = status == "done"
}

data class ChatOutcome(val reply: String = "", val error: String? = null)

class SessionExpired : Exception("Sessione scaduta")

/** Accetta "192.168.1.10:8000" e restituisce un URL completo. */
fun normaliseBaseUrl(raw: String): String {
    var value = raw.trim()
    if (value.isEmpty()) return ""
    val lower = value.lowercase()
    if (!lower.startsWith("http://") && !lower.startsWith("https://")) {
        value = "http://$value"
    }
    return value.trimEnd('/')
}

/**
 * Client delle API di NOKK: login con cookie, bot completi, pipeline e chat
 * con interrogazione del job, così il testo compare mentre arriva.
 */
class NokkClient(private val prefs: NokkPrefs) {
    private val jsonType = "application/json; charset=utf-8".toMediaType()

    private val http = OkHttpClient.Builder()
        .cookieJar(object : CookieJar {
            override fun saveFromResponse(url: HttpUrl, cookies: List<Cookie>) {
                cookies.lastOrNull()?.let { prefs.cookie = it.toString() }
            }

            override fun loadForRequest(url: HttpUrl): List<Cookie> {
                val raw = prefs.cookie ?: return emptyList()
                return Cookie.parse(url, raw)?.let { listOf(it) } ?: emptyList()
            }
        })
        .connectTimeout(15, TimeUnit.SECONDS)
        .readTimeout(90, TimeUnit.SECONDS)
        .build()

    private suspend fun call(request: Request): Pair<Int, JSONObject> =
        withContext(Dispatchers.IO) {
            http.newCall(request).execute().use { response ->
                val text = response.body?.string().orEmpty()
                val payload = if (text.isBlank()) {
                    JSONObject()
                } else {
                    runCatching { JSONObject(text) }
                        .getOrElse { JSONObject().put("raw", text) }
                }
                response.code to payload
            }
        }

    suspend fun login(baseUrl: String, username: String, password: String): String? {
        val base = normaliseBaseUrl(baseUrl)
        if (base.isEmpty()) return "Inserisci l'indirizzo del server NOKK."
        prefs.clearSession()
        val body = JSONObject()
            .put("username", username.trim())
            .put("password", password)
            .toString()
        val request = Request.Builder()
            .url("$base/api/login")
            .header("Accept", "application/json")
            .post(body.toRequestBody(jsonType))
            .build()
        val result = runCatching { call(request) }.getOrElse {
            return "Server non raggiungibile: controlla l'indirizzo e la rete."
        }
        val (code, payload) = result
        if (code in 200..299) {
            prefs.baseUrl = base
            prefs.username = username.trim()
            return null
        }
        if (code == 404) return "Questo indirizzo non sembra NOKK."
        return payload.optString("error").ifBlank { "Accesso non riuscito (codice $code)." }
    }

    suspend fun botsPayload(baseUrl: String): BotsPayload {
        val request = Request.Builder()
            .url("${normaliseBaseUrl(baseUrl)}/api/bots")
            .header("Accept", "application/json")
            .build()
        return readBotsPayload(request, "Bot non disponibili")
    }

    suspend fun bots(baseUrl: String): List<Bot> = botsPayload(baseUrl).bots

    /** Crea o aggiorna un bot sul server e restituisce l'elenco aggiornato. */
    suspend fun saveBot(baseUrl: String, bot: Bot): BotsPayload {
        val request = postBots(baseUrl, JSONObject().put("action", "save").put("bot", botJson(bot)))
        return readBotsPayload(request, "Bot non salvato")
    }

    suspend fun deleteBot(baseUrl: String, botId: String): BotsPayload {
        val request = postBots(baseUrl, JSONObject().put("action", "delete").put("id", botId))
        return readBotsPayload(request, "Bot non eliminato")
    }

    suspend fun runBot(baseUrl: String, botId: String): BotsPayload {
        val request = postBots(baseUrl, JSONObject().put("action", "run").put("id", botId))
        return readBotsPayload(request, "Bot non avviato")
    }

    private fun botJson(bot: Bot): JSONObject {
        val days = JSONArray()
        bot.scheduleDays.forEach { days.put(it) }
        val memory = JSONArray()
        bot.memory.forEach { memory.put(it) }
        val json = JSONObject()
            .put("name", bot.name.trim())
            .put("emoji", bot.emoji.trim().ifBlank { "🤖" })
            .put("role", bot.role.trim())
            .put("tools", JSONObject().put("terminal", bot.terminal).put("app_tools", bot.appTools))
            .put(
                "schedule",
                JSONObject()
                    .put("enabled", bot.scheduleEnabled)
                    .put("time", bot.scheduleTime.ifBlank { "08:00" })
                    .put("days", days)
                    .put("prompt", bot.schedulePrompt),
            )
            .put("memory", memory)
            .put("notify_webhook", bot.webhook.trim())
        if (bot.id.isNotBlank()) json.put("id", bot.id)
        return json
    }

    private fun postBots(baseUrl: String, body: JSONObject): Request =
        Request.Builder()
            .url("${normaliseBaseUrl(baseUrl)}/api/bots")
            .header("Accept", "application/json")
            .post(body.toString().toRequestBody(jsonType))
            .build()

    private suspend fun readBotsPayload(
        request: Request,
        fallback: String,
    ): BotsPayload {
        val (code, payload) = call(request)
        if (code == 401) throw SessionExpired()
        if (code !in 200..299) {
            throw IllegalStateException(
                payload.optString("error").ifBlank { "$fallback (codice $code)." },
            )
        }
        return BotsPayload(
            bots = readBots(payload.optJSONArray("bots")),
            templates = readTemplates(payload.optJSONArray("templates")),
        )
    }

    private fun readBots(array: JSONArray?): List<Bot> {
        val items = array ?: return emptyList()
        return buildList {
            for (index in 0 until items.length()) {
                val item = items.optJSONObject(index) ?: continue
                val id = item.optString("id")
                if (id.isEmpty()) continue
                val tools = item.optJSONObject("tools") ?: JSONObject()
                val schedule = item.optJSONObject("schedule") ?: JSONObject()
                val days = mutableListOf<Int>()
                schedule.optJSONArray("days")?.let { array ->
                    for (position in 0 until array.length()) {
                        days.add(array.optInt(position))
                    }
                }
                val memory = mutableListOf<String>()
                item.optJSONArray("memory")?.let { array ->
                    for (position in 0 until array.length()) {
                        array.optString(position).takeIf { it.isNotBlank() }?.let(memory::add)
                    }
                }
                val runs = mutableListOf<BotRun>()
                item.optJSONArray("runs")?.let { array ->
                    for (position in 0 until array.length()) {
                        val run = array.optJSONObject(position) ?: continue
                        runs.add(
                            BotRun(
                                at = run.optString("at"),
                                status = run.optString("status"),
                                text = run.optString("text"),
                            ),
                        )
                    }
                }
                add(
                    Bot(
                        id = id,
                        name = item.optString("name", "Bot"),
                        emoji = item.optString("emoji", "🤖"),
                        role = item.optString("role"),
                        terminal = tools.optBoolean("terminal", false),
                        appTools = tools.optBoolean("app_tools", true),
                        scheduleEnabled = schedule.optBoolean("enabled", false),
                        scheduleTime = schedule.optString("time", "08:00"),
                        scheduleDays = days,
                        schedulePrompt = schedule.optString("prompt"),
                        memory = memory,
                        webhook = item.optString("notify_webhook"),
                        runs = runs,
                    ),
                )
            }
        }
    }

    private fun readTemplates(array: JSONArray?): List<BotTemplate> {
        val items = array ?: return emptyList()
        return buildList {
            for (index in 0 until items.length()) {
                val item = items.optJSONObject(index) ?: continue
                val name = item.optString("name")
                if (name.isEmpty()) continue
                val tools = item.optJSONObject("tools") ?: JSONObject()
                add(
                    BotTemplate(
                        name = name,
                        emoji = item.optString("emoji", "🤖"),
                        role = item.optString("role"),
                        terminal = tools.optBoolean("terminal", false),
                        appTools = tools.optBoolean("app_tools", true),
                        schedulePrompt = item.optString("schedule_prompt"),
                    ),
                )
            }
        }
    }

    /** JSON condivisibile di un bot, senza id e cronologia. */
    fun botExport(bot: Bot): String {
        val json = botJson(bot.copy(id = ""))
        json.remove("id")
        return json.toString(2)
    }

    /** Ruolo e permessi dell'utente collegato, per mostrare solo ciò che può usare. */
    suspend fun session(baseUrl: String): SessionInfo {
        val request = Request.Builder()
            .url("${normaliseBaseUrl(baseUrl)}/api/session")
            .header("Accept", "application/json")
            .build()
        val (code, payload) = call(request)
        if (code == 401) throw SessionExpired()
        if (code !in 200..299) {
            throw IllegalStateException(
                payload.optString("error").ifBlank { "Sessione non disponibile (codice $code)." },
            )
        }
        val permissions = mutableSetOf<String>()
        payload.optJSONArray("permissions")?.let { array ->
            for (index in 0 until array.length()) {
                val key = array.optString(index)
                if (key.isNotEmpty()) permissions.add(key)
            }
        }
        val known = mutableSetOf<String>()
        payload.optJSONArray("permission_catalog")?.let { array ->
            for (index in 0 until array.length()) {
                val key = array.optJSONObject(index)?.optString("key").orEmpty()
                if (key.isNotEmpty()) known.add(key)
            }
        }
        return SessionInfo(
            username = payload.optJSONObject("user")?.optString("username").orEmpty(),
            role = payload.optString("role"),
            permissions = permissions,
            knownPermissions = known,
        )
    }

    suspend fun planner(baseUrl: String): PlannerPayload {
        val request = Request.Builder()
            .url("${normaliseBaseUrl(baseUrl)}/api/planner")
            .header("Accept", "application/json")
            .build()
        return readPlanner(request, "Piano non disponibile")
    }

    suspend fun saveTask(
        baseUrl: String,
        id: String?,
        title: String,
        dueDate: String,
        completed: Boolean = false,
        description: String = "",
    ): PlannerPayload {
        val body = JSONObject()
            .put("action", "save")
            .put("kind", "task")
            .put("title", title.trim())
            .put("due_date", dueDate.trim())
            .put("completed", completed)
        if (description.isNotBlank()) body.put("description", description.trim())
        if (!id.isNullOrBlank()) body.put("id", id)
        return postPlanner(baseUrl, body, "Attività non salvata")
    }

    suspend fun saveEvent(
        baseUrl: String,
        id: String?,
        title: String,
        startsAt: String,
        description: String = "",
    ): PlannerPayload {
        val body = JSONObject()
            .put("action", "save")
            .put("kind", "event")
            .put("title", title.trim())
            .put("starts_at", startsAt.trim())
        if (description.isNotBlank()) body.put("description", description.trim())
        if (!id.isNullOrBlank()) body.put("id", id)
        return postPlanner(baseUrl, body, "Evento non salvato")
    }

    suspend fun deletePlannerItem(
        baseUrl: String,
        item: PlannerItem,
    ): PlannerPayload = postPlanner(
        baseUrl,
        JSONObject().put("action", "delete").put("kind", item.kind).put("id", item.id),
        "Elemento non eliminato",
    )

    private suspend fun postPlanner(
        baseUrl: String,
        body: JSONObject,
        fallback: String,
    ): PlannerPayload {
        val request = Request.Builder()
            .url("${normaliseBaseUrl(baseUrl)}/api/planner")
            .header("Accept", "application/json")
            .post(body.toString().toRequestBody(jsonType))
            .build()
        return readPlanner(request, fallback)
    }

    private suspend fun readPlanner(request: Request, fallback: String): PlannerPayload {
        val (code, payload) = call(request)
        if (code == 401) throw SessionExpired()
        if (code !in 200..299) {
            throw IllegalStateException(
                payload.optString("error").ifBlank { "$fallback (codice $code)." },
            )
        }
        return PlannerPayload(
            events = readPlannerItems(payload.optJSONArray("events"), "event"),
            tasks = readPlannerItems(payload.optJSONArray("tasks"), "task"),
        )
    }

    private fun readPlannerItems(array: JSONArray?, kind: String): List<PlannerItem> {
        val items = array ?: return emptyList()
        return buildList {
            for (index in 0 until items.length()) {
                val item = items.optJSONObject(index) ?: continue
                val id = item.optString("id")
                val title = item.optString("title")
                if (id.isEmpty() || title.isEmpty()) continue
                add(
                    PlannerItem(
                        id = id,
                        title = title,
                        kind = kind,
                        startsAt = item.optString("starts_at"),
                        dueDate = item.optString("due_date"),
                        completed = item.optBoolean("completed", false),
                        description = item.optString("description"),
                    ),
                )
            }
        }
    }

    /** Aggiunge il server MCP Playwright, come il pannello web. */
    suspend fun addPlaywrightMcp(baseUrl: String): String {
        val args = JSONArray().put("-y").put("@playwright/mcp@latest")
        val body = JSONObject()
            .put("action", "add")
            .put("name", "playwright")
            .put("command", "npx")
            .put("args", args)
            .put("enabled", true)
        val request = Request.Builder()
            .url("${normaliseBaseUrl(baseUrl)}/api/mcp")
            .header("Accept", "application/json")
            .post(body.toString().toRequestBody(jsonType))
            .build()
        val (code, payload) = call(request)
        if (code == 401) throw SessionExpired()
        if (code !in 200..299) {
            throw IllegalStateException(
                payload.optString("error").ifBlank { "Browser non aggiunto (codice $code)." },
            )
        }
        return payload.optString("message").ifBlank {
            "Browser aggiunto: i bot lo useranno dalla prossima richiesta."
        }
    }

    /** Provider, modello e provider già configurati; le chiavi restano sul server. */
    suspend fun providerSettings(baseUrl: String): ProviderSettings {
        val request = Request.Builder()
            .url("${normaliseBaseUrl(baseUrl)}/api/config")
            .header("Accept", "application/json")
            .build()
        val (code, payload) = call(request)
        if (code == 401) throw SessionExpired()
        if (code !in 200..299) {
            throw IllegalStateException(
                payload.optString("error").ifBlank { "Configurazione non disponibile (codice $code)." },
            )
        }
        val providers = mutableSetOf<String>()
        payload.optJSONArray("configured_providers")?.let { array ->
            for (index in 0 until array.length()) {
                val id = array.optString(index)
                if (id.isNotEmpty()) providers.add(id)
            }
        }
        val models = mutableMapOf<String, String>()
        payload.optJSONObject("models")?.let { objectJson ->
            for (key in objectJson.keys()) models[key] = objectJson.optString(key)
        }
        return ProviderSettings(
            provider = payload.optString("provider"),
            model = payload.optString("model"),
            baseUrl = payload.optString("base_url"),
            configured = payload.optBoolean("configured", false),
            configuredProviders = providers,
            models = models,
        )
    }

    /**
     * Salva provider, modello, indirizzo e (se scritta) la chiave API. Il server
     * conserva il resto della configurazione: si inviano solo questi campi.
     */
    suspend fun saveProvider(
        baseUrl: String,
        provider: String,
        model: String,
        apiUrl: String,
        apiKey: String,
    ): ProviderSettings {
        val body = JSONObject()
            .put("provider", provider)
            .put("model", model.trim())
            .put("base_url", apiUrl.trim())
        if (apiKey.isNotBlank()) body.put("api_key", apiKey.trim())
        val request = Request.Builder()
            .url("${normaliseBaseUrl(baseUrl)}/api/config")
            .header("Accept", "application/json")
            .post(body.toString().toRequestBody(jsonType))
            .build()
        val (code, payload) = call(request)
        if (code == 401) throw SessionExpired()
        if (code !in 200..299) {
            throw IllegalStateException(
                payload.optString("error").ifBlank { "Configurazione non salvata (codice $code)." },
            )
        }
        return providerSettings(baseUrl)
    }

    /** Verifica chiave e indirizzo leggendo l'elenco modelli, senza usare token. */
    suspend fun testProvider(
        baseUrl: String,
        provider: String,
        model: String,
        apiUrl: String,
    ): ProviderCheck {
        val body = JSONObject()
            .put("provider", provider)
            .put("model", model.trim())
            .put("base_url", apiUrl.trim())
        val request = Request.Builder()
            .url("${normaliseBaseUrl(baseUrl)}/api/provider-test")
            .header("Accept", "application/json")
            .post(body.toString().toRequestBody(jsonType))
            .build()
        val (code, payload) = call(request)
        if (code == 401) throw SessionExpired()
        if (code !in 200..299) {
            throw IllegalStateException(
                payload.optString("error").ifBlank { "Verifica non riuscita (codice $code)." },
            )
        }
        val models = mutableListOf<String>()
        payload.optJSONArray("models")?.let { array ->
            for (index in 0 until array.length()) {
                val name = array.optString(index)
                if (name.isNotEmpty()) models.add(name)
            }
        }
        return ProviderCheck(
            message = payload.optString("message").ifBlank { "Connessione riuscita." },
            models = models,
        )
    }

    suspend fun pipelines(baseUrl: String): List<Pipeline> {
        val request = Request.Builder()
            .url("${normaliseBaseUrl(baseUrl)}/api/bot-pipelines")
            .header("Accept", "application/json")
            .build()
        val (code, payload) = call(request)
        if (code == 401) throw SessionExpired()
        if (code !in 200..299) {
            throw IllegalStateException(
                payload.optString("error").ifBlank { "Pipeline non disponibili (codice $code)." },
            )
        }
        return readPipelines(payload.optJSONArray("pipelines"))
    }

    suspend fun createPipeline(
        baseUrl: String,
        topic: String,
        ideaBot: String,
        buildBot: String,
        reviewBot: String,
        allowTerminal: Boolean,
    ): List<Pipeline> = pipelineAction(
        baseUrl,
        JSONObject()
            .put("action", "create")
            .put("topic", topic.trim())
            .put("idea_bot", ideaBot)
            .put("build_bot", buildBot)
            .put("review_bot", reviewBot)
            .put("allow_terminal", allowTerminal),
        "Pipeline non avviata",
    )

    suspend fun chooseIdea(baseUrl: String, pipelineId: String, choice: Int): List<Pipeline> =
        pipelineAction(
            baseUrl,
            JSONObject().put("action", "choose").put("id", pipelineId).put("choice", choice.toString()),
            "Scelta non registrata",
        )

    suspend fun deletePipeline(baseUrl: String, pipelineId: String): List<Pipeline> =
        pipelineAction(
            baseUrl,
            JSONObject().put("action", "delete").put("id", pipelineId),
            "Pipeline non eliminata",
        )

    private suspend fun pipelineAction(
        baseUrl: String,
        body: JSONObject,
        fallback: String,
    ): List<Pipeline> {
        val request = Request.Builder()
            .url("${normaliseBaseUrl(baseUrl)}/api/bot-pipelines")
            .header("Accept", "application/json")
            .post(body.toString().toRequestBody(jsonType))
            .build()
        val (code, payload) = call(request)
        if (code == 401) throw SessionExpired()
        if (code !in 200..299) {
            throw IllegalStateException(
                payload.optString("error").ifBlank { "$fallback (codice $code)." },
            )
        }
        return readPipelines(payload.optJSONArray("pipelines"))
    }

    private fun readPipelines(array: JSONArray?): List<Pipeline> {
        val items = array ?: return emptyList()
        return buildList {
            for (index in 0 until items.length()) {
                val item = items.optJSONObject(index) ?: continue
                val id = item.optString("id")
                if (id.isEmpty()) continue
                val names = mutableMapOf<String, String>()
                item.optJSONObject("names")?.let { objectJson ->
                    for (key in objectJson.keys()) names[key] = objectJson.optString(key)
                }
                val stages = mutableMapOf<String, String>()
                item.optJSONObject("stages")?.let { objectJson ->
                    for (key in objectJson.keys()) stages[key] = objectJson.optString(key)
                }
                add(
                    Pipeline(
                        id = id,
                        topic = item.optString("topic", "Pipeline"),
                        status = item.optString("status", "ideas_running"),
                        names = names,
                        stages = stages,
                        choice = item.optString("choice"),
                        report = item.optString("report"),
                        error = item.optString("error"),
                        updatedAt = item.optString("updated_at"),
                        allowTerminal = item.optBoolean("allow_terminal", false),
                    ),
                )
            }
        }
    }

    suspend fun chat(
        baseUrl: String,
        messages: List<ChatMessage>,
        botId: String?,
        onPartial: suspend (String) -> Unit,
    ): ChatOutcome {
        val base = normaliseBaseUrl(baseUrl)
        val array = JSONArray()
        for (message in messages) {
            array.put(JSONObject().put("role", message.role).put("content", message.content))
        }
        val payload = JSONObject().put("messages", array)
        if (!botId.isNullOrBlank()) payload.put("bot_id", botId)
        val request = Request.Builder()
            .url("$base/api/chat")
            .header("Accept", "application/json")
            .post(payload.toString().toRequestBody(jsonType))
            .build()
        val (code, body) = runCatching { call(request) }.getOrElse {
            return ChatOutcome(error = "Server non raggiungibile: controlla la rete.")
        }
        if (code == 401) throw SessionExpired()
        if (code !in 200..299) {
            return ChatOutcome(
                error = body.optString("error").ifBlank { "Richiesta non riuscita (codice $code)." },
            )
        }
        val jobId = body.optString("job_id")
        if (jobId.isEmpty()) return ChatOutcome(error = "Il server non ha restituito l'attività.")
        val deadline = System.currentTimeMillis() + 5 * 60 * 1000
        var lastPartial = ""
        while (System.currentTimeMillis() < deadline) {
            delay(450)
            val poll = Request.Builder()
                .url("$base/api/jobs/$jobId")
                .header("Accept", "application/json")
                .build()
            val pollResult = runCatching { call(poll) }.getOrNull() ?: continue
            val (statusCode, job) = pollResult
            if (statusCode == 401) throw SessionExpired()
            if (statusCode !in 200..299) {
                return ChatOutcome(
                    error = job.optString("error").ifBlank { "Attività non disponibile." },
                )
            }
            val partial = job.optString("partial_reply")
            if (partial.isNotEmpty() && partial != lastPartial) {
                lastPartial = partial
                onPartial(partial)
            }
            when (job.optString("status")) {
                "complete" -> return ChatOutcome(reply = job.optString("reply"))
                "failed" -> return ChatOutcome(
                    error = job.optString("error").ifBlank { "La richiesta non è riuscita." },
                )
                "awaiting_approval" -> return ChatOutcome(
                    error = "Serve un'approvazione dal computer: apri NOKK sul desktop per confermare il comando.",
                )
            }
        }
        return ChatOutcome(error = "Nessuna risposta dopo 5 minuti.")
    }
}
