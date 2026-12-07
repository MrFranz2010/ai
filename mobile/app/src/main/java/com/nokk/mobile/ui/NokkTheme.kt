package com.nokk.mobile.ui

import android.os.Build
import androidx.compose.foundation.isSystemInDarkTheme
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.ColorScheme
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Shapes
import androidx.compose.material3.darkColorScheme
import androidx.compose.material3.dynamicDarkColorScheme
import androidx.compose.material3.dynamicLightColorScheme
import androidx.compose.material3.lightColorScheme
import androidx.compose.runtime.Composable
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.lerp
import androidx.compose.ui.platform.LocalContext

/**
 * Temi dell'app. `SYSTEM` segue lo sfondo del telefono (Material You, Android
 * 12+): le superfici e gli accenti prendono i colori del wallpaper. Gli altri
 * temi sono palette fisse, scure o chiare.
 */
enum class ThemeChoice(
    val id: String,
    val label: String,
    val detail: String,
    val preview: Long,
) {
    SYSTEM(
        id = "system",
        label = "Segui sfondo",
        detail = "I colori dello sfondo del telefono (Android 12+). Su versioni più vecchie usa Nokk.",
        preview = 0xFF7BA6F5,
    ),
    NOKK(
        id = "nokk",
        label = "Nokk",
        detail = "Viola e turchese su nero: il tema classico.",
        preview = 0xFF9A8CFF,
    ),
    AMETHYST(
        id = "ametista",
        label = "Ametista",
        detail = "Viola profondo con accenti rosa.",
        preview = 0xFFE0A8FF,
    ),
    OCEAN(
        id = "oceano",
        label = "Oceano",
        detail = "Blu notte e verde acqua.",
        preview = 0xFF6FC9FF,
    ),
    FOREST(
        id = "foresta",
        label = "Foresta",
        detail = "Verde bosco con luce calda.",
        preview = 0xFF9BD87F,
    ),
    SAND(
        id = "sabbia",
        label = "Sabbia",
        detail = "Tema chiaro, caldo e leggero.",
        preview = 0xFFC98A5B,
    ),
    ;

    /** Vero se il tema usa superfici chiare (icone di sistema scure). */
    fun isLight(systemDark: Boolean): Boolean = when (this) {
        SAND -> true
        SYSTEM -> !systemDark
        else -> false
    }

    companion object {
        fun fromId(id: String?): ThemeChoice =
            values().firstOrNull { it.id == id } ?: SYSTEM
    }
}

private val NokkShapes = Shapes(
    extraSmall = RoundedCornerShape(8),
    small = RoundedCornerShape(12),
    medium = RoundedCornerShape(18),
    large = RoundedCornerShape(16),
    extraLarge = RoundedCornerShape(20),
)

/** Colori base di una palette: le altre superfici vengono derivate. */
private data class Palette(
    val dark: Boolean,
    val background: Color,
    val surface: Color,
    val text: Color,
    val muted: Color,
    val primary: Color,
    val primaryContainer: Color,
    val onPrimaryContainer: Color,
    val secondary: Color,
    val secondaryContainer: Color,
    val onSecondaryContainer: Color,
    val tertiary: Color,
) {
    fun toScheme(): ColorScheme {
        fun mix(amount: Float): Color = lerp(surface, text, amount)
        val onAccent = if (dark) background else Color.White
        return if (dark) {
            darkColorScheme(
                primary = primary,
                onPrimary = onAccent,
                primaryContainer = primaryContainer,
                onPrimaryContainer = onPrimaryContainer,
                secondary = secondary,
                onSecondary = onAccent,
                secondaryContainer = secondaryContainer,
                onSecondaryContainer = onSecondaryContainer,
                tertiary = tertiary,
                onTertiary = onAccent,
                background = background,
                onBackground = text,
                surface = surface,
                onSurface = text,
                surfaceVariant = mix(0.06f),
                onSurfaceVariant = muted,
                surfaceContainerLowest = background,
                surfaceContainerLow = mix(0.02f),
                surfaceContainer = mix(0.04f),
                surfaceContainerHigh = mix(0.07f),
                surfaceContainerHighest = mix(0.10f),
                outline = mix(0.26f),
                outlineVariant = mix(0.15f),
                error = Color(0xFFFF8A80),
                onError = Color(0xFF3A0A08),
            )
        } else {
            lightColorScheme(
                primary = primary,
                onPrimary = Color.White,
                primaryContainer = primaryContainer,
                onPrimaryContainer = onPrimaryContainer,
                secondary = secondary,
                onSecondary = Color.White,
                secondaryContainer = secondaryContainer,
                onSecondaryContainer = onSecondaryContainer,
                tertiary = tertiary,
                onTertiary = Color.White,
                background = background,
                onBackground = text,
                surface = surface,
                onSurface = text,
                surfaceVariant = mix(0.05f),
                onSurfaceVariant = muted,
                surfaceContainerLowest = lerp(surface, Color.White, 0.60f),
                surfaceContainerLow = lerp(surface, Color.White, 0.35f),
                surfaceContainer = surface,
                surfaceContainerHigh = mix(0.04f),
                surfaceContainerHighest = mix(0.07f),
                outline = mix(0.25f),
                outlineVariant = mix(0.14f),
                error = Color(0xFFB3261E),
                onError = Color.White,
            )
        }
    }
}

private val NokkPalette = Palette(
    dark = true,
    background = Color(0xFF0E0D12),
    surface = Color(0xFF14121A),
    text = Color(0xFFF0EDF7),
    muted = Color(0xFFB4AEC4),
    primary = Color(0xFF9A8CFF),
    primaryContainer = Color(0xFF332A5C),
    onPrimaryContainer = Color(0xFFE8E2FF),
    secondary = Color(0xFF5FD3C4),
    secondaryContainer = Color(0xFF173B36),
    onSecondaryContainer = Color(0xFFB8F5EC),
    tertiary = Color(0xFFFFB86B),
)

private val AmethystPalette = Palette(
    dark = true,
    background = Color(0xFF140B1B),
    surface = Color(0xFF1B1024),
    text = Color(0xFFF6ECFF),
    muted = Color(0xFFC4B2D6),
    primary = Color(0xFFE0A8FF),
    primaryContainer = Color(0xFF3D2452),
    onPrimaryContainer = Color(0xFFF6DCFF),
    secondary = Color(0xFFFF9BD1),
    secondaryContainer = Color(0xFF4A1F3C),
    onSecondaryContainer = Color(0xFFFFD9EC),
    tertiary = Color(0xFFFFD18A),
)

private val OceanPalette = Palette(
    dark = true,
    background = Color(0xFF06111A),
    surface = Color(0xFF0B1721),
    text = Color(0xFFE6F3FF),
    muted = Color(0xFFA3BACC),
    primary = Color(0xFF6FC9FF),
    primaryContainer = Color(0xFF12384F),
    onPrimaryContainer = Color(0xFFD9EEFF),
    secondary = Color(0xFF7FE3D0),
    secondaryContainer = Color(0xFF113B36),
    onSecondaryContainer = Color(0xFFC2F5EB),
    tertiary = Color(0xFFFFC97E),
)

private val ForestPalette = Palette(
    dark = true,
    background = Color(0xFF0A120D),
    surface = Color(0xFF101A14),
    text = Color(0xFFEAF5EC),
    muted = Color(0xFFAFC2B2),
    primary = Color(0xFF9BD87F),
    primaryContainer = Color(0xFF25401F),
    onPrimaryContainer = Color(0xFFDDF6D3),
    secondary = Color(0xFF8FD6C2),
    secondaryContainer = Color(0xFF173E35),
    onSecondaryContainer = Color(0xFFCBF3E7),
    tertiary = Color(0xFFF2C46D),
)

private val SandPalette = Palette(
    dark = false,
    background = Color(0xFFF7F1E6),
    surface = Color(0xFFFFFBF4),
    text = Color(0xFF241D14),
    muted = Color(0xFF6E6355),
    primary = Color(0xFF9C5A2C),
    primaryContainer = Color(0xFFFFDCC2),
    onPrimaryContainer = Color(0xFF3A1B00),
    secondary = Color(0xFF2F6F63),
    secondaryContainer = Color(0xFFD3EFE7),
    onSecondaryContainer = Color(0xFF07372F),
    tertiary = Color(0xFF7B5AA6),
)

private fun schemeFor(choice: ThemeChoice, systemDark: Boolean): ColorScheme = when (choice) {
    ThemeChoice.SAND -> SandPalette.toScheme()
    ThemeChoice.AMETHYST -> AmethystPalette.toScheme()
    ThemeChoice.OCEAN -> OceanPalette.toScheme()
    ThemeChoice.FOREST -> ForestPalette.toScheme()
    ThemeChoice.NOKK -> NokkPalette.toScheme()
    ThemeChoice.SYSTEM -> when {
        choice.isLight(systemDark) -> SandPalette.toScheme()
        else -> NokkPalette.toScheme()
    }
}

@Composable
fun NokkTheme(
    choice: ThemeChoice = ThemeChoice.SYSTEM,
    content: @Composable () -> Unit,
) {
    val systemDark = isSystemInDarkTheme()
    val context = LocalContext.current
    val dynamic = choice == ThemeChoice.SYSTEM && Build.VERSION.SDK_INT >= Build.VERSION_CODES.S
    val colors = when {
        dynamic -> if (systemDark) {
            dynamicDarkColorScheme(context)
        } else {
            dynamicLightColorScheme(context)
        }
        else -> schemeFor(choice, systemDark)
    }
    MaterialTheme(
        colorScheme = colors,
        shapes = NokkShapes,
        content = content,
    )
}
