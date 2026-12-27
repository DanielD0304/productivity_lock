package dev.productivitylock

import java.time.LocalDate
import java.time.LocalDateTime
import java.time.ZoneId

/**
 * What is open on the phone, from the last status of the PC and the phone's own clock: the PC may be off, over night or
 * for a whole trip. No Android and no JSON in here, so all of it can be tested on the PC.
 */
data class LockRules(
    /** The learning day the PC spoke about; what was earned holds for that day only. */
    val day: String = "",
    val rolloverHour: Int = 4,
    /** Everything done: the only thing that opens the games. */
    val all: Boolean = false,
    /** Everything but the games: all done, or a day away. */
    val rest: Boolean = false,
    /** Opened early by a stage, and the names of those stages. */
    val sites: Set<String> = emptySet(),
    val apps: Set<String> = emptySet(),
    val stages: List<String> = emptyList(),
    val night: Night? = null,
    val away: List<Away> = emptyList(),
    val blockedApps: Set<String> = DEFAULT_BLOCKED,
    val gameApps: Set<String> = DEFAULT_GAMES,
    val blockedSites: Set<String> = DEFAULT_SITES,
) {
    /** The night lock, in minutes of the day; [skip] are the evenings without one. */
    data class Night(val from: Int, val until: Int, val untilText: String, val skip: Set<String>) {
        /** A night belongs to the evening it begins, also when it begins after midnight. */
        fun active(now: LocalDateTime): Boolean {
            val minute = now.hour * 60 + now.minute
            val overMidnight = from > until
            val inside = if (overMidnight) minute >= from || minute < until else minute in from until until
            val beganToday = if (overMidnight) minute >= from else from >= NOON
            val evening = if (beganToday) now.toLocalDate() else now.toLocalDate().minusDays(1)
            return inside && evening.toString() !in skip
        }
    }

    /** Days ill or travelling on which the sites are open, from [activeFrom] (seconds since 1970) on. */
    data class Away(val from: String, val openUntil: String, val activeFrom: Double)

    private fun isDay(now: LocalDateTime) = day == logicalDay(rolloverHour, now)

    private fun isAway(now: LocalDateTime): Boolean {
        val today = logicalDay(rolloverHour, now)
        val seconds = now.atZone(ZoneId.systemDefault()).toEpochSecond()
        return away.any { today >= it.from && today <= it.openUntil && seconds >= it.activeFrom }
    }

    fun isNight(now: LocalDateTime) = night?.active(now) == true

    fun allOpen(now: LocalDateTime) = isDay(now) && all && !isNight(now)

    /** Every blocked site and app but the games. */
    fun restOpen(now: LocalDateTime) = !isNight(now) && ((isDay(now) && (all || rest)) || isAway(now))

    fun appOpen(app: String, now: LocalDateTime): Boolean = when {
        app !in blockedApps || allOpen(now) -> true
        app in gameApps || isNight(now) -> false
        else -> restOpen(now) || (isDay(now) && app in apps)
    }

    fun siteOpen(site: String, now: LocalDateTime) = restOpen(now) || (!isNight(now) && isDay(now) && site in sites)

    /** Open only because of a day away. That can end on the PC at any time, so the phone has to ask now and then. */
    fun onlyAway(now: LocalDateTime) = restOpen(now) && !allOpen(now)

    /** One line on what is open, for the messages of the app. */
    fun summary(now: LocalDateTime): String = when {
        isNight(now) -> "Nachtruhe bis ${night?.untilText}"
        allOpen(now) -> "Alle Apps sind frei"
        restOpen(now) -> "Apps frei, Spiele gesperrt"
        isDay(now) && stages.isNotEmpty() -> "${stages.joinToString(" und ")} frei, der Rest gesperrt"
        else -> "Apps gesperrt"
    }

    /** Why [name] was just closed. */
    fun lockedText(name: String, now: LocalDateTime): String = when {
        isNight(now) -> "$name ist zu: Nachtruhe bis ${night?.untilText}"
        else -> "$name ist gesperrt, bis die Aufgaben von heute erledigt sind"
    }

    companion object {
        private const val NOON = 12 * 60
        val DEFAULT_BLOCKED = setOf(
            "com.google.android.youtube",
            "com.instagram.android",
            "com.netflix.mediaclient",
            "com.riotgames.league.wildrift",
            "com.linkedin.android",
            "com.reddit.frontpage",
        )
        val DEFAULT_GAMES = setOf("com.riotgames.league.wildrift")
        val DEFAULT_SITES = setOf(
            "youtube.com", "youtu.be", "netflix.com", "instagram.com",
            "linkedin.com", "lnkd.in", "reddit.com", "redd.it",
        )

        /** The learning day, as on the PC: before the rollover hour it is still yesterday. */
        fun logicalDay(rolloverHour: Int, now: LocalDateTime = LocalDateTime.now()): String =
            now.minusHours(rolloverHour.toLong()).toLocalDate().toString()

        /** "23:30" as minutes of the day; null for anything else. */
        fun minutes(clock: String): Int? {
            val (hour, minute) = clock.split(':').map { it.toIntOrNull() }.takeIf { it.size == 2 } ?: return null
            if (hour == null || minute == null || hour !in 0..23 || minute !in 0..59) return null
            return hour * 60 + minute
        }

        /** A day as the PC writes it; anything else would compare wrongly. */
        fun isDate(text: String) = runCatching { LocalDate.parse(text) }.isSuccess
    }
}
