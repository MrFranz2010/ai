package com.nokk.mobile.data

/** Provider AI supportati dal server, con le stesse etichette del pannello web. */
data class ProviderOption(
    val id: String,
    val label: String,
    val defaultModel: String,
    val keyOptional: Boolean = false,
)

/** Configurazione AI letta da `GET /api/config` (senza chiavi, che restano sul server). */
data class ProviderSettings(
    val provider: String = "",
    val model: String = "",
    val baseUrl: String = "",
    val configured: Boolean = false,
    val configuredProviders: Set<String> = emptySet(),
    val models: Map<String, String> = emptyMap(),
)

/** Esito di `POST /api/provider-test`. */
data class ProviderCheck(
    val message: String = "",
    val models: List<String> = emptyList(),
)

object Providers {
    val all = listOf(
        ProviderOption("openai", "OpenAI", "gpt-4o-mini"),
        ProviderOption("anthropic", "Anthropic", "claude-3-5-haiku-latest"),
        ProviderOption("google", "Google Gemini", "gemini-2.0-flash"),
        ProviderOption("openrouter", "OpenRouter gratuito", "openrouter/free"),
        ProviderOption("mistral", "Mistral AI", "mistral-small-latest"),
        ProviderOption("groq", "Groq", "llama-3.3-70b-versatile"),
        ProviderOption("deepseek", "DeepSeek", "deepseek-chat"),
        ProviderOption("xai", "xAI (Grok)", "grok-2-latest"),
        ProviderOption("ollama", "Ollama (locale)", "llama3.2", keyOptional = true),
        ProviderOption("custom", "API compatibile OpenAI", ""),
    )

    fun byId(id: String): ProviderOption? = all.firstOrNull { it.id == id }

    fun label(id: String): String = byId(id)?.label ?: id.ifBlank { "—" }

    /** Modello da proporre: quello salvato per il provider, altrimenti il default. */
    fun modelFor(provider: String, saved: Map<String, String> = emptyMap()): String {
        val option = byId(provider) ?: return ""
        if (provider == "openrouter") return option.defaultModel
        return saved[provider]?.trim()?.takeIf { it.isNotEmpty() } ?: option.defaultModel
    }

    /** Indirizzo API modificabile solo per un endpoint compatibile o Ollama. */
    fun needsBaseUrl(provider: String): Boolean = provider == "custom" || provider == "ollama"
}

private val MODEL_PATTERN = Regex("^[A-Za-z0-9._:/-]{1,120}$")

/** Null se il modulo si può inviare, altrimenti il messaggio da mostrare. */
fun providerFormProblem(
    provider: String,
    model: String,
    apiKey: String,
    configuredProviders: Set<String>,
): String? {
    val option = Providers.byId(provider) ?: return "Scegli un provider dall'elenco."
    if (!MODEL_PATTERN.matches(model.trim())) return "Inserisci un nome modello valido."
    if (provider == "openrouter" && model.trim() != "openrouter/free") {
        return "OpenRouter usa il router gratuito: il modello deve essere openrouter/free."
    }
    val hasKey = apiKey.isNotBlank() || provider in configuredProviders
    if (!option.keyOptional && !hasKey) {
        return "Inserisci la chiave API di ${option.label}."
    }
    return null
}
