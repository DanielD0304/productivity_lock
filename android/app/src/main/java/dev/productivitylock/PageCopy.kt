package dev.productivitylock

import org.json.JSONObject
import java.io.File
import java.nio.file.Files
import java.nio.file.StandardCopyOption.REPLACE_EXISTING
import java.security.MessageDigest

/** The pages and the last answers of the PC as files, so the app opens without it. No Android in here, for the tests. */
class PageCopy(private val dir: File) {
    class Page(val type: String, val body: ByteArray)
    class Answer(val body: ByteArray, val savedAt: Long)

    private val web = File(dir, "web")
    private val data = File(dir, "data")
    private val index = File(dir, "files.json")

    private fun readIndex(): JSONObject? = runCatching { JSONObject(index.readText()) }.getOrNull()

    /** A page, script or style of the copy; null for anything the copy does not have. */
    fun page(path: String): Page? {
        val entry = readIndex()?.optJSONObject(path) ?: return null
        return runCatching { Page(entry.getString("type"), File(web, entry.getString("hash")).readBytes()) }.getOrNull()
    }

    /**
     * Takes over the files of the PC. [load] fetches one by its path. Only when all of them are here does the new set
     * replace the old one, so a lost connection never leaves a page with the scripts of another version.
     */
    fun update(files: JSONObject, load: (String) -> ByteArray?): Boolean {
        web.mkdirs()
        val paths = files.keys().asSequence().toList()
        val hashes = paths.map { files.getJSONObject(it).getString("hash") }
        if (paths.isEmpty() || !hashes.all(HASH::matches)) return false
        for ((path, hash) in paths.zip(hashes)) {
            if (File(web, hash).exists()) continue
            val body = load(path) ?: return false
            if (hash(body) != hash) return false
            write(File(web, hash), body)
        }
        write(index, files.toString().toByteArray())
        web.listFiles()?.filter { it.name !in hashes }?.forEach { it.delete() }
        return true
    }

    fun keep(key: String, body: ByteArray) {
        data.mkdirs()
        write(File(data, hash(key.toByteArray())), body)
    }

    fun answer(key: String): Answer? {
        val file = File(data, hash(key.toByteArray()))
        return runCatching { Answer(file.readBytes(), file.lastModified()) }.getOrNull()
    }

    fun clear() {
        web.deleteRecursively()
        data.deleteRecursively()
        index.delete()
    }

    private fun write(file: File, body: ByteArray) {
        val temp = File.createTempFile("new", null, dir.apply { mkdirs() })
        temp.writeBytes(body)
        Files.move(temp.toPath(), file.toPath(), REPLACE_EXISTING)
    }

    companion object {
        private val HASH = Regex("[a-f0-9]{64}")
        fun hash(body: ByteArray): String =
            MessageDigest.getInstance("SHA-256").digest(body).joinToString("") { "%02x".format(it) }
    }
}
