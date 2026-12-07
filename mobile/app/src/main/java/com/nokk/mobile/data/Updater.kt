package com.nokk.mobile.data

import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import okhttp3.OkHttpClient
import okhttp3.Request
import org.json.JSONObject
import java.io.File
import java.security.MessageDigest
import java.util.concurrent.TimeUnit

/** Un aggiornamento pubblicato: versione, note e file APK da scaricare. */
data class AppRelease(
    val versionName: String,
    val notes: String = "",
    val apkUrl: String = "",
    val sizeBytes: Long = 0L,
    val sha256: String = "",
    val pageUrl: String = "",
)

/**
 * Confronto tra versioni scritte come "1.3", "1.10.2" o "mobile-v1.3".
 * Ogni segmento è un numero: 1.10 è più recente di 1.9.
 */
fun versionParts(value: String): List<Int> {
    val match = Regex("""(\d+(?:\.\d+)*)$""").find(value.trim()) ?: return emptyList()
    return match.value.split(".").mapNotNull { it.toIntOrNull() }
}

fun isNewerVersion(latest: String, current: String): Boolean {
    val new = versionParts(latest)
    val old = versionParts(current)
    if (new.isEmpty() || old.isEmpty()) return false
    for (index in 0 until maxOf(new.size, old.size)) {
        val left = new.getOrElse(index) { 0 }
        val right = old.getOrElse(index) { 0 }
        if (left != right) return left > right
    }
    return false
}

/** Legge la risposta di GitHub (release più recente) e sceglie l'APK. */
fun releaseFromJson(json: JSONObject): AppRelease? {
    if (json.optBoolean("draft")) return null
    val tag = json.optString("tag_name")
    val version = versionParts(tag).joinToString(".")
    if (version.isBlank()) return null
    val assets = json.optJSONArray("assets") ?: return null
    var apk: JSONObject? = null
    for (index in 0 until assets.length()) {
        val asset = assets.optJSONObject(index) ?: continue
        if (asset.optString("name").endsWith(".apk", ignoreCase = true)) {
            apk = asset
            break
        }
    }
    val chosen = apk ?: return null
    val url = chosen.optString("browser_download_url")
    if (url.isBlank()) return null
    val digest = chosen.optString("digest")
    return AppRelease(
        versionName = version,
        notes = json.optString("body").trim(),
        apkUrl = url,
        sizeBytes = chosen.optLong("size"),
        sha256 = digest.removePrefix("sha256:").ifBlank { chosen.optString("sha256") },
        pageUrl = json.optString("html_url"),
    )
}

/**
 * Controlla il canale di aggiornamento e scarica l'APK, verificando dimensione
 * e SHA-256 quando il canale li dichiara. Il file finisce in cache: se il
 * download non è integro viene eliminato e l'installazione non parte.
 */
class AppUpdater(
    private val client: OkHttpClient = OkHttpClient.Builder()
        .connectTimeout(15, TimeUnit.SECONDS)
        .readTimeout(60, TimeUnit.SECONDS)
        .build(),
) {
    suspend fun latest(channel: String): AppRelease? = withContext(Dispatchers.IO) {
        val request = Request.Builder()
            .url(channel)
            .header("Accept", "application/vnd.github+json")
            .header("User-Agent", "NOKK-Mobile-Updater")
            .build()
        client.newCall(request).execute().use { response ->
            if (response.code == 404) return@withContext null
            if (!response.isSuccessful) {
                throw IllegalStateException("Controllo aggiornamenti non riuscito (${response.code}).")
            }
            val body = response.body?.string().orEmpty()
            releaseFromJson(JSONObject(body))
        }
    }

    /** Scarica l'APK in [destination] e restituisce il file verificato. */
    suspend fun download(
        release: AppRelease,
        destination: File,
        onProgress: (Int) -> Unit,
    ): File = withContext(Dispatchers.IO) {
        destination.parentFile?.mkdirs()
        val request = Request.Builder()
            .url(release.apkUrl)
            .header("User-Agent", "NOKK-Mobile-Updater")
            .build()
        val digest = MessageDigest.getInstance("SHA-256")
        client.newCall(request).execute().use { response ->
            if (!response.isSuccessful) {
                throw IllegalStateException("Download non riuscito (${response.code}).")
            }
            val body = response.body ?: throw IllegalStateException("Download vuoto.")
            val total = body.contentLength().takeIf { it > 0 } ?: release.sizeBytes
            var written = 0L
            body.byteStream().use { input ->
                destination.outputStream().use { output ->
                    val buffer = ByteArray(64 * 1024)
                    while (true) {
                        val read = input.read(buffer)
                        if (read <= 0) break
                        output.write(buffer, 0, read)
                        digest.update(buffer, 0, read)
                        written += read
                        if (total > 0) {
                            onProgress(((written * 100) / total).toInt().coerceIn(0, 100))
                        }
                    }
                    output.flush()
                }
            }
            if (release.sizeBytes > 0 && written != release.sizeBytes) {
                destination.delete()
                throw IllegalStateException("APK incompleto: riprova il download.")
            }
            if (release.sha256.isNotBlank()) {
                val hash = digest.digest().joinToString("") { "%02x".format(it) }
                if (!hash.equals(release.sha256, ignoreCase = true)) {
                    destination.delete()
                    throw IllegalStateException("APK corrotto: firma del file diversa.")
                }
            }
            onProgress(100)
            destination
        }
    }
}
