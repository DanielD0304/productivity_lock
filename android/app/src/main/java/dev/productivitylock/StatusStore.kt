package dev.productivitylock

import android.content.Context
import android.net.Uri
import org.json.JSONObject
import java.net.HttpURLConnection
import java.net.URL

/** Connection settings and the last status the PC sent; the phone decides from this when the PC is off. */
object StatusStore {
    private const val PREFS = "lock"
    private const val TIMEOUT_MS = 4000

    private fun prefs(context: Context) = context.getSharedPreferences(PREFS, Context.MODE_PRIVATE)

    fun address(context: Context): String = prefs(context).getString("address", "") ?: ""
    fun token(context: Context): String = prefs(context).getString("token", "") ?: ""
    fun isConfigured(context: Context) = address(context).isNotEmpty() && token(context).isNotEmpty()

    fun normalizeAddress(raw: String): String {
        var address = raw.trim().trimEnd('/')
        if (address.isEmpty()) return ""
        if (!address.startsWith("http://") && !address.startsWith("https://")) address = "http://$address"
        if (Uri.parse(address).port == -1) address += ":47616"
        return address
    }

    /** Same scheme, host and port; a prefix test would let "http://100.1.2.3:47616@evil.example" through. */
    fun sameServer(url: Uri, address: String): Boolean {
        val server = Uri.parse(address)
        return url.scheme == server.scheme && url.host.equals(server.host, ignoreCase = true) &&
            effectivePort(url) == effectivePort(server)
    }

    private fun effectivePort(uri: Uri): Int = when {
        uri.port != -1 -> uri.port
        uri.scheme == "https" -> 443
        else -> 80
    }

    /** Tailscale hands out addresses from 100.64.0.0/10. */
    fun isTailscaleAddress(host: String): Boolean {
        val parts = host.split('.').map { it.toIntOrNull() ?: return false }
        return parts.size == 4 && parts[0] == 100 && parts[1] in 64..127 && parts.all { it in 0..255 }
    }

    fun save(context: Context, address: String, token: String) {
        prefs(context).edit()
            .putString("address", normalizeAddress(address))
            .putString("token", token.trim())
            .remove("status")
            .apply()
    }

    // Parsed once per stored answer: the accessibility service asks on every window change.
    private var parsedFrom: String? = null
    private var parsed: JSONObject? = null
    private var parsedRules = LockRules()

    @Synchronized
    fun cached(context: Context): JSONObject? {
        val raw = prefs(context).getString("status", null)
        if (raw != parsedFrom) {
            parsedFrom = raw
            parsed = raw?.let { runCatching { JSONObject(it) }.getOrNull() }
            parsedRules = readRules(parsed)
        }
        return parsed
    }

    /** What is open according to the last answer; without one everything is locked. */
    @Synchronized
    fun rules(context: Context): LockRules {
        cached(context)
        return parsedRules
    }

    /** Asks the PC; on success the answer becomes the new cached status. Blocks, so never call it on the UI thread. */
    fun fetch(context: Context): JSONObject? {
        if (!isConfigured(context)) return null
        return try {
            val connection = URL("${address(context)}/status").openConnection() as HttpURLConnection
            connection.connectTimeout = TIMEOUT_MS
            connection.readTimeout = TIMEOUT_MS
            connection.setRequestProperty("Authorization", "Bearer ${token(context)}")
            try {
                if (connection.responseCode != 200) return null
                val body = connection.inputStream.bufferedReader().use { it.readText() }
                val status = JSONObject(body)
                prefs(context).edit().putString("status", body).apply()
                status
            } finally {
                connection.disconnect()
            }
        } catch (error: Exception) {
            null
        }
    }

    /** "earned" is the state before the night lock, which the phone adds itself by its own clock. */
    fun readRules(status: JSONObject?): LockRules {
        if (status == null) return LockRules()
        // A PC from before the stages only says "unlocked".
        val unlocked = status.optBoolean("unlocked")
        val earned = status.optJSONObject("earned")
        val phone = status.optJSONObject("phone")
        val stages = status.optJSONArray("stages")
        return LockRules(
            day = status.optString("day"),
            rolloverHour = status.optInt("rollover_hour", 4),
            all = earned?.optBoolean("all") ?: unlocked,
            rest = earned?.optBoolean("rest") ?: unlocked,
            sites = strings(earned, "sites").orEmpty(),
            apps = strings(earned, "apps").orEmpty(),
            stages = (0 until (stages?.length() ?: 0)).mapNotNull { stages?.optJSONObject(it) }
                .filter { it.optBoolean("open") }.map { it.optString("name") },
            night = status.optJSONObject("night")?.let(::readNight),
            away = listOf("current", "planned").mapNotNull { readAway(status.optJSONObject("away")?.optJSONObject(it)) },
            blockedApps = strings(phone, "blocked_apps") ?: LockRules.DEFAULT_BLOCKED,
            gameApps = strings(phone, "game_apps") ?: LockRules.DEFAULT_GAMES,
            blockedSites = strings(phone, "blocked_sites") ?: LockRules.DEFAULT_SITES,
        )
    }

    private fun readNight(night: JSONObject): LockRules.Night? {
        val until = night.optString("until")
        return LockRules.Night(
            LockRules.minutes(night.optString("from")) ?: return null, LockRules.minutes(until) ?: return null,
            until, strings(night, "skip").orEmpty(),
        )
    }

    private fun readAway(period: JSONObject?): LockRules.Away? {
        val from = period?.optString("from").orEmpty()
        val openUntil = period?.optString("open_until").orEmpty() // JSON null, when no day opens the sites, reads as "null".
        if (!LockRules.isDate(from) || !LockRules.isDate(openUntil)) return null
        return LockRules.Away(from, openUntil, period?.optDouble("active_from", 0.0) ?: 0.0)
    }

    private fun strings(parent: JSONObject?, key: String): Set<String>? {
        val list = parent?.optJSONArray(key) ?: return null
        return (0 until list.length()).map { list.optString(it) }.toSet()
    }

    /** The blocked site an address bar shows, if any: "m.instagram.com/p/x" matches "instagram.com". */
    fun blockedSite(addressBar: String?, sites: Set<String>): String? {
        val text = addressBar?.trim()?.lowercase() ?: return null
        if (text.isEmpty() || text.contains(' ')) return null // A search, not an address.
        val host = text.substringAfter("://").substringBefore('/').substringBefore('?')
            .substringBefore('#').substringBefore(':')
        return sites.firstOrNull { host == it || host.endsWith(".$it") }
    }
}
