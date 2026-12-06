package com.nokk.mobile

import com.nokk.mobile.data.normaliseBaseUrl
import org.junit.Assert.assertEquals
import org.junit.Test

class BaseUrlTest {
    @Test
    fun addsHttpToALanAddress() {
        assertEquals("http://192.168.1.10:8000", normaliseBaseUrl("192.168.1.10:8000"))
    }

    @Test
    fun keepsHttpsAndRemovesTrailingSlash() {
        assertEquals("https://nokk.example.com", normaliseBaseUrl("https://nokk.example.com/"))
    }

    @Test
    fun handlesUppercaseScheme() {
        assertEquals("HTTPS://nokk.example.com", normaliseBaseUrl(" HTTPS://nokk.example.com "))
    }

    @Test
    fun emptyStaysEmpty() {
        assertEquals("", normaliseBaseUrl("   "))
    }
}
