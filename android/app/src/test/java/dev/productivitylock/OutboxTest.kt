package dev.productivitylock

import org.json.JSONObject
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Rule
import org.junit.Test
import org.junit.rules.TemporaryFolder
import java.io.File

class OutboxTest {
    @get:Rule val folder = TemporaryFolder()
    private val file get() = File(folder.root, "sub/outbox.json")
    private val ok = JSONObject("""{"result":"ok"}""")

    private fun entry(id: String) = JSONObject().put("id", id).put("at", 1.5).put("path", "/todos").put("body", JSONObject())
    private fun Outbox.ids() = all().map { it.getString("id") }

    @Test
    fun keepsTheOrderOverARestart() {
        Outbox(file).apply { add(entry("a")); add(entry("b")); add(entry("a")) }
        assertEquals(listOf("b", "a"), Outbox(file).ids())
    }

    @Test
    fun sendsInOrderAndStopsWithoutThePc() {
        val outbox = Outbox(file).apply { listOf("a", "b", "c").forEach { add(entry(it)) } }
        val sent = mutableListOf<String>()
        assertTrue(outbox.flush { sent += it.getString("id"); if (sent.size < 3) ok else null })
        assertEquals(listOf("a", "b", "c"), sent)
        assertEquals(listOf("c"), outbox.ids())
        assertFalse(outbox.flush { null })
    }

    @Test
    fun aRefusedEntryStaysWithItsReasonAndDoesNotHoldUpTheRest() {
        val outbox = Outbox(file).apply { add(entry("a")); add(entry("b")) }
        outbox.flush { if (it.getString("id") == "a") JSONObject("""{"result":"refused","error":"Zu dünn","confirm":"dispute"}""") else ok }
        val left = outbox.all().single()
        assertEquals(listOf("a", "Zu dünn", "dispute"), listOf("id", "error", "confirm").map(left::getString))
        assertFalse(outbox.hasDue())
    }

    @Test
    fun withoutClaudeTheNoteWaitsAWhile() {
        val outbox = Outbox(file).apply { add(entry("a")) }
        outbox.flush({ 1000 }) { JSONObject("""{"result":"retry"}""") }
        assertFalse(outbox.hasDue(1000 + Outbox.RETRY_MS - 1))
        assertTrue(outbox.hasDue(1000 + Outbox.RETRY_MS))
    }

    @Test
    fun whatIsAddedWhileSendingIsSentToo() {
        val outbox = Outbox(file).apply { add(entry("a")) }
        outbox.flush { if (it.getString("id") == "a") outbox.add(entry("b")); ok }
        assertTrue(outbox.ids().isEmpty())
    }

    @Test
    fun aBrokenFileIsSetAside() {
        file.parentFile!!.mkdirs()
        file.writeText("[{kaputt")
        val outbox = Outbox(file).apply { add(entry("a")) }
        assertEquals(listOf("a"), outbox.ids())
        assertEquals("[{kaputt", File(file.path + ".broken").readText())
    }
}
