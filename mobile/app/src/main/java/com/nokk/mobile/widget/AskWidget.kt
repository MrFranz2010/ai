package com.nokk.mobile.widget

import android.content.Context
import android.content.Intent
import android.net.Uri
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
import androidx.glance.layout.Box
import androidx.glance.layout.Row
import androidx.glance.layout.Spacer
import androidx.glance.layout.fillMaxSize
import androidx.glance.layout.fillMaxWidth
import androidx.glance.layout.padding
import androidx.glance.layout.size
import androidx.glance.text.FontWeight
import androidx.glance.text.Text
import androidx.glance.text.TextStyle
import androidx.glance.unit.ColorProvider
import com.nokk.mobile.MainActivity
import com.nokk.mobile.R

/**
 * Widget a forma di barra di ricerca: un tocco apre l'app con la casella di
 * scrittura già attiva e la tastiera pronta. I widget Android non possono
 * contenere una casella di testo, quindi il testo si scrive subito dopo.
 */
class AskWidget : GlanceAppWidget() {
    override suspend fun provideGlance(context: Context, id: GlanceId) {
        val ask = Intent(context, MainActivity::class.java).apply {
            action = Intent.ACTION_VIEW
            data = Uri.parse("nokk://chat?focus=1")
        }
        provideContent {
            GlanceTheme {
                Row(
                    modifier = GlanceModifier
                        .fillMaxSize()
                        .cornerRadius(28.dp)
                        .background(ImageProvider(R.drawable.ask_widget_background))
                        .padding(horizontal = 16.dp, vertical = 10.dp)
                        .clickable(actionStartActivity(ask)),
                    verticalAlignment = Alignment.CenterVertically,
                ) {
                    Box(
                        modifier = GlanceModifier
                            .size(10.dp)
                            .cornerRadius(5.dp)
                            .background(ColorProvider(Color(0xFF9A8CFF))),
                    ) {}
                    Spacer(GlanceModifier.size(10.dp))
                    Text(
                        "Chiedi a NOKK",
                        modifier = GlanceModifier.fillMaxWidth(),
                        style = TextStyle(
                            color = ColorProvider(Color(0xFFF0EDF7)),
                            fontSize = 16.sp,
                            fontWeight = FontWeight.Medium,
                        ),
                    )
                }
            }
        }
    }
}

class AskWidgetReceiver : GlanceAppWidgetReceiver() {
    override val glanceAppWidget: GlanceAppWidget = AskWidget()
}
