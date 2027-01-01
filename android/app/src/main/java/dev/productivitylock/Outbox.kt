package dev.productivitylock

import org.json.JSONArray
import org.json.JSONObject
import java.io.File
import java.nio.file.Files
import java.nio.file.StandardCopyOption.REPLACE_EXISTING
import java.util.concurrent.atomic.AtomicBoolean

/**
 * What was done on the phone and has not reached the PC yet, oldest first: {"id", "at", "path", "body"}. An entry leaves
 * only once the PC has taken it over or the user throws it away. One the PC refused carries "error" and waits for the user.
 */
class Outbox(private val file: File) {
    private val flushing = AtomicBoolean(false)

    @Synchronized
    fun all(): List<JSONObject> {
        if (!file.exists()) return emptyList()
        val list = runCatching { JSONArray(file.readText()) }.getOrElse {
            file.copyTo(File(file.path + ".broken"), overwrite = true) // Never written over: it holds what somebody wrote.
            return emptyList()
        }
        return (0 until list.length()).map { list.getJSONObject(it) }
    }

    @Synchronized
    private fun save(entries: List<JSONObject>) {
        file.parentFile?.mkdirs()
        val temp = File(file.path + ".tmp")
        temp.writeText(JSONArray(entries).toString())
        Files.move(temp.toPath(), file.toPath(), REPLACE_EXISTING)
    }

    @Synchronized
    fun add(entry: JSONObject) {
        require(entry.getString("id").isNotEmpty() && entry.getString("path").startsWith("/"))
        entry.getDouble("at")
        entry.getJSONObject("body")
        save(all().filter { it.getString("id") != entry.getString("id") } + entry)
    }

    @Synchronized
    fun remove(id: String) = save(all().filter { it.getString("id") != id })

    @Synchronized
    private fun mark(id: String, marks: JSONObject) = save(all().onEach { entry ->
        if (entry.getString("id") == id) marks.keys().forEach { entry.put(it, marks.get(it)) }
    })

    private fun next(now: Long) = all().firstOrNull { !it.has("error") && it.optLong("retry_at") <= now }

    fun hasDue(now: Long = System.currentTimeMillis()) = next(now) != null

    /** Sends what is due, one by one; [send] answers null when the PC is gone. Returns whether the PC took anything. */
    fun flush(now: () -> Long = System::currentTimeMillis, send: (JSONObject) -> JSONObject?): Boolean {
        if (!flushing.compareAndSet(false, true)) return false
        var changed = false
        try {
            while (true) {
                val entry = next(now()) ?: break
                val answer = send(entry) ?: break
                val id = entry.getString("id")
                when (answer.optString("result")) {
                    "ok" -> remove(id)
                    // Claude is not there to read the note: not every few seconds again.
                    "retry" -> mark(id, JSONObject().put("retry_at", now() + RETRY_MS))
                    else -> mark(id, JSONObject().put("error", answer.optString("error", "Nicht übernommen")).apply {
                        if (answer.has("confirm")) put("confirm", answer.getString("confirm"))
                    })
                }
                changed = true
            }
        } finally {
            flushing.set(false)
        }
        return changed
    }

    companion object {
        const val RETRY_MS = 5 * 60_000L
    }
}
