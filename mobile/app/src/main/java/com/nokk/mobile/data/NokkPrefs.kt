package com.nokk.mobile.data

import android.content.Context

/**
 * Preferenze private dell'app: indirizzo del server, cookie di sessione e
 * anteprime per i widget. Niente password: si usa solo il cookie.
 */
class NokkPrefs(context: Context) {
    private val prefs = context.applicationContext.getSharedPreferences(
        "nokk",
        Context.MODE_PRIVATE,
    )

    var baseUrl: String
        get() = prefs.getString(KEY_BASE_URL, "").orEmpty()
        set(value) {
            prefs.edit().putString(KEY_BASE_URL, value.trim().trimEnd('/')).apply()
        }

    var username: String
        get() = prefs.getString(KEY_USERNAME, "").orEmpty()
        set(value) {
            prefs.edit().putString(KEY_USERNAME, value).apply()
        }

    var cookie: String?
        get() = prefs.getString(KEY_COOKIE, null)
        set(value) {
            prefs.edit().putString(KEY_COOKIE, value).apply()
        }

    var lastReply: String
        get() = prefs.getString(KEY_LAST_REPLY, "").orEmpty()
        set(value) {
            prefs.edit().putString(KEY_LAST_REPLY, value).apply()
        }

    var selectedBotId: String
        get() = prefs.getString(KEY_BOT_ID, "").orEmpty()
        set(value) {
            prefs.edit().putString(KEY_BOT_ID, value).apply()
        }

    var selectedBotName: String
        get() = prefs.getString(KEY_BOT_NAME, "").orEmpty()
        set(value) {
            prefs.edit().putString(KEY_BOT_NAME, value).apply()
        }

    /** Righe "emoji|nome" separate da newline, mostrate dal widget dei bot. */
    var botsSummary: String
        get() = prefs.getString(KEY_BOTS_SUMMARY, "").orEmpty()
        set(value) {
            prefs.edit().putString(KEY_BOTS_SUMMARY, value).apply()
        }

    /** "topic|stato" della pipeline più recente, mostrata dal widget. */
    var pipelineSummary: String
        get() = prefs.getString(KEY_PIPELINE_SUMMARY, "").orEmpty()
        set(value) {
            prefs.edit().putString(KEY_PIPELINE_SUMMARY, value).apply()
        }

    /** Indirizzo da cui leggere l'ultima release (GitHub o un JSON compatibile). */
    var updateChannel: String
        get() = prefs.getString(KEY_UPDATE_CHANNEL, DEFAULT_UPDATE_CHANNEL).orEmpty()
        set(value) {
            prefs.edit().putString(KEY_UPDATE_CHANNEL, value.trim()).apply()
        }

    /** Conversazioni locali in JSON: ognuna con titolo e messaggi. */
    var conversations: String
        get() = prefs.getString(KEY_CONVERSATIONS, "").orEmpty()
        set(value) {
            prefs.edit().putString(KEY_CONVERSATIONS, value).apply()
        }

    /** Conversazione aperta all'ultimo uso. */
    var activeConversation: String
        get() = prefs.getString(KEY_ACTIVE_CONVERSATION, "").orEmpty()
        set(value) {
            prefs.edit().putString(KEY_ACTIVE_CONVERSATION, value).apply()
        }

    /** Tema scelto: id di [com.nokk.mobile.ui.ThemeChoice], "system" se assente. */
    var theme: String
        get() = prefs.getString(KEY_THEME, "system").orEmpty()
        set(value) {
            prefs.edit().putString(KEY_THEME, value).apply()
        }

    /** Ultimo controllo automatico, in millisecondi. */
    var lastUpdateCheck: Long
        get() = prefs.getLong(KEY_UPDATE_CHECK, 0L)
        set(value) {
            prefs.edit().putLong(KEY_UPDATE_CHECK, value).apply()
        }

    /** Versione che l'utente ha rimandato: non la riproponiamo a ogni avvio. */
    var skippedUpdate: String
        get() = prefs.getString(KEY_UPDATE_SKIPPED, "").orEmpty()
        set(value) {
            prefs.edit().putString(KEY_UPDATE_SKIPPED, value).apply()
        }

    val loggedIn: Boolean
        get() = !cookie.isNullOrBlank()

    fun clearSession() {
        prefs.edit().remove(KEY_COOKIE).apply()
    }

    private companion object {
        const val KEY_BASE_URL = "base_url"
        const val KEY_USERNAME = "username"
        const val KEY_COOKIE = "cookie"
        const val KEY_LAST_REPLY = "last_reply"
        const val KEY_BOT_ID = "selected_bot_id"
        const val KEY_BOT_NAME = "selected_bot_name"
        const val KEY_BOTS_SUMMARY = "bots_summary"
        const val KEY_PIPELINE_SUMMARY = "pipeline_summary"
        const val KEY_UPDATE_CHANNEL = "update_channel"
        const val KEY_UPDATE_CHECK = "update_check_at"
        const val KEY_UPDATE_SKIPPED = "update_skipped"
        const val KEY_THEME = "theme"
        const val KEY_CONVERSATIONS = "conversations"
        const val KEY_ACTIVE_CONVERSATION = "active_conversation"

        /** Release del repository del progetto: l'APK è allegato alla release. */
        const val DEFAULT_UPDATE_CHANNEL =
            "https://api.github.com/repos/MrFranz2010/ai/releases/latest"
    }
}
