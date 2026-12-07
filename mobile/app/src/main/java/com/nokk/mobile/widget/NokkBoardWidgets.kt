package com.nokk.mobile.widget

import android.content.Context
import android.content.Intent
import android.net.Uri
import androidx.compose.runtime.Composable
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.glance.GlanceId
import androidx.glance.GlanceModifier
import androidx.glance.GlanceTheme
import androidx.glance.ImageProvider
import androidx.glance.action.clickable
import androidx.glance.appwidget.GlanceAppWidget
import androidx.glance.appwidget.GlanceAppWidgetReceiver
import androidx.glance.appwidget.action.actionStartActivity
import androidx.glance.appwidget.cornerRadius
import androidx.glance.appwidget.provideContent
import androidx.glance.background
import androidx.glance.layout.Alignment
import androidx.glance.layout.Column
import androidx.glance.layout.Row
import androidx.glance.layout.Spacer
import androidx.glance.layout.fillMaxSize
import androidx.glance.layout.fillMaxWidth
import androidx.glance.layout.height
import androidx.glance.layout.padding
import androidx.glance.layout.size
import androidx.glance.text.FontWeight
import androidx.glance.text.Text
import androidx.glance.text.TextStyle
import androidx.glance.unit.ColorProvider
import com.nokk.mobile.MainActivity
import com.nokk.mobile.R
import com.nokk.mobile.data.NokkPrefs

private val BoardAccent = Color(0xFF9A8CFF)
private val BoardText = Color(0xFFF0EDF7)
private val BoardMuted = Color(0xFFB4AEC4)
private val BoardDone = Color(0xFF5FD3C4)

private fun openApp(context: Context, link: String): Intent =
    Intent(context, MainActivity::class.java).setData(Uri.parse(link))

internal fun pipelineStatusLabel(status: String): String = when (status) {
    "ideas_running" -> "Idee in corso"
    "choosing" -> "Scegli un'idea"
    "build_running" -> "Sviluppo in corso"
    "review_running" -> "Revisione in corso"
    "done" -> "Completata"
    "error" -> "Errore"
    else -> status.ifBlank { "In attesa" }
}

@Composable
private fun BoardHeader(title: String, trailing: String) {
    Row(
        modifier = GlanceModifier.fillMaxWidth(),
        verticalAlignment = Alignment.CenterVertically,
    ) {
        androidx.glance.layout.Box(
            modifier = GlanceModifier
                .size(10.dp)
                .cornerRadius(5.dp)
                .background(ColorProvider(BoardAccent)),
        ) {}
        Spacer(GlanceModifier.size(8.dp))
        Text(
            text = title,
            style = TextStyle(
                color = ColorProvider(BoardAccent),
                fontSize = 13.sp,
                fontWeight = FontWeight.Bold,
            ),
        )
        Spacer(GlanceModifier.defaultWeight())
        Text(
            text = trailing,
            style = TextStyle(color = ColorProvider(BoardMuted), fontSize = 11.sp),
        )
    }
}

/** Widget dei bot: i primi bot salvati e una scorciatoia per crearne uno. */
class BotsWidget : GlanceAppWidget() {
    override suspend fun provideGlance(context: Context, id: GlanceId) {
        val summary = NokkPrefs(context).botsSummary
        val bots = summary.lineSequence()
            .mapNotNull { line ->
                val parts = line.split("|", limit = 2)
                if (parts.size == 2 && parts[1].isNotBlank()) {
                    parts[0].ifBlank { "🤖" } to parts[1]
                } else {
                    null
                }
            }
            .take(3)
            .toList()
        provideContent {
            GlanceTheme {
                Column(
                    modifier = GlanceModifier
                        .fillMaxSize()
                        .cornerRadius(28.dp)
                        .background(ImageProvider(R.drawable.widget_background))
                        .padding(18.dp)
                        .clickable(actionStartActivity(openApp(context, "nokk://bots"))),
                ) {
                    BoardHeader("NOKK · bot", "${bots.size} pronti")
                    Spacer(GlanceModifier.height(10.dp))
                    if (bots.isEmpty()) {
                        Text(
                            text = "Apri NOKK e crea il primo bot: comparirà qui.",
                            style = TextStyle(color = ColorProvider(BoardText), fontSize = 13.sp),
                            maxLines = 3,
                        )
                    } else {
                        for ((emoji, name) in bots) {
                            Row(
                                modifier = GlanceModifier
                                    .fillMaxWidth()
                                    .padding(bottom = 6.dp),
                                verticalAlignment = Alignment.CenterVertically,
                            ) {
                                Text(
                                    text = emoji,
                                    style = TextStyle(fontSize = 14.sp),
                                )
                                Spacer(GlanceModifier.size(8.dp))
                                Text(
                                    text = name,
                                    style = TextStyle(color = ColorProvider(BoardText), fontSize = 13.sp),
                                    maxLines = 1,
                                )
                            }
                        }
                    }
                    Spacer(GlanceModifier.defaultWeight())
                    Row(verticalAlignment = Alignment.CenterVertically) {
                        BoardPill("Apri bot", openApp(context, "nokk://bots"))
                        Spacer(GlanceModifier.size(8.dp))
                        BoardPill("Nuovo bot", openApp(context, "nokk://bots?new=1"))
                    }
                }
            }
        }
    }
}

/** Widget delle pipeline: stato della più recente. */
class PipelineWidget : GlanceAppWidget() {
    override suspend fun provideGlance(context: Context, id: GlanceId) {
        val summary = NokkPrefs(context).pipelineSummary
        val parts = summary.split("|", limit = 2)
        val topic = parts.firstOrNull().orEmpty()
        val status = parts.getOrNull(1).orEmpty()
        provideContent {
            GlanceTheme {
                Column(
                    modifier = GlanceModifier
                        .fillMaxSize()
                        .cornerRadius(28.dp)
                        .background(ImageProvider(R.drawable.widget_background))
                        .padding(18.dp)
                        .clickable(actionStartActivity(openApp(context, "nokk://pipeline"))),
                ) {
                    BoardHeader(
                        "NOKK · pipeline",
                        if (status.isBlank()) "vuota" else "aggiornata",
                    )
                    Spacer(GlanceModifier.height(10.dp))
                    Text(
                        text = topic.ifBlank { "Nessuna pipeline: avviane una dal pannello Bot." },
                        style = TextStyle(
                            color = ColorProvider(BoardText),
                            fontSize = 14.sp,
                            fontWeight = FontWeight.Medium,
                        ),
                        maxLines = 2,
                    )
                    Spacer(GlanceModifier.height(6.dp))
                    Text(
                        text = pipelineStatusLabel(status),
                        style = TextStyle(
                            color = ColorProvider(if (status == "done") BoardDone else BoardAccent),
                            fontSize = 12.sp,
                            fontWeight = FontWeight.Medium,
                        ),
                        maxLines = 1,
                    )
                    Spacer(GlanceModifier.defaultWeight())
                    Row(verticalAlignment = Alignment.CenterVertically) {
                        BoardPill("Apri pipeline", openApp(context, "nokk://pipeline"))
                    }
                }
            }
        }
    }
}

@Composable
private fun BoardPill(label: String, intent: Intent) {
    androidx.glance.layout.Box(
        modifier = GlanceModifier
            .cornerRadius(16.dp)
            .background(ImageProvider(R.drawable.widget_pill))
            .padding(horizontal = 14.dp, vertical = 8.dp)
            .clickable(actionStartActivity(intent)),
        contentAlignment = Alignment.Center,
    ) {
        Text(
            text = label,
            style = TextStyle(
                color = ColorProvider(BoardText),
                fontSize = 12.sp,
                fontWeight = FontWeight.Medium,
            ),
        )
    }
}

class BotsWidgetReceiver : GlanceAppWidgetReceiver() {
    override val glanceAppWidget: GlanceAppWidget = BotsWidget()
}

class PipelineWidgetReceiver : GlanceAppWidgetReceiver() {
    override val glanceAppWidget: GlanceAppWidget = PipelineWidget()
}
