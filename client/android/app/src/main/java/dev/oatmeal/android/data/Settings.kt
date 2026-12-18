package dev.oatmeal.android.data

import android.content.Context
import androidx.core.content.edit
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow

data class ServerSettings(val url: String, val token: String, val language: String = "auto") {
    companion object {
        const val DEFAULT_URL = "http://fractal:8765"
    }
}

class SettingsStore(context: Context) {
    private val prefs = context.getSharedPreferences("oatmeal", Context.MODE_PRIVATE)
    private val _settings = MutableStateFlow(load())
    val settings: StateFlow<ServerSettings> = _settings.asStateFlow()

    fun current(): ServerSettings = _settings.value

    fun save(s: ServerSettings) {
        val clean = ServerSettings(
            url = s.url.trim().ifEmpty { ServerSettings.DEFAULT_URL },
            token = s.token.trim(),
            language = s.language.ifBlank { "auto" },
        )
        prefs.edit {
            putString(KEY_URL, clean.url)
            putString(KEY_TOKEN, clean.token)
            putString(KEY_LANGUAGE, clean.language)
        }
        _settings.value = clean
    }

    private fun load() = ServerSettings(
        url = prefs.getString(KEY_URL, null) ?: ServerSettings.DEFAULT_URL,
        token = prefs.getString(KEY_TOKEN, null) ?: "",
        language = prefs.getString(KEY_LANGUAGE, null) ?: "auto",
    )

    private companion object {
        const val KEY_URL = "server_url"
        const val KEY_TOKEN = "token"
        const val KEY_LANGUAGE = "language"
    }
}

/** Transcript languages offered in Settings: label to the code the server takes. */
val LANGUAGES = listOf(
    "Auto" to "auto",
    "English" to "en",
    "Spanish" to "es",
    "French" to "fr",
    "German" to "de",
    "Portuguese" to "pt",
    "Italian" to "it",
    "Dutch" to "nl",
    "Japanese" to "ja",
    "Chinese" to "zh",
    "Korean" to "ko",
    "Hindi" to "hi",
)
