package dev.productivitylock

import android.accessibilityservice.AccessibilityService
import android.content.Intent
import android.os.Handler
import android.os.Looper
import android.os.SystemClock
import android.view.accessibility.AccessibilityEvent
import android.widget.Toast
import java.time.LocalDateTime
import kotlin.concurrent.thread

/** Watches which app comes to the front and sends blocked ones home while the day's tasks are open. */
class LockAccessibilityService : AccessibilityService() {
    private val handler = Handler(Looper.getMainLooper())
    private var foreground: String? = null

    // No polling here (SyncJob asks once an hour): the phone asks the PC when a blocked app or site was closed, when "Synchronisieren" is tapped,
    // and now and then while a day away keeps something open. What was earned stops counting at the rollover by
    // itself, because it belongs to the previous learning day, and the night lock goes by the phone's own clock.

    override fun onServiceConnected() {
        super.onServiceConnected()
        SyncJob.ensure(this)
    }

    override fun onDestroy() {
        handler.removeCallbacksAndMessages(null)
        super.onDestroy()
    }

    override fun onInterrupt() {}

    override fun onAccessibilityEvent(event: AccessibilityEvent) {
        val app = event.packageName?.toString() ?: return
        if (app in BROWSER_URL_BARS && !StatusStore.rules(this).allOpen(LocalDateTime.now())) {
            // Pages load and change without a new window; check the address bar at most once a second,
            // and not at all once the day is done.
            browser = app
            if (!browserCheckPending) {
                browserCheckPending = true
                handler.postDelayed(browserCheck, BROWSER_CHECK_DELAY_MS)
            }
        }
        if (event.eventType != AccessibilityEvent.TYPE_WINDOW_STATE_CHANGED) return
        foreground = app
        if (enforce(app)) refresh(reopen = app) else watch(app)
    }

    /**
     * A blocked app that is open now may have to close while it stays in front, and scrolling in it opens no window:
     * look again every minute, for the night lock, the next learning day, or a day away that was ended on the PC.
     */
    private fun watch(app: String) {
        val rules = StatusStore.rules(this)
        if (app !in rules.blockedApps || !StatusStore.isConfigured(this)) return
        handler.removeCallbacks(watcher)
        handler.postDelayed(watcher, WATCH_MS)
        if (rules.onlyAway(LocalDateTime.now())) askPc(AWAY_RECHECK_MS) { if (foreground == app) enforce(app) }
    }

    private val watcher = Runnable { watchAgain() }

    private fun watchAgain() {
        val app = rootInActiveWindow?.packageName?.toString() ?: foreground ?: return
        when {
            app == SYSTEM_UI -> handler.postDelayed(watcher, WATCH_MS) // The shade or volume is over the app right now.
            enforce(app) -> refresh(reopen = app)
            else -> watch(app)
        }
    }

    private var askedPcAt = -AWAY_RECHECK_MS

    /** Asks the PC in the background, at most once in [pause]; [then] runs only after an answer. */
    private fun askPc(pause: Long, then: () -> Unit) {
        val now = SystemClock.elapsedRealtime()
        if (now - askedPcAt < pause) return
        askedPcAt = now
        thread {
            if (StatusStore.fetch(this) != null) handler.post(then)
        }
    }

    private var browser: String? = null
    private var browserCheckPending = false
    private val browserCheck = Runnable {
        browserCheckPending = false
        browser?.let { checkBrowser(it) }
    }

    private val siteWatcher = Runnable { browser?.let { checkBrowser(it) } }

    /** Leaves a blocked site in the browser: back to the previous page, or out of a fresh tab. */
    private fun checkBrowser(app: String) {
        if (!StatusStore.isConfigured(this)) return
        val rules = StatusStore.rules(this)
        val now = LocalDateTime.now()
        if (rules.allOpen(now)) return
        val root = rootInActiveWindow ?: return
        if (root.packageName?.toString() != app) return
        val bar = root.findAccessibilityNodeInfosByViewId(BROWSER_URL_BARS.getValue(app)).firstOrNull() ?: return
        // While the address is being typed, wait for the page to load instead of closing the keyboard.
        if (bar.isFocused) return
        val site = StatusStore.blockedSite(bar.text?.toString(), rules.blockedSites) ?: return
        if (rules.siteOpen(site, now)) {
            // The night lock has to find it even if nothing on the page moves.
            handler.removeCallbacks(siteWatcher)
            handler.postDelayed(siteWatcher, WATCH_MS)
            if (rules.onlyAway(now)) askPc(AWAY_RECHECK_MS) { checkBrowser(app) }
            return
        }
        performGlobalAction(GLOBAL_ACTION_BACK)
        Toast.makeText(this, rules.lockedText(site, now), Toast.LENGTH_SHORT).show()
        // Maybe it has just been earned: the next try goes by the fresh answer.
        askPc(BROWSER_ASK_MS) {}
        // Still there after going back (e.g. more pages of the site in the history)? Check again.
        handler.removeCallbacks(browserCheck)
        browserCheckPending = true
        handler.postDelayed(browserCheck, BROWSER_RECHECK_MS)
    }

    /**
     * Asks the PC once, off the main thread, right after a blocked app was closed.
     * The block itself goes by the cached status; if the fresh one says it is open now, [reopen] comes back.
     */
    private fun refresh(reopen: String) {
        thread {
            val answered = StatusStore.fetch(this) != null
            handler.post {
                if (answered && StatusStore.rules(this).appOpen(reopen, LocalDateTime.now())) {
                    packageManager.getLaunchIntentForPackage(reopen)?.let {
                        startActivity(it.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK))
                    }
                }
            }
        }
    }

    private fun enforce(app: String): Boolean {
        if (app == packageName || !StatusStore.isConfigured(this)) return false
        val rules = StatusStore.rules(this)
        val now = LocalDateTime.now()
        if (rules.appOpen(app, now)) return false
        performGlobalAction(GLOBAL_ACTION_HOME)
        startActivity(
            Intent(this, MainActivity::class.java)
                .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK or Intent.FLAG_ACTIVITY_CLEAR_TOP)
                .putExtra(MainActivity.EXTRA_BLOCKED, rules.lockedText("Die App", now))
        )
        foreground = packageName
        return true
    }

    companion object {
        private const val BROWSER_CHECK_DELAY_MS = 1_000L
        private const val BROWSER_RECHECK_MS = 1_000L
        private const val BROWSER_ASK_MS = 10_000L
        private const val WATCH_MS = 60_000L
        private const val AWAY_RECHECK_MS = 5 * 60_000L
        private const val SYSTEM_UI = "com.android.systemui"

        /** The address bar of each supported browser; others are not checked. */
        private val BROWSER_URL_BARS = mapOf(
            "com.android.chrome" to "com.android.chrome:id/url_bar",
            "com.chrome.beta" to "com.chrome.beta:id/url_bar",
            "com.brave.browser" to "com.brave.browser:id/url_bar",
            "com.microsoft.emmx" to "com.microsoft.emmx:id/url_bar",
            "com.vivaldi.browser" to "com.vivaldi.browser:id/url_bar",
            "com.kiwibrowser.browser" to "com.kiwibrowser.browser:id/url_bar",
            "com.sec.android.app.sbrowser" to "com.sec.android.app.sbrowser:id/location_bar_edit_text",
            "org.mozilla.firefox" to "org.mozilla.firefox:id/mozac_browser_toolbar_url_view",
            "com.opera.browser" to "com.opera.browser:id/url_field",
            "com.duckduckgo.mobile.android" to "com.duckduckgo.mobile.android:id/omnibarTextInput",
        )
    }
}
