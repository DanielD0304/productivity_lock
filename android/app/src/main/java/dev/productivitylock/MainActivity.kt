package dev.productivitylock

import android.annotation.SuppressLint
import android.app.Activity
import android.app.AlertDialog
import android.content.Intent
import android.content.pm.PackageInstaller
import android.content.res.ColorStateList
import android.content.res.Configuration
import android.graphics.Color
import android.graphics.Typeface
import android.graphics.drawable.GradientDrawable
import android.graphics.drawable.RippleDrawable
import android.net.Uri
import android.os.Bundle
import android.provider.Settings
import android.text.InputType
import android.view.Gravity
import android.view.View
import android.view.ViewGroup.LayoutParams.MATCH_PARENT
import android.view.ViewGroup.LayoutParams.WRAP_CONTENT
import android.webkit.CookieManager
import android.webkit.WebChromeClient
import android.webkit.WebResourceError
import android.webkit.WebResourceRequest
import android.webkit.WebResourceResponse
import android.webkit.WebView
import android.webkit.WebViewClient
import android.widget.Button
import android.widget.EditText
import android.widget.LinearLayout
import android.widget.ScrollView
import android.widget.TextView
import android.widget.Toast
import java.time.LocalDateTime
import kotlin.concurrent.thread

/** Shows the checklist, from the PC or from the copy on the phone (see Gateway); before that it asks for address and token. */
class MainActivity : Activity() {
    private var webView: WebView? = null

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        applyTheme(systemNight)
        SyncJob.ensure(this)
        val draft = savedInstanceState?.getStringArray(SETUP_DRAFT)
        if (draft == null) handle(intent) else showSetup(draft[0], draft[1])
    }

    // Rotating rebuilds the activity: keep the connection screen and what was typed into it.
    override fun onSaveInstanceState(outState: Bundle) {
        super.onSaveInstanceState(outState)
        if (editingConnection) outState.putStringArray(SETUP_DRAFT, setupDraft())
    }

    override fun onNewIntent(intent: Intent) {
        super.onNewIntent(intent)
        setIntent(intent)
        handle(intent)
    }

    // The checklist page polls while it is visible. Out of sight the WebView is thrown away entirely and built
    // fresh on return, which also shows the current state. (pauseTimers() froze the page for every WebView.)
    private fun releaseWebView() {
        webView?.let { web ->
            (web.parent as? LinearLayout)?.removeView(web)
            web.destroy()
        }
        webView = null
    }

    override fun onStop() {
        releaseWebView()
        super.onStop()
    }

    override fun onResume() {
        super.onResume()
        // Coming back from the accessibility settings: drop the banner if the service is on now.
        if (!editingConnection && StatusStore.isConfigured(this) && webView == null) showChecklist()
    }

    private fun handle(intent: Intent) {
        if (intent.action == Updater.ACTION_INSTALL_STATUS) {
            installStatus(intent)
            intent.action = null
        }
        val data = intent.data
        if (data?.scheme == "productivitylock" && data.host == "pair") {
            // Handled once; a rotation must not ask again.
            intent.data = null
            val address = data.getQueryParameter("url").orEmpty()
            val token = data.getQueryParameter("token").orEmpty()
            if (address.isNotEmpty() && token.isNotEmpty()) confirmPairing(address, token)
        }
        intent.getStringExtra(EXTRA_BLOCKED)?.let { Toast.makeText(this, it, Toast.LENGTH_LONG).show() }
        if (StatusStore.isConfigured(this)) showChecklist() else showSetup()
    }

    /** A pairing link can come from any web page, so it only takes effect after a look at the address. */
    private fun confirmPairing(rawAddress: String, token: String) {
        val address = StatusStore.normalizeAddress(rawAddress)
        val host = Uri.parse(address).host.orEmpty()
        val warning = if (StatusStore.isTailscaleAddress(host)) "" else
            "\n\nAchtung: Das ist keine Tailscale-Adresse (100.x.y.z). Verbinde nur, wenn du den Link selbst am PC erzeugt hast."
        AlertDialog.Builder(this)
            .setTitle("Mit diesem PC verbinden?")
            .setMessage("$address$warning")
            .setPositiveButton("Verbinden") { _, _ ->
                StatusStore.save(this, address, token)
                Toast.makeText(this, "Mit dem PC verbunden", Toast.LENGTH_SHORT).show()
                releaseWebView()
                showChecklist()
            }
            .setNegativeButton("Abbrechen", null)
            .show()
    }

    private fun serviceEnabled(): Boolean {
        val enabled = Settings.Secure.getString(contentResolver, Settings.Secure.ENABLED_ACCESSIBILITY_SERVICES)
        return enabled?.split(':')?.any { it.startsWith("$packageName/") } == true
    }

    // The WebView can override the system theme. Keep the system bars and native screens in sync.
    private val systemNight get() =
        (resources.configuration.uiMode and Configuration.UI_MODE_NIGHT_MASK) == Configuration.UI_MODE_NIGHT_YES
    private var night = false
    private val groundColor get() = Color.parseColor(if (night) "#161618" else "#f7f1e5")
    private val surface get() = Color.parseColor(if (night) "#232326" else "#fffcf5")
    private val primaryText get() = Color.parseColor(if (night) "#ececef" else "#29231e")
    private val secondaryText get() = Color.parseColor(if (night) "#b0b0b8" else "#605b53")

    @Suppress("DEPRECATION")
    private fun applyTheme(dark: Boolean) {
        night = dark
        window.statusBarColor = groundColor
        window.navigationBarColor = surface
        window.decorView.systemUiVisibility = if (night) 0 else
            View.SYSTEM_UI_FLAG_LIGHT_STATUS_BAR or View.SYSTEM_UI_FLAG_LIGHT_NAVIGATION_BAR
        webView?.let {
            it.setBackgroundColor(groundColor)
            (it.parent as? LinearLayout)?.setBackgroundColor(groundColor)
        }
    }

    private fun readTheme(web: WebView) {
        web.evaluateJavascript("getComputedStyle(document.documentElement).colorScheme") { value ->
            if (web === webView) applyTheme(when (value) {
                "\"dark\"" -> true
                "\"light\"" -> false
                else -> systemNight
            })
        }
    }

    private fun dp(value: Int) = (value * resources.displayMetrics.density).toInt()
    private fun shape(color: Int, radius: Int) = GradientDrawable().apply {
        setColor(color)
        cornerRadius = dp(radius).toFloat()
    }

    private fun text(value: String, size: Float = 16f, color: Int = primaryText, bold: Boolean = false) =
        TextView(this).apply {
            text = value
            textSize = size
            setTextColor(color)
            if (bold) typeface = Typeface.create("sans-serif-medium", Typeface.NORMAL)
            setLineSpacing(0f, 1.12f)
            setPadding(0, 0, 0, dp(12))
        }

    private fun button(label: String, primary: Boolean = false, onClick: () -> Unit) = Button(this).apply {
        text = label
        isAllCaps = false
        textSize = 15f
        letterSpacing = 0f
        typeface = Typeface.create("sans-serif-medium", Typeface.NORMAL)
        setTextColor(if (primary) groundColor else primaryText)
        stateListAnimator = null
        background = RippleDrawable(ColorStateList.valueOf(0x33777777),
            shape(if (primary) primaryText else surface, 32), null)
        minHeight = dp(50)
        setPadding(dp(18), dp(12), dp(18), dp(12))
        layoutParams = LinearLayout.LayoutParams(MATCH_PARENT, WRAP_CONTENT).apply { topMargin = dp(10) }
        setOnClickListener { onClick() }
    }

    private fun showPage(title: String, description: String, content: LinearLayout.() -> Unit) {
        val width = resources.displayMetrics.widthPixels
        val inset = maxOf(dp(22), (width - dp(480)) / 2)
        val column = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            setPadding(inset, dp(32), inset, dp(32))
            addView(text("  Productivity Lock", 17f, bold = true).apply {
                setCompoundDrawablesRelativeWithIntrinsicBounds(R.drawable.ic_lock, 0, 0, 0)
                gravity = Gravity.CENTER_VERTICAL
                setPadding(0, 0, 0, dp(36))
            })
            addView(text(title, 30f, bold = true).apply { letterSpacing = -.035f })
            addView(text(description, 16f, secondaryText))
            content()
        }
        setContentView(ScrollView(this).apply {
            setBackgroundColor(groundColor)
            isFillViewport = true
            addView(column)
        })
    }

    private var editingConnection = false
    private var setupDraft: () -> Array<String> = { emptyArray() }
    private fun showSetup(addressText: String = StatusStore.address(this), tokenText: String = "") {
        editingConnection = true
        releaseWebView()
        fun field(example: String, type: Int) = EditText(this).apply {
            hint = example
            inputType = InputType.TYPE_CLASS_TEXT or type
            isSingleLine = true
            textSize = 16f
            minHeight = dp(54)
            setTextColor(primaryText)
            setHintTextColor(secondaryText)
            background = shape(surface, 14)
            setPadding(dp(16), dp(12), dp(16), dp(12))
            id = View.generateViewId()
            layoutParams = LinearLayout.LayoutParams(MATCH_PARENT, WRAP_CONTENT).apply { bottomMargin = dp(18) }
        }
        val address = field("100.x.y.z:47616", InputType.TYPE_TEXT_VARIATION_URI)
        address.setText(addressText)
        val token = field("Token einfügen", InputType.TYPE_TEXT_VARIATION_PASSWORD)
        token.setText(tokenText)
        setupDraft = { arrayOf(address.text.toString(), token.text.toString()) }
        showPage("Mit dem PC verbinden", "Starte Tailscale auf beiden Geräten. Führe am PC im Projektordner " +
            "„python -m app.phone“ aus und scanne den QR-Code mit der Handykamera.") {
            addView(text("Oder manuell verbinden", 19f, bold = true).apply {
                setPadding(0, dp(16), 0, dp(18))
            })
            addView(text("PC-Adresse", 14f, bold = true).apply { labelFor = address.id })
            addView(address)
            addView(text("Token", 14f, bold = true).apply { labelFor = token.id })
            addView(token)
            addView(button("Verbinden", primary = true) {
                when {
                    address.text.isBlank() -> address.error = "PC-Adresse eingeben"
                    token.text.isBlank() -> token.error = "Token einfügen"
                    else -> {
                        StatusStore.save(this@MainActivity, address.text.toString(), token.text.toString())
                        showChecklist()
                    }
                }
            })
            if (StatusStore.isConfigured(this@MainActivity)) addView(button("Abbrechen") { showChecklist() })
        }
    }

    private fun showOffline(denied: Boolean = false) {
        val status = StatusStore.cached(this)
        val state = StatusStore.rules(this).summary(LocalDateTime.now())
        val since = status?.optString("day")?.takeIf { it.isNotBlank() }?.let {
            "Letzter Stand vom " + it.split("-").reversed().joinToString(".")
        } ?: "Noch kein Stand vom PC"
        val title = if (denied) "Verbindung prüfen" else "PC nicht erreichbar"
        val explanation = if (denied) "Der PC hat den Zugriff abgelehnt. Prüfe die Adresse und den Token." else
            "Die App braucht den PC einmal, danach geht sie auch ohne ihn. Prüfe, ob er eingeschaltet ist und Tailscale auf beiden Geräten läuft."
        showPage(title, explanation) {
            addView(text("$state\n$since", 16f).apply {
                background = shape(surface, 16)
                setPadding(dp(18), dp(18), dp(18), dp(18))
                layoutParams = LinearLayout.LayoutParams(MATCH_PARENT, WRAP_CONTENT).apply {
                    topMargin = dp(12)
                    bottomMargin = dp(14)
                }
            })
            addView(button("Erneut versuchen", primary = true) { showChecklist() })
            addView(button("PC-Verbindung bearbeiten") { showSetup() })
            if (!serviceEnabled()) addView(serviceButton())
        }
    }

    private fun serviceButton() = button("Sperre aus · Bedienungshilfen öffnen") {
        startActivity(Intent(Settings.ACTION_ACCESSIBILITY_SETTINGS))
    }.apply {
        setTextColor(Color.parseColor(if (night) "#ffca81" else "#81430a"))
        background = shape(Color.parseColor(if (night) "#3b2b1d" else "#ffebcb"), 12)
        layoutParams = LinearLayout.LayoutParams(MATCH_PARENT, WRAP_CONTENT).apply {
            setMargins(dp(14), dp(8), dp(14), dp(4))
        }
    }

    @SuppressLint("SetJavaScriptEnabled")
    private fun showChecklist() {
        editingConnection = false
        val address = StatusStore.address(this)
        val root = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            setBackgroundColor(groundColor)
            fitsSystemWindows = true
        }
        if (!serviceEnabled()) root.addView(serviceButton())
        val web = webView ?: WebView(this).apply {
            setBackgroundColor(groundColor)
            settings.javaScriptEnabled = true
            settings.domStorageEnabled = true
            settings.userAgentString += " ProductivityLock/3"
            webChromeClient = WebChromeClient() // Without it confirm() and alert() of the pages do nothing.
            webViewClient = object : WebViewClient() {
                override fun shouldOverrideUrlLoading(view: WebView, request: WebResourceRequest): Boolean {
                    // Accept only user taps from our own page. No JavaScript bridge is exposed.
                    if (request.url.scheme == "plock-app") {
                        if (request.isForMainFrame && request.hasGesture() &&
                            StatusStore.sameServer(Uri.parse(view.url.orEmpty()), address)) {
                            view.post {
                                if (view === webView) when (request.url.host) {
                                    "sync" -> sync()
                                    "update" -> update()
                                    "connection" -> showSetup()
                                    "appearance" -> readTheme(view)
                                }
                            }
                        }
                        return true
                    }
                    // The checklist stays in the app; its links (LeetCode, YouTube …) open outside.
                    if (StatusStore.sameServer(request.url, address)) return false
                    runCatching { startActivity(Intent(Intent.ACTION_VIEW, request.url)) }
                    return true
                }

                override fun shouldInterceptRequest(view: WebView, request: WebResourceRequest): WebResourceResponse? =
                    Gateway.intercept(applicationContext, request) { connectionError(view, true) }

                override fun onPageFinished(view: WebView, url: String) {
                    if (StatusStore.sameServer(Uri.parse(url), address)) readTheme(view)
                }

                override fun onReceivedError(view: WebView, request: WebResourceRequest, error: WebResourceError) {
                    if (request.isForMainFrame) connectionError(view, false)
                }

                override fun onReceivedHttpError(view: WebView, request: WebResourceRequest, response: WebResourceResponse) {
                    if (request.isForMainFrame) connectionError(view, response.statusCode in setOf(401, 403))
                }

                private fun connectionError(view: WebView, denied: Boolean) {
                    view.post {
                        if (view === webView) {
                            releaseWebView()
                            showOffline(denied)
                        }
                    }
                }
            }
            // HttpOnly keeps it from page scripts; Lax keeps other sites from sending it. Secure needs HTTPS.
            CookieManager.getInstance().setCookie(
                address, "plock_token=${StatusStore.token(this@MainActivity)}; Path=/; HttpOnly; SameSite=Lax",
            )
            CookieManager.getInstance().flush()
            loadUrl("$address/")
        }
        webView = web
        (web.parent as? LinearLayout)?.removeView(web)
        root.addView(web, LinearLayout.LayoutParams(MATCH_PARENT, 0, 1f))
        setContentView(root)
    }

    /** Asks the PC for a newer build and installs it; Android shows its own confirmation first. */
    private fun update() {
        if (!packageManager.canRequestPackageInstalls()) {
            Toast.makeText(this, "Erlaube Productivity Lock einmal, Apps zu installieren, dann suche erneut nach Updates.",
                Toast.LENGTH_LONG).show()
            startActivity(Intent(Settings.ACTION_MANAGE_UNKNOWN_APP_SOURCES, Uri.parse("package:$packageName")))
            return
        }
        Toast.makeText(this, "Suche nach Updates …", Toast.LENGTH_SHORT).show()
        thread {
            val latest = Updater.latest(this)
            val installed = Updater.installedVersion(this)
            when {
                latest == null -> toast("PC nicht erreichbar oder keine App gebaut.")
                latest.versionCode <= installed -> toast("Die App ist aktuell.")
                else -> {
                    toast("Lade Version ${latest.versionName} …")
                    runCatching { Updater.install(this) }.onFailure { toast("Update fehlgeschlagen: ${it.message}") }
                }
            }
        }
    }

    private fun toast(message: String) = runOnUiThread { Toast.makeText(this, message, Toast.LENGTH_LONG).show() }

    private fun installStatus(intent: Intent) {
        when (intent.getIntExtra(PackageInstaller.EXTRA_STATUS, PackageInstaller.STATUS_FAILURE)) {
            PackageInstaller.STATUS_PENDING_USER_ACTION -> {
                @Suppress("DEPRECATION")
                val confirm = intent.getParcelableExtra<Intent>(Intent.EXTRA_INTENT)
                confirm?.let { startActivity(it.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)) }
            }
            PackageInstaller.STATUS_SUCCESS -> Toast.makeText(this, "Update installiert", Toast.LENGTH_SHORT).show()
            else -> {
                val reason = intent.getStringExtra(PackageInstaller.EXTRA_STATUS_MESSAGE) ?: "abgebrochen"
                Toast.makeText(this, "Update nicht installiert: $reason", Toast.LENGTH_LONG).show()
            }
        }
    }

    /** Both ways at once, without waiting for the next hour or the next blocked app. */
    private fun sync() {
        Toast.makeText(this, "Synchronisiere …", Toast.LENGTH_SHORT).show()
        thread {
            val reached = Gateway.sync(applicationContext, force = true)
            val waiting = Gateway.outbox(applicationContext).all().size
            runOnUiThread {
                val summary = StatusStore.rules(this).summary(LocalDateTime.now())
                val message = when {
                    !reached && waiting > 0 -> "PC nicht erreichbar. Deine Einträge bleiben auf dem Handy, bis er wieder an ist."
                    !reached -> "PC nicht erreichbar. Letzter Stand: $summary."
                    else -> "$summary."
                }
                Toast.makeText(this, message, Toast.LENGTH_LONG).show()
                // Keep drafts in the paper editor when syncing from a secondary tab.
                webView?.let { if (Uri.parse(it.url.orEmpty()).path == "/") it.reload() }
            }
        }
    }

    @Deprecated("Back on the checklist goes home, not into a blocked app.")
    override fun onBackPressed() {
        val web = webView
        if (editingConnection && StatusStore.isConfigured(this)) {
            showChecklist()
        } else if (web != null) {
            web.evaluateJavascript("""(() => {
                const dialog = document.querySelector("dialog[open]");
                if (!dialog) return false;
                dialog.close();
                return true;
            })()""") { closed ->
                if (closed != "true" && web === webView) {
                    if (web.canGoBack()) web.goBack() else moveTaskToBack(true)
                }
            }
        } else moveTaskToBack(true)
    }

    companion object {
        const val EXTRA_BLOCKED = "blocked"
        private const val SETUP_DRAFT = "setupDraft"
    }
}
