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

data class Bot(val id: String, val name: String, val emoji: String, val role: String)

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
 * Client delle API di NOKK: login con cookie, elenco bot e chat con
 * interrogazione del job, così il testo compare mentre arriva.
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

    suspend fun bots(baseUrl: String): List<Bot> {
        val base = normaliseBaseUrl(baseUrl)
        val request = Request.Builder()
            .url("$base/api/bots")
            .header("Accept", "application/json")
            .build()
        return readBots(request, "Bot non disponibili")
    }

    /** Crea un bot sul server e restituisce l'elenco aggiornato. */
    suspend fun createBot(
        baseUrl: String,
        name: String,
        emoji: String,
        role: String,
        allowTerminal: Boolean,
    ): List<Bot> {
        val base = normaliseBaseUrl(baseUrl)
        val bot = JSONObject()
            .put("name", name.trim())
            .put("emoji", emoji.trim().ifBlank { "🤖" })
            .put("role", role.trim())
            .put("tools", JSONObject().put("terminal", allowTerminal).put("app_tools", true))
        val body = JSONObject().put("action", "save").put("bot", bot)
        val request = Request.Builder()
            .url("$base/api/bots")
            .header("Accept", "application/json")
            .post(body.toString().toRequestBody(jsonType))
            .build()
        return readBots(request, "Bot non creato")
    }

    private suspend fun readBots(
        request: Request,
        fallback: String,
    ): List<Bot> {
        val (code, payload) = call(request)
        if (code == 401) throw SessionExpired()
        if (code !in 200..299) {
            throw IllegalStateException(
                payload.optString("error").ifBlank { "$fallback (codice $code)." },
            )
        }
        val array = payload.optJSONArray("bots") ?: JSONArray()
        return buildList {
            for (index in 0 until array.length()) {
                val item = array.optJSONObject(index) ?: continue
                val id = item.optString("id")
                if (id.isEmpty()) continue
                add(
                    Bot(
                        id = id,
                        name = item.optString("name", "Bot"),
                        emoji = item.optString("emoji", "🤖"),
                        role = item.optString("role"),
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
