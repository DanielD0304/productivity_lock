package dev.productivitylock

import org.json.JSONArray
import org.json.JSONObject
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Test

class NewsTest {
    private fun answer(from: String, day: String, vararg days: String) = PageCopy.Answer(
        JSONObject().put("markdown", from).put("day", day).put("days", JSONArray(days.toList())).toString().toByteArray(), 1)
    private fun PageCopy.Answer?.text() = this?.let { JSONObject(it.body.decodeToString()) }
        ?.let { "${it.getString("markdown")} ${it.getJSONArray("days").join(",").replace("\"", "")}" }

    @Test
    fun theNewestBriefingWinsAndThePcAtTheSameDay() {
        val pc = answer("pc", "2027-01-02", "2027-01-02", "2027-01-01")
        val newer = answer("pi", "2027-01-03", "2027-01-03", "2027-01-02")
        assertEquals("pi 2027-01-03,2027-01-02,2027-01-01", News.pick(null, pc, newer).text())
        assertEquals("pc 2027-01-02,2027-01-01", News.pick(null, pc, answer("pi", "2027-01-02", "2027-01-02")).text())
        assertEquals("pc 2027-01-02,2027-01-01", News.pick(null, pc, null).text())
        assertNull(News.pick(null, null, null))
        assertNull(News.pick(null, null, PageCopy.Answer("<html>".toByteArray(), 1)))
    }

    @Test
    fun anOldBriefingStillLeadsToTheNewest() {
        val pc = answer("pc", "2027-01-02", "2027-01-02", "2027-01-01")
        val pi = answer("pi", "2027-01-03", "2027-01-03")
        val old = answer("alt", "2027-01-01", "2027-01-01")
        assertEquals("alt 2027-01-03,2027-01-02,2027-01-01", News.pick("2027-01-01", pc, pi, pcDay = old).text())
        assertEquals("pi 2027-01-03,2027-01-02,2027-01-01", News.pick("2027-01-03", pc, pi).text())
        assertNull(News.pick("2026-12-31", pc, pi))
    }

    @Test
    fun onlyATailscaleAddressIsAsked() {
        fun address(url: String) = News.piAddress(JSONObject().put("phone", JSONObject().put("news_url", url)))
        assertEquals("http://100.101.102.103:47620", address("http://100.101.102.103:47620"))
        for (url in listOf("http://192.168.0.5:47620", "http://100.101.102.103:47620@evil.example", "https://evil.example", "")) assertNull(address(url))
        assertNull(News.piAddress(JSONObject()))
        assertNull(News.piAddress(null))
    }
}
