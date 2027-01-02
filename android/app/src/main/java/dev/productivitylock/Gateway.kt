package dev.productivitylock

import android.content.Context
import android.net.Uri
import android.os.SystemClock
import android.webkit.WebResourceRequest
import android.webkit.WebResourceResponse
import org.json.JSONArray
import org.json.JSONObject
import java.io.File
import java.net.HttpURLConnection
import java.net.URL
import java.util.concurrent.atomic.AtomicBoolean
import kotlin.concurrent.thread

/**
 * Stands between the pages and the PC. Pages come from the copy on the phone, data from the PC or, without it, from its
 * last answer; what is done meanwhile waits in the [Outbox]. Everything goes to the paired PC only, and the page reaches
 * the phone's side through plain requests to /offline/…, so there is still no JavaScript bridge. One thing is also read
 * elsewhere: without the PC the AI news come from the Pi that writes them, at the address the PC named.
 */
object Gateway {
    private const val CONNECT_MS = 4_000
    private const val READ_MS = 15_000
    private const val SYNC_READ_MS = 90_000 // Claude may be reading a note.
    private const val OFFLINE_PAUSE_MS = 15_000L
    private const val COPY_EVERY_MS = 10 * 60_000L
    private val DATA = setOf("/status", "/papers/data", "/termine/data", "/news/data", "/offline/days")
    private val COPIED = listOf("/offline/days", "/papers/data", "/termine/data", "/news/data")

    class Reply(val code: Int, val body: ByteArray)

    private var outbox: Outbox? = null
    private var copy: PageCopy? = null

    private fun dir(context: Context) = File(context.applicationContext.filesDir, "offline")

    @Synchronized
    fun outbox(context: Context) = outbox ?: Outbox(File(dir(context), "outbox.json")).also { outbox = it }

    @Synchronized
    private fun copy(context: Context) = copy ?: PageCopy(dir(context)).also { copy = it }

    /** Another PC: its pages and answers are not ours. What was written on the phone stays. */
    fun forget(context: Context) {
        copy(context).clear()
        copiedAt = null
        offlineUntil = 0
        piRestsUntil = 0
    }

    // --- The PC ---------------------------------------------------------------------------------

    @Volatile private var offlineUntil = 0L

    /** One request to the PC; null when it cannot be reached. Blocks. */
    private fun ask(context: Context, path: String, body: String? = null, readMs: Int = READ_MS): Reply? = try {
        val connection = URL("${StatusStore.address(context)}$path").openConnection() as HttpURLConnection
        connection.connectTimeout = CONNECT_MS
        connection.readTimeout = readMs
        connection.instanceFollowRedirects = false
        connection.setRequestProperty("Authorization", "Bearer ${StatusStore.token(context)}")
        try {
            if (body != null) {
                connection.doOutput = true
                connection.setRequestProperty("Content-Type", "application/json")
                connection.outputStream.use { it.write(body.toByteArray()) }
            }
            val code = connection.responseCode
            val stream = if (code >= 400) connection.errorStream else connection.inputStream
            offlineUntil = 0
            Reply(code, stream?.use { it.readBytes() } ?: ByteArray(0))
        } finally {
            connection.disconnect()
        }
    } catch (error: Exception) {
        offlineUntil = SystemClock.elapsedRealtime() + OFFLINE_PAUSE_MS
        null
    }

    /** Data from the PC, kept for later. A new status also goes to the lock. */
    fun load(context: Context, key: String, path: String = key, readMs: Int = READ_MS): Reply? {
        val reply = ask(context, path, readMs = readMs) ?: return null
        if (reply.code == 200) {
            copy(context).keep(key, reply.body)
            if (key == "/status") StatusStore.accept(context, reply.body.decodeToString())
        }
        return reply
    }

    // --- The Pi with the AI news ----------------------------------------------------------------

    @Volatile private var piRestsUntil = 0L

    /** Kept apart from the PC's answers, which also know what was read. */
    private fun piKey(day: String?) = "pi:/news/data" + (day?.let { "?day=$it" } ?: "")

    /** One briefing of the Pi, kept for later. It gets no token: it is not the PC. Blocks. */
    private fun askPi(context: Context, day: String?): Boolean {
        val server = News.piAddress(StatusStore.cached(context)) ?: return false
        return runCatching {
            val connection = URL("$server/news/data" + (day?.let { "?day=$it" } ?: "")).openConnection() as HttpURLConnection
            connection.connectTimeout = CONNECT_MS
            connection.readTimeout = READ_MS
            connection.instanceFollowRedirects = false
            try {
                if (connection.responseCode != 200) return false
                copy(context).keep(piKey(day), connection.inputStream.use { it.readBytes() })
                true
            } finally {
                connection.disconnect()
            }
        }.getOrDefault(false)
    }

    private fun newsWithoutPc(context: Context, day: String?, refresh: Boolean): PageCopy.Answer? {
        if (day != null && !LockRules.isDate(day)) return null
        if (refresh || SystemClock.elapsedRealtime() >= piRestsUntil) {
            val reached = askPi(context, null)
            piRestsUntil = SystemClock.elapsedRealtime() + if (reached) COPY_EVERY_MS else OFFLINE_PAUSE_MS
        }
        val copy = copy(context)
        fun kept() = News.pick(
            day, copy.answer("/news/data"), copy.answer(piKey(null)),
            day?.let { copy.answer("/news/data?day=$it") }, day?.let { copy.answer(piKey(it)) },
        )
        return kept() ?: if (day != null && askPi(context, day)) kept() else null
    }

    // --- Keeping both sides alike ---------------------------------------------------------------

    private val syncing = AtomicBoolean(false)
    @Volatile private var copiedAt: Long? = null

    /** Hands in what waits, then fetches the state and, now and then, the copy. Blocks. False without the PC. */
    fun sync(context: Context, force: Boolean = false): Boolean {
        if (!StatusStore.isConfigured(context)) return false
        if (!syncing.compareAndSet(false, true)) return true
        try {
            val sent = outbox(context).flush { entry -> send(context, entry) }
            if (load(context, "/status")?.code != 200) return false
            val now = SystemClock.elapsedRealtime()
            if (force || sent || copiedAt.let { it == null || now - it > COPY_EVERY_MS }) {
                copiedAt = now // Also when it fails: a PC without these files must not be asked with every poll.
                refreshCopy(context)
            }
            return true
        } finally {
            syncing.set(false)
        }
    }

    private fun send(context: Context, entry: JSONObject): JSONObject? {
        val body = JSONObject()
        for (key in listOf("id", "at", "path", "body")) body.put(key, entry.get(key))
        val reply = ask(context, "/sync", body.toString(), SYNC_READ_MS) ?: return null
        // 400: the PC will never understand it, and it must not hold up the rest. Anything else may pass.
        if (reply.code != 200 && reply.code != 400) return null
        return runCatching { JSONObject(reply.body.decodeToString()) }.getOrNull()
    }

    private fun refreshCopy(context: Context) {
        val reply = ask(context, "/offline/files")?.takeIf { it.code == 200 } ?: return
        val files = runCatching { JSONObject(reply.body.decodeToString()).getJSONObject("files") }.getOrNull() ?: return
        copy(context).update(files) { path -> ask(context, path)?.takeIf { it.code == 200 }?.body }
        for (path in COPIED) load(context, path) ?: return
    }

    private fun syncSoon(context: Context) {
        val due = outbox(context).hasDue() || copiedAt.let { it == null || SystemClock.elapsedRealtime() - it > COPY_EVERY_MS }
        if (due && !syncing.get()) thread { sync(context) }
    }

    // --- The pages ------------------------------------------------------------------------------

    /** Answers a request of the checklist page; null leaves it to the WebView. Runs on a thread of the WebView. */
    fun intercept(context: Context, request: WebResourceRequest, denied: () -> Unit): WebResourceResponse? {
        if (request.method != "GET" || !StatusStore.sameServer(request.url, StatusStore.address(context))) return null
        val path = request.url.path.orEmpty()
        return when {
            path == "/offline/outbox" -> json(200, JSONArray(outbox(context).all()).toString())
            path == "/offline/add" -> change {
                outbox(context).add(JSONObject(Uri.decode(header(request, "X-Plock-Entry"))))
                SyncJob.ensure(context)
            }
            path == "/offline/remove" -> change { outbox(context).remove(request.url.getQueryParameter("id").orEmpty()) }
            path in DATA -> data(context, request.url, path, denied)
            else -> copy(context).page(path)?.let { respond(200, it.type, it.body) }
        }
    }

    private fun header(request: WebResourceRequest, name: String) =
        request.requestHeaders.entries.firstOrNull { it.key.equals(name, ignoreCase = true) }?.value.orEmpty()

    private fun change(action: () -> Unit) =
        if (runCatching(action).isSuccess) json(200, "{}") else json(500, """{"error":"Nicht gespeichert"}""")

    private fun data(context: Context, url: Uri, path: String, denied: () -> Unit): WebResourceResponse {
        val day = url.getQueryParameter("day")
        val key = if (day == null) path else "$path?day=${Uri.encode(day)}"
        val refresh = url.getQueryParameter("refresh") == "1"
        // While the PC is off, not every poll of the page waits for it.
        val reply = if (refresh || SystemClock.elapsedRealtime() >= offlineUntil) {
            load(context, key, if (refresh) "$key?refresh=1" else key)
        } else null
        if (reply != null) {
            if (reply.code == 401 || reply.code == 403) denied() else syncSoon(context)
            return respond(reply.code, JSON, reply.body, mapOf("X-Plock-At" to (System.currentTimeMillis() / 1000).toString()))
        }
        val kept = (if (path == "/news/data") newsWithoutPc(context, day, refresh) else copy(context).answer(key))
            ?: return json(503, """{"error":"Ohne PC noch nicht auf dem Handy"}""", mapOf("X-Plock-Offline" to "1"))
        return respond(200, JSON, kept.body, mapOf("X-Plock-Offline" to "1", "X-Plock-At" to (kept.savedAt / 1000).toString()))
    }

    private const val JSON = "application/json; charset=utf-8"

    private fun json(code: Int, body: String, headers: Map<String, String> = emptyMap()) =
        respond(code, JSON, body.toByteArray(), headers)

    private fun respond(code: Int, type: String, body: ByteArray, headers: Map<String, String> = emptyMap()) =
        WebResourceResponse(type.substringBefore(';'), if ("charset" in type) "utf-8" else null, code,
            if (code == 200) "OK" else "Error", headers + ("Cache-Control" to "no-store"), body.inputStream())
}
