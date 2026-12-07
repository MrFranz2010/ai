package com.nokk.mobile

import com.nokk.mobile.data.Providers
import com.nokk.mobile.data.providerFormProblem
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

class ProviderSettingsTest {
    @Test
    fun catalogCoversTheServerProviders() {
        val ids = Providers.all.map { it.id }.toSet()
        assertEquals(
            setOf(
                "openai", "anthropic", "google", "openrouter", "mistral",
                "groq", "deepseek", "xai", "ollama", "custom",
            ),
            ids,
        )
        assertEquals(Providers.all.size, ids.size)
    }

    @Test
    fun modelDefaultsFollowTheProvider() {
        assertEquals("gpt-4o-mini", Providers.modelFor("openai"))
        assertEquals("", Providers.modelFor("unknown"))
        assertEquals("claude-3-5-haiku-latest", Providers.modelFor("anthropic"))
    }

    @Test
    fun savedModelWinsButOpenRouterStaysFree() {
        assertEquals("mixtral-8x7b", Providers.modelFor("mistral", mapOf("mistral" to "mixtral-8x7b")))
        assertEquals(
            "openrouter/free",
            Providers.modelFor("openrouter", mapOf("openrouter" to "altro/modello")),
        )
    }

    @Test
    fun baseUrlIsEditableOnlyForCompatibleEndpoints() {
        assertTrue(Providers.needsBaseUrl("custom"))
        assertTrue(Providers.needsBaseUrl("ollama"))
        assertFalse(Providers.needsBaseUrl("openai"))
    }

    @Test
    fun validFormsPass() {
        assertNull(providerFormProblem("openai", "gpt-4o-mini", "sk-test", emptySet()))
        assertNull(providerFormProblem("ollama", "llama3.2", "", emptySet()))
        assertNull(providerFormProblem("openai", "gpt-4o-mini", "", setOf("openai")))
    }

    @Test
    fun invalidFormsExplainWhy() {
        assertEquals("Scegli un provider dall'elenco.", providerFormProblem("boh", "m", "k", emptySet()))
        assertEquals(
            "Inserisci un nome modello valido.",
            providerFormProblem("openai", "modello con spazi", "k", emptySet()),
        )
        assertEquals(
            "OpenRouter usa il router gratuito: il modello deve essere openrouter/free.",
            providerFormProblem("openrouter", "gpt-4o-mini", "k", emptySet()),
        )
        assertEquals(
            "Inserisci la chiave API di OpenAI.",
            providerFormProblem("openai", "gpt-4o-mini", "", emptySet()),
        )
    }
}
