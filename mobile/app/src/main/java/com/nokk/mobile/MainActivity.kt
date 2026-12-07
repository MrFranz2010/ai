package com.nokk.mobile

import android.app.Activity
import android.content.Intent
import android.net.Uri
import android.os.Bundle
import androidx.activity.ComponentActivity
import androidx.activity.compose.setContent
import androidx.activity.enableEdgeToEdge
import androidx.activity.viewModels
import androidx.compose.foundation.isSystemInDarkTheme
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.ui.platform.LocalContext
import androidx.core.view.WindowCompat
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import com.nokk.mobile.ui.NokkApp
import com.nokk.mobile.ui.NokkTheme

class MainActivity : ComponentActivity() {
    private val viewModel: ChatViewModel by viewModels()

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        enableEdgeToEdge()
        handleIntent(intent)
        setContent {
            val state by viewModel.state.collectAsStateWithLifecycle()
            val systemDark = isSystemInDarkTheme()
            val lightBars = state.theme.isLight(systemDark)
            val activity = LocalContext.current as? Activity
            LaunchedEffect(lightBars, activity) {
                val window = activity?.window ?: return@LaunchedEffect
                WindowCompat.getInsetsController(window, window.decorView).apply {
                    isAppearanceLightStatusBars = lightBars
                    isAppearanceLightNavigationBars = lightBars
                }
            }
            NokkTheme(choice = state.theme) {
                NokkApp(viewModel)
            }
        }
    }

    override fun onNewIntent(intent: Intent) {
        super.onNewIntent(intent)
        setIntent(intent)
        handleIntent(intent)
    }

    private fun handleIntent(intent: Intent?) {
        if (intent == null) return
        when (intent.action) {
            Intent.ACTION_SEND -> {
                val shared = intent.getStringExtra(Intent.EXTRA_TEXT)?.trim().orEmpty()
                if (shared.isNotEmpty()) viewModel.prefill(shared)
            }
            Intent.ACTION_PROCESS_TEXT -> {
                val selected = intent
                    .getCharSequenceExtra(Intent.EXTRA_PROCESS_TEXT)
                    ?.toString()
                    ?.trim()
                    .orEmpty()
                if (selected.isNotEmpty()) viewModel.prefill(selected)
            }
            Intent.ACTION_VIEW -> {
                val uri: Uri = intent.data ?: return
                when (uri.host) {
                    "bots" -> {
                        viewModel.setTab(1)
                        if (uri.getQueryParameter("new") == "1") viewModel.openBotForm()
                    }
                    "pipeline", "pipelines" -> {
                        viewModel.setTab(1)
                        viewModel.setBotSection(1)
                    }
                    "chat" -> {
                        viewModel.setTab(0)
                        val text = uri.getQueryParameter("text").orEmpty()
                        if (text.isNotBlank()) viewModel.prefill(text)
                    }
                }
            }
        }
    }
}
