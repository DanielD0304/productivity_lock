package dev.productivitylock

import org.json.JSONArray
import org.json.JSONObject

/** The AI news without the PC: which of the kept briefings a page gets. No Android in here, for the tests. */
object News {
    private val PI = Regex("http://([0-9.]+):[0-9]{1,5}")

    /** The Pi's address from the PC's last status; only inside Tailscale, because nothing else encrypts the way there. */
    fun piAddress(status: JSONObject?): String? {
        val url = status?.optJSONObject("phone")?.optString("news_url").orEmpty()
        val host = PI.matchEntire(url)?.groupValues?.get(1) ?: return null
        return url.takeIf { StatusStore.isTailscaleAddress(host) }
    }

    private fun parse(answer: PageCopy.Answer?): JSONObject? =
        answer?.let { runCatching { JSONObject(it.body.decodeToString()) }.getOrNull() }?.takeIf { LockRules.isDate(it.optString("day")) }

    private fun days(news: JSONObject?): List<String> {
        val list = news?.optJSONArray("days") ?: return emptyList()
        return (0 until list.length()).map { list.optString(it) }.filter { LockRules.isDate(it) }
    }

    /**
     * The briefing of [day], or the newest. At the same day the PC's answer wins, since only it knows what was read. The
     * list of days covers both, so one can page from an old briefing to the one the PC has not seen yet.
     */
    fun pick(
        day: String?, pc: PageCopy.Answer?, pi: PageCopy.Answer?, pcDay: PageCopy.Answer? = null, piDay: PageCopy.Answer? = null,
    ): PageCopy.Answer? {
        val newest = listOf(pc, pi)
        val candidates = (if (day == null) newest else listOf(pcDay, pc, pi, piDay)).mapNotNull { answer ->
            parse(answer)?.let { it to answer!!.savedAt }
        }.filter { (news, _) -> day == null || news.optString("day") == day }
        // maxByOrNull takes the first of equals, which is the PC's.
        val (news, savedAt) = candidates.maxByOrNull { (news, _) -> news.optString("day") } ?: return null
        val all = (newest.flatMap { days(parse(it)) } + days(news)).distinct().sortedDescending()
        return PageCopy.Answer(news.put("days", JSONArray(all)).toString().toByteArray(), savedAt)
    }
}
