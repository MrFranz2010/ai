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
import androidx.glance.appwidget.GlanceAppWidget
import androidx.glance.appwidget.GlanceAppWidgetReceiver
import androidx.glance.appwidget.action.actionStartActivity
import androidx.glance.ImageProvider
import androidx.glance.action.clickable
import androidx.glance.appwidget.cornerRadius
import androidx.glance.appwidget.provideContent
import androidx.glance.background
import androidx.glance.layout.Alignment
import androidx.glance.layout.Box
import androidx.glance.layout.Column
import androidx.glance.layout.Row
import androidx.glance.layout.Spacer
import androidx.glance.layout.fillMaxSize
import androidx.glance.layout.fillMaxWidth
import androidx.glance.layout.height
import androidx.glance.layout.padding
import androidx.glance.layout.size
import androidx.glance.layout.width
import androidx.glance.text.FontWeight
import androidx.glance.text.Text
import androidx.glance.text.TextStyle
import androidx.glance.unit.ColorProvider
import com.nokk.mobile.MainActivity
import com.nokk.mobile.R
import com.nokk.mobile.data.NokkPrefs

private val Accent = Color(0xFF9A8CFF)
private val TextMain = Color(0xFFF0EDF7)
private val TextMuted = Color(0xFFB4AEC4)

/**
 * Widget della home: ultima risposta di NOKK e due scorciatoie.
 * Non fa rete da solo: si aggiorna quando l'app riceve una risposta.
 */
class QuickChatWidget : GlanceAppWidget() {
    override suspend fun provideGlance(context: Context, id: GlanceId) {
        val last = NokkPrefs(context).lastReply
        val openChat = Intent(context, MainActivity::class.java)
        provideContent {
            GlanceTheme {
                Column(
                    modifier = GlanceModifier
                        .fillMaxSize()
                        .cornerRadius(28.dp)
                        .background(ImageProvider(R.drawable.widget_background))
                        .padding(18.dp)
                        .clickable(actionStartActivity(openChat)),
                ) {
                    Row(verticalAlignment = Alignment.CenterVertically) {
                        Box(
                            modifier = GlanceModifier
                                .size(10.dp)
                                .cornerRadius(5.dp)
                                .background(ColorProvider(Accent)),
                        ) {}
                        Spacer(GlanceModifier.width(8.dp))
                        Text(
                            text = "NOKK",
                            style = TextStyle(
                                color = ColorProvider(Accent),
                                fontSize = 13.sp,
                                fontWeight = FontWeight.Bold,
                            ),
                        )
                        Spacer(GlanceModifier.defaultWeight())
                        Text(
                            text = "apri",
                            style = TextStyle(
                                color = ColorProvider(TextMuted),
                                fontSize = 11.sp,
                            ),
                        )
                    }
                    Spacer(GlanceModifier.height(10.dp))
                    Text(
                        text = last.ifBlank {
                            "Apri NOKK e chiedi qualcosa: l'ultima risposta comparirà qui."
                        },
                        style = TextStyle(
                            color = ColorProvider(TextMain),
                            fontSize = 13.sp,
                        ),
                        maxLines = 4,
                    )
                    Spacer(GlanceModifier.defaultWeight())
                    Row(verticalAlignment = Alignment.CenterVertically) {
                        Pill(
                            label = "Apri chat",
                            intent = openChat,
                        )
                        Spacer(GlanceModifier.width(8.dp))
                        Pill(
                            label = "Bot",
                            intent = Intent(context, MainActivity::class.java)
                                .setData(Uri.parse("nokk://bots")),
                        )
                    }
                }
            }
        }
    }
}

@Composable
private fun Pill(label: String, intent: Intent) {
    Box(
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
                color = ColorProvider(TextMain),
                fontSize = 12.sp,
                fontWeight = FontWeight.Medium,
            ),
        )
    }
}

class QuickChatReceiver : GlanceAppWidgetReceiver() {
    override val glanceAppWidget: GlanceAppWidget = QuickChatWidget()
}
