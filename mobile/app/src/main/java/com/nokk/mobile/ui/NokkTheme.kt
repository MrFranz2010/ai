package com.nokk.mobile.ui

import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Shapes
import androidx.compose.material3.darkColorScheme
import androidx.compose.runtime.Composable
import androidx.compose.ui.graphics.Color

private val NokkColors = darkColorScheme(
    primary = Color(0xFF9A8CFF),
    onPrimary = Color(0xFF1A1236),
    primaryContainer = Color(0xFF332A5C),
    onPrimaryContainer = Color(0xFFE8E2FF),
    secondary = Color(0xFF5FD3C4),
    onSecondary = Color(0xFF04201C),
    secondaryContainer = Color(0xFF173B36),
    onSecondaryContainer = Color(0xFFB8F5EC),
    tertiary = Color(0xFFFFB86B),
    onTertiary = Color(0xFF2A1700),
    background = Color(0xFF0E0D12),
    onBackground = Color(0xFFF0EDF7),
    surface = Color(0xFF14121A),
    onSurface = Color(0xFFF0EDF7),
    surfaceVariant = Color(0xFF262330),
    onSurfaceVariant = Color(0xFFB4AEC4),
    surfaceContainer = Color(0xFF191721),
    surfaceContainerHigh = Color(0xFF211E2B),
    surfaceContainerHighest = Color(0xFF292535),
    outline = Color(0xFF3C3849),
    outlineVariant = Color(0xFF2B2736),
    error = Color(0xFFFF8A80),
    onError = Color(0xFF3A0A08),
)

private val NokkShapes = Shapes(
    extraSmall = RoundedCornerShape(8),
    small = RoundedCornerShape(12),
    medium = RoundedCornerShape(18),
    large = RoundedCornerShape(24),
    extraLarge = RoundedCornerShape(32),
)

@Composable
fun NokkTheme(content: @Composable () -> Unit) {
    MaterialTheme(
        colorScheme = NokkColors,
        shapes = NokkShapes,
        content = content,
    )
}
