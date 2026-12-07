package com.nokk.mobile

import com.nokk.mobile.ui.ThemeChoice
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

class ThemeChoiceTest {
    @Test
    fun knownIdsRoundTrip() {
        for (theme in ThemeChoice.values()) {
            assertEquals(theme, ThemeChoice.fromId(theme.id))
        }
    }

    @Test
    fun unknownOrMissingIdFallsBackToSystem() {
        assertEquals(ThemeChoice.SYSTEM, ThemeChoice.fromId(null))
        assertEquals(ThemeChoice.SYSTEM, ThemeChoice.fromId(""))
        assertEquals(ThemeChoice.SYSTEM, ThemeChoice.fromId("tema-inventato"))
    }

    @Test
    fun idsAreUnique() {
        val ids = ThemeChoice.values().map { it.id }
        assertEquals(ids.size, ids.toSet().size)
    }

    @Test
    fun sandIsAlwaysLight() {
        assertTrue(ThemeChoice.SAND.isLight(systemDark = true))
        assertTrue(ThemeChoice.SAND.isLight(systemDark = false))
    }

    @Test
    fun systemFollowsThePhone() {
        assertTrue(ThemeChoice.SYSTEM.isLight(systemDark = false))
        assertFalse(ThemeChoice.SYSTEM.isLight(systemDark = true))
    }

    @Test
    fun fixedDarkThemesStayDark() {
        for (theme in listOf(ThemeChoice.NOKK, ThemeChoice.AMETHYST, ThemeChoice.OCEAN, ThemeChoice.FOREST)) {
            assertFalse(theme.label, theme.isLight(systemDark = false))
        }
    }
}
