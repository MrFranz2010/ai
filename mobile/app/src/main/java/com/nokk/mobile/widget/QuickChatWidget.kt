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
import androidx.glance.Button
import androidx.glance.appwidget.GlanceAppWidget
import androidx.glance.appwidget.GlanceAppWidgetReceiver
import androidx.glance.appwidget.action.actionStartActivity
import androidx.glance.appwidget.provideContent
import androidx.glance.background
import androidx.glance.layout.Alignment
import androidx.glance.layout.Column
import androidx.glance.layout.Row
import androidx.glance.layout.Spacer
import androidx.glance.layout.fillMaxSize
import androidx.glance.layout.height
import androidx.glance.layout.padding
import androidx.glance.layout.width
import androidx.glance.text.FontWeight
import androidx.glance.text.Text
import androidx.glance.text.TextStyle
import androidx.glance.unit.ColorProvider
import com.nokk.mobile.MainActivity
import com.nokk.mobile.data.NokkPrefs

/**
 * Widget della home: mostra l'ultima risposta di NOKK e due pulsanti.
 * Non fa rete da solo: si aggiorna quando l'app riceve una risposta.
 */
class QuickChatWidget : GlanceAppWidget() {
    override suspend fun provideGlance(context: Context, id: GlanceId) {
        val last = NokkPrefs(context).lastReply
        provideContent {
            GlanceTheme {
                Column(
                    modifier = GlanceModifier
                        .fillMaxSize()
                        .background(ColorProvider(Color(0xFF191817)))
                        .padding(14.dp),
                ) {
                    Text(
                        text = "NOKK",
                        style = TextStyle(
                            color = ColorProvider(Color(0xFF9B85FF)),
                            fontSize = 15.sp,
                            fontWeight = FontWeight.Bold,
                        ),
                    )
                    Spacer(GlanceModifier.height(6.dp))
                    Text(
                        text = last.ifBlank { "Apri NOKK e chiedi qualcosa: l'ultima risposta comparirà qui." },
                        style = TextStyle(
                            color = ColorProvider(Color(0xFFEDEBE7)),
                            fontSize = 12.sp,
                        ),
                        maxLines = 5,
                    )
                    Spacer(GlanceModifier.height(10.dp))
                    Row(verticalAlignment = Alignment.CenterVertically) {
                        Button(
                            text = "Apri",
                            onClick = actionStartActivity(
                                Intent(context, MainActivity::class.java),
                            ),
                        )
                        Spacer(GlanceModifier.width(8.dp))
                        Button(
                            text = "Bot",
                            onClick = actionStartActivity(
                                Intent(context, MainActivity::class.java)
                                    .setData(Uri.parse("nokk://bots")),
                            ),
                        )
                    }
                }
            }
        }
    }
}

class QuickChatReceiver : GlanceAppWidgetReceiver() {
    override val glanceAppWidget: GlanceAppWidget = QuickChatWidget()
}
