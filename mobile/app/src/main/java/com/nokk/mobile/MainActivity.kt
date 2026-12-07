package com.nokk.mobile

import android.content.Intent
import android.net.Uri
import android.os.Bundle
import androidx.activity.ComponentActivity
import androidx.activity.compose.setContent
import androidx.activity.enableEdgeToEdge
import androidx.activity.viewModels
import com.nokk.mobile.ui.NokkApp
import com.nokk.mobile.ui.NokkTheme

class MainActivity : ComponentActivity() {
    private val viewModel: ChatViewModel by viewModels()

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        enableEdgeToEdge()
        handleIntent(intent)
        setContent {
            NokkTheme {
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
