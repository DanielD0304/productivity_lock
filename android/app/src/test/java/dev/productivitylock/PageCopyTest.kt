package dev.productivitylock

import org.json.JSONObject
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Rule
import org.junit.Test
import org.junit.rules.TemporaryFolder

class PageCopyTest {
    @get:Rule val folder = TemporaryFolder()
    private fun files(pages: Map<String, String>) = JSONObject().apply {
        pages.forEach { (path, text) -> put(path, JSONObject().put("hash", PageCopy.hash(text.toByteArray())).put("type", "text/html")) }
    }
    private fun PageCopy.text(path: String) = page(path)?.body?.decodeToString()

    @Test
    fun aNewSetReplacesTheOldOnlyWhenItIsComplete() {
        val copy = PageCopy(folder.root)
        val first = mapOf("/" to "eins", "/a.js" to "alt")
        assertTrue(copy.update(files(first)) { first.getValue(it).toByteArray() })
        val second = mapOf("/" to "zwei", "/a.js" to "neu")
        assertFalse(copy.update(files(second)) { if (it == "/") "zwei".toByteArray() else null })
        assertEquals(listOf("eins", "alt"), listOf(copy.text("/"), copy.text("/a.js")))
        assertFalse(copy.update(files(second)) { "falsch".toByteArray() })
        val loaded = mutableListOf<String>()
        assertTrue(copy.update(files(mapOf("/" to "zwei", "/a.js" to "alt"))) { loaded += it; "zwei".toByteArray() })
        assertEquals(listOf("zwei", "alt"), listOf(copy.text("/"), copy.text("/a.js")))
        assertNull(copy.page("/fremd"))
    }

    @Test
    fun aHashIsNeverAPath() {
        val files = JSONObject().put("/", JSONObject().put("hash", "../../x").put("type", "text/html"))
        assertFalse(PageCopy(folder.root).update(files) { ByteArray(0) })
    }

    @Test
    fun answersStayUntilAnotherPc() {
        val copy = PageCopy(folder.root)
        assertNull(copy.answer("/status"))
        copy.keep("/status", "{}".toByteArray())
        assertEquals("{}", PageCopy(folder.root).answer("/status")?.body?.decodeToString())
        copy.clear()
        assertNull(copy.answer("/status"))
    }
}
