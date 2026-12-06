package com.nokk.mobile.ui

import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.darkColorScheme
import androidx.compose.runtime.Composable
import androidx.compose.ui.graphics.Color

private val NokkColors = darkColorScheme(
    primary = Color(0xFF7C5CFF),
    onPrimary = Color.White,
    primaryContainer = Color(0xFF3A2E63),
    onPrimaryContainer = Color(0xFFEDE7FF),
    background = Color(0xFF191817),
    onBackground = Color(0xFFEDEBE7),
    surface = Color(0xFF1F1D1B),
    onSurface = Color(0xFFEDEBE7),
    surfaceVariant = Color(0xFF2A2725),
    onSurfaceVariant = Color(0xFFC9C4BE),
    outline = Color(0xFF3A3734),
)

@Composable
fun NokkTheme(content: @Composable () -> Unit) {
    MaterialTheme(colorScheme = NokkColors, content = content)
}
