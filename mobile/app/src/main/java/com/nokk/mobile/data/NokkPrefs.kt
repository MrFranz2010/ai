package com.nokk.mobile.data

import android.content.Context

/**
 * Preferenze private dell'app: indirizzo del server, cookie di sessione e
 * ultima risposta (serve al widget). Niente password: si usa solo il cookie.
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
    }
}
