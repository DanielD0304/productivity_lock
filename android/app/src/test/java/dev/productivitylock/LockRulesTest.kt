package dev.productivitylock

import dev.productivitylock.LockRules.Away
import dev.productivitylock.LockRules.Night
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test
import java.time.LocalDateTime
import java.time.ZoneId

class LockRulesTest {
    private val youtube = "com.google.android.youtube"
    private val instagram = "com.instagram.android"
    private val game = "com.riotgames.league.wildrift"
    private val night = Night(23 * 60 + 30, 6 * 60, "06:00", setOf("2026-12-31"))
    private val today = LockRules(day = "2026-12-28", rolloverHour = 1, night = night)

    private fun at(day: Int, hour: Int, minute: Int = 0, month: Int = 12): LocalDateTime =
        LocalDateTime.of(if (month == 12) 2026 else 2027, month, day, hour, minute)

    private fun seconds(moment: LocalDateTime) = moment.atZone(ZoneId.systemDefault()).toEpochSecond().toDouble()

    private fun open(rules: LockRules, now: LocalDateTime) =
        listOf(youtube, instagram, game).filter { rules.appOpen(it, now) }

    @Test
    fun theLearningDayStartsAtTheRolloverHour() {
        assertEquals("2026-11-19", LockRules.logicalDay(4, LocalDateTime.of(2026, 11, 20, 3, 59)))
        assertEquals("2026-11-20", LockRules.logicalDay(4, LocalDateTime.of(2026, 11, 20, 4, 0)))
    }

    @Test
    fun withoutAnAnswerEverythingIsLocked() {
        assertEquals(emptyList<String>(), open(LockRules(), at(28, 12)))
        assertFalse(LockRules().siteOpen("youtube.com", at(28, 12)))
        assertTrue(LockRules().appOpen("com.whatsapp", at(28, 12)))
    }

    @Test
    fun everythingDoneOpensAlsoTheGamesButOnlyForThatDay() {
        val done = today.copy(all = true, rest = true)
        assertEquals(listOf(youtube, instagram, game), open(done, at(28, 20)))
        assertEquals(listOf(youtube, instagram, game), open(done.copy(night = null), at(29, 0, 59)))
        assertEquals(emptyList<String>(), open(done, at(29, 12)))
        assertFalse(done.siteOpen("reddit.com", at(29, 12)))
    }

    @Test
    fun aStageOpensOnlyItsOwnAppsAndSites() {
        val stage = today.copy(apps = setOf(youtube), sites = setOf("youtube.com"), stages = listOf("YouTube"))
        assertEquals(listOf(youtube), open(stage, at(28, 20)))
        assertTrue(stage.siteOpen("youtube.com", at(28, 20)))
        assertFalse(stage.siteOpen("instagram.com", at(28, 20)))
        assertEquals("YouTube frei, der Rest gesperrt", stage.summary(at(28, 20)))
        assertEquals(emptyList<String>(), open(stage, at(29, 12)))
        assertEquals("Apps gesperrt", stage.summary(at(29, 12)))
    }

    @Test
    fun theNightLockClosesEverythingByThePhonesClock() {
        val done = today.copy(all = true, rest = true)
        assertTrue(done.appOpen(game, at(28, 23, 29)))
        assertEquals(emptyList<String>(), open(done, at(28, 23, 30)))
        assertFalse(done.siteOpen("youtube.com", at(29, 0, 30)))
        assertEquals("Nachtruhe bis 06:00", done.summary(at(28, 23, 45)))
        assertTrue(today.appOpen("com.whatsapp", at(28, 23, 45)))
    }

    @Test
    fun aSkippedEveningHasNoNightLock() {
        assertFalse(night.active(at(31, 23, 45)))
        assertFalse(night.active(at(1, 3, 0, month = 1)))
        assertTrue(night.active(at(1, 23, 45, month = 1)))
        val late = Night(30, 6 * 60, "06:00", setOf("2026-12-31"))
        assertFalse(late.active(at(1, 1, 0, month = 1)))
        assertTrue(late.active(at(31, 1, 0)))
        assertFalse(late.active(at(31, 0, 29)))
    }

    @Test
    fun aTripKeepsTheAppsOpenWithThePcOff() {
        val trip = today.copy(away = listOf(Away("2027-01-05", "2027-01-14", 0.0)))
        assertEquals(emptyList<String>(), open(trip, at(4, 12, month = 1)))
        assertEquals(listOf(youtube, instagram), open(trip, at(5, 12, month = 1)))
        assertEquals(listOf(youtube, instagram), open(trip, at(14, 22, month = 1)))
        assertEquals(emptyList<String>(), open(trip, at(14, 23, 45, month = 1)))
        assertEquals(emptyList<String>(), open(trip, at(15, 12, month = 1)))
        assertTrue(trip.siteOpen("netflix.com", at(10, 12, month = 1)))
        assertTrue(trip.onlyAway(at(10, 12, month = 1)))
        assertEquals("Apps frei, Spiele gesperrt", trip.summary(at(10, 12, month = 1)))
    }

    @Test
    fun illnessOpensOnlyAfterItsWait() {
        val ill = today.copy(away = listOf(Away("2026-12-28", "2026-12-29", seconds(at(28, 12, 15)))))
        assertFalse(ill.appOpen(youtube, at(28, 12, 14)))
        assertTrue(ill.appOpen(youtube, at(28, 12, 15)))
        assertFalse(ill.appOpen(game, at(28, 12, 15)))
    }

    @Test
    fun onlyWhatADayAwayOpensHasToBeAskedAgain() {
        assertFalse(today.copy(all = true, rest = true).onlyAway(at(28, 12)))
        assertTrue(today.copy(rest = true).onlyAway(at(28, 12)))
        assertFalse(today.copy(apps = setOf(youtube)).onlyAway(at(28, 12)))
    }

    @Test
    fun clockTimes() {
        assertEquals(23 * 60 + 30, LockRules.minutes("23:30"))
        assertEquals(0, LockRules.minutes("0:00"))
        for (bad in listOf("", "23", "24:00", "7:60", "a:b", "1:2:3")) assertNull(bad, LockRules.minutes(bad))
        assertTrue(LockRules.isDate("2026-12-28"))
        assertFalse(LockRules.isDate("null"))
    }
}
