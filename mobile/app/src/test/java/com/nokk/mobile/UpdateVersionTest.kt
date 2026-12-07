package com.nokk.mobile

import com.nokk.mobile.data.isNewerVersion
import com.nokk.mobile.data.releaseFromJson
import com.nokk.mobile.data.versionParts
import org.json.JSONObject
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

class UpdateVersionTest {
    @Test
    fun readsTheNumberFromATag() {
        assertEquals(listOf(1, 3), versionParts("mobile-v1.3"))
        assertEquals(listOf(2, 0, 1), versionParts("v2.0.1"))
        assertEquals(emptyList<Int>(), versionParts("ultima"))
    }

    @Test
    fun comparesSegmentsAsNumbers() {
        assertTrue(isNewerVersion("1.10", "1.9"))
        assertTrue(isNewerVersion("1.4", "1.3"))
        assertFalse(isNewerVersion("1.3", "1.3"))
        assertFalse(isNewerVersion("1.2", "1.3"))
        assertTrue(isNewerVersion("1.3.1", "1.3"))
        assertFalse(isNewerVersion("", "1.3"))
    }

    @Test
    fun picksTheApkAsset() {
        val json = JSONObject(
            """
            {
              "draft": false,
              "tag_name": "mobile-v1.4",
              "body": "Novità della 1.4",
              "html_url": "https://github.com/MrFranz2010/ai/releases/tag/mobile-v1.4",
              "assets": [
                {"name": "note.txt", "size": 5, "browser_download_url": "https://example.com/a.txt"},
                {
                  "name": "nokk-mobile-1.4.apk",
                  "size": 1234,
                  "browser_download_url": "https://example.com/nokk.apk",
                  "digest": "sha256:abcdef"
                }
              ]
            }
            """.trimIndent(),
        )
        val release = releaseFromJson(json)
        assertEquals("1.4", release?.versionName)
        assertEquals("https://example.com/nokk.apk", release?.apkUrl)
        assertEquals(1234L, release?.sizeBytes)
        assertEquals("abcdef", release?.sha256)
        assertEquals("Novità della 1.4", release?.notes)
    }

    @Test
    fun ignoresAReleaseWithoutApk() {
        val json = JSONObject(
            """{"draft": false, "tag_name": "mobile-v1.4", "assets": []}""",
        )
        assertNull(releaseFromJson(json))
    }

    @Test
    fun ignoresDrafts() {
        val json = JSONObject(
            """
            {"draft": true, "tag_name": "mobile-v1.4",
             "assets": [{"name": "a.apk", "browser_download_url": "https://example.com/a.apk"}]}
            """.trimIndent(),
        )
        assertNull(releaseFromJson(json))
    }
}
