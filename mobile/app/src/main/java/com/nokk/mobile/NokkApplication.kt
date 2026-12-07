package com.nokk.mobile

import android.app.Application
import com.nokk.mobile.data.AppUpdater
import com.nokk.mobile.data.NokkClient
import com.nokk.mobile.data.NokkPrefs

class NokkApplication : Application() {
    lateinit var prefs: NokkPrefs
        private set
    lateinit var client: NokkClient
        private set
    lateinit var updater: AppUpdater
        private set

    override fun onCreate() {
        super.onCreate()
        prefs = NokkPrefs(this)
        client = NokkClient(prefs)
        updater = AppUpdater()
    }
}
