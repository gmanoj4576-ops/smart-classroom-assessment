package com.classrecap.daily

import android.annotation.SuppressLint
import android.app.DownloadManager
import android.content.Context
import android.content.Intent
import android.graphics.Bitmap
import android.net.Uri
import android.os.Bundle
import android.os.Environment
import android.os.Message
import android.view.View
import android.webkit.CookieManager
import android.webkit.JavascriptInterface
import android.webkit.URLUtil
import android.webkit.ValueCallback
import android.webkit.WebChromeClient
import android.webkit.WebResourceError
import android.webkit.WebResourceRequest
import android.webkit.WebSettings
import android.webkit.WebView
import android.webkit.WebViewClient
import android.widget.EditText
import android.widget.Toast
import androidx.activity.OnBackPressedCallback
import androidx.activity.result.contract.ActivityResultContracts
import androidx.appcompat.app.AlertDialog
import androidx.appcompat.app.AppCompatActivity
import androidx.browser.customtabs.CustomTabsIntent
import androidx.core.splashscreen.SplashScreen.Companion.installSplashScreen
import com.classrecap.daily.databinding.ActivityMainBinding

class MainActivity : AppCompatActivity() {

    private lateinit var binding: ActivityMainBinding
    private var filePathCallback: ValueCallback<Array<Uri>>? = null
    private val prefs by lazy { getSharedPreferences("classrecap_prefs", Context.MODE_PRIVATE) }

    private val fileChooserLauncher = registerForActivityResult(
        ActivityResultContracts.StartActivityForResult()
    ) { result ->
        val uris = if (result.resultCode == RESULT_OK) {
            val data = result.data
            when {
                data?.clipData != null -> Array(data.clipData!!.itemCount) { i ->
                    data.clipData!!.getItemAt(i).uri
                }
                data?.data != null -> arrayOf(data.data!!)
                else -> null
            }
        } else {
            null
        }
        filePathCallback?.onReceiveValue(uris)
        filePathCallback = null
    }

    override fun onCreate(savedInstanceState: Bundle?) {
        installSplashScreen()
        super.onCreate(savedInstanceState)
        binding = ActivityMainBinding.inflate(layoutInflater)
        setContentView(binding.root)

        setupWebView()
        setupControls()
        setupBackNavigation()

        val deepLinkUri = intent?.data
        if (deepLinkUri?.scheme == "classrecap" && deepLinkUri.host == "auth") {
            handleAuthDeepLink(deepLinkUri)
        } else {
            loadAppUrl(intent?.dataString ?: getConfiguredUrl())
        }
    }

    override fun onNewIntent(intent: Intent) {
        super.onNewIntent(intent)
        val uri = intent.data ?: return
        if (uri.scheme == "classrecap" && uri.host == "auth") {
            handleAuthDeepLink(uri)
        } else {
            loadAppUrl(uri.toString())
        }
    }

    private fun handleAuthDeepLink(uri: Uri) {
        val base = getConfiguredUrl().trimEnd('/')
        val query = uri.encodedQuery ?: ""
        val callbackUrl = if (query.isNotEmpty()) "$base/?app_callback=1&$query" else "$base/?app_callback=1"
        loadAppUrl(callbackUrl)
    }

    inner class AndroidAuthBridge {
        @JavascriptInterface
        fun startGoogleSignIn(authUrl: String) {
            runOnUiThread {
                try {
                    val customTabsIntent = CustomTabsIntent.Builder()
                        .setShowTitle(true)
                        .build()
                    customTabsIntent.launchUrl(this@MainActivity, Uri.parse(authUrl))
                } catch (_: Exception) {
                    try {
                        startActivity(Intent(Intent.ACTION_VIEW, Uri.parse(authUrl)))
                    } catch (_: Exception) {
                        Toast.makeText(this@MainActivity, "No browser found for Google Sign-In", Toast.LENGTH_SHORT).show()
                    }
                }
            }
        }
    }

    private fun getConfiguredUrl(): String {
        return prefs.getString("server_url", BuildConfig.DEFAULT_WEB_URL) ?: BuildConfig.DEFAULT_WEB_URL
    }

    @SuppressLint("SetJavaScriptEnabled")
    private fun setupWebView() {
        val wv = binding.webView
        val settings = wv.settings
        settings.javaScriptEnabled = true
        settings.domStorageEnabled = true
        settings.databaseEnabled = true
        settings.allowFileAccess = true
        settings.allowContentAccess = true
        settings.useWideViewPort = true
        settings.loadWithOverviewMode = true
        settings.setSupportZoom(false)
        settings.builtInZoomControls = false
        settings.setSupportMultipleWindows(true)
        settings.javaScriptCanOpenWindowsAutomatically = true
        settings.mixedContentMode = WebSettings.MIXED_CONTENT_COMPATIBILITY_MODE
        // Standard Chrome mobile UA ensures Google OAuth works cleanly inside WebView
        settings.userAgentString = settings.userAgentString.replace("; wv", "")
        wv.addJavascriptInterface(AndroidAuthBridge(), "ClassRecapAndroid")

        CookieManager.getInstance().apply {
            setAcceptCookie(true)
            setAcceptThirdPartyCookies(wv, true)
        }

        wv.setOnScrollChangeListener { _, _, scrollY, _, _ ->
            binding.swipeRefresh.isEnabled = (scrollY == 0)
        }

        wv.webViewClient = object : WebViewClient() {
            override fun onPageStarted(view: WebView?, url: String?, favicon: Bitmap?) {
                binding.offlineOverlay.visibility = View.GONE
                binding.progressBar.visibility = View.VISIBLE
            }

            override fun onPageFinished(view: WebView?, url: String?) {
                binding.swipeRefresh.isRefreshing = false
                binding.progressBar.visibility = View.GONE
                fadeOutLaunchOverlay()
                CookieManager.getInstance().flush()
            }

            override fun onReceivedError(
                view: WebView?,
                request: WebResourceRequest?,
                error: WebResourceError?
            ) {
                if (request?.isForMainFrame == true) {
                    binding.swipeRefresh.isRefreshing = false
                    binding.progressBar.visibility = View.GONE
                    fadeOutLaunchOverlay()
                    binding.offlineOverlay.visibility = View.VISIBLE
                }
            }

            override fun shouldOverrideUrlLoading(
                view: WebView?,
                request: WebResourceRequest?
            ): Boolean {
                val url = request?.url?.toString() ?: return false
                if (url.startsWith("whatsapp://") || url.startsWith("mailto:") || url.startsWith("tel:")) {
                    try {
                        startActivity(Intent(Intent.ACTION_VIEW, Uri.parse(url)))
                    } catch (_: Exception) {
                        Toast.makeText(this@MainActivity, "No app found to open link", Toast.LENGTH_SHORT).show()
                    }
                    return true
                }
                return false
            }
        }

        wv.webChromeClient = object : WebChromeClient() {
            override fun onProgressChanged(view: WebView?, newProgress: Int) {
                binding.progressBar.progress = newProgress
                if (newProgress >= 100) {
                    binding.progressBar.visibility = View.GONE
                }
            }

            override fun onShowFileChooser(
                webView: WebView?,
                filePathCallback: ValueCallback<Array<Uri>>?,
                fileChooserParams: FileChooserParams?
            ): Boolean {
                this@MainActivity.filePathCallback?.onReceiveValue(null)
                this@MainActivity.filePathCallback = filePathCallback
                return try {
                    val intent = fileChooserParams?.createIntent() ?: Intent(Intent.ACTION_GET_CONTENT).apply {
                        addCategory(Intent.CATEGORY_OPENABLE)
                        type = "*/*"
                    }
                    fileChooserLauncher.launch(intent)
                    true
                } catch (_: Exception) {
                    this@MainActivity.filePathCallback = null
                    false
                }
            }

            // Route Firebase/Google Sign-In popups cleanly into the main WebView
            override fun onCreateWindow(
                view: WebView?,
                isDialog: Boolean,
                isUserGesture: Boolean,
                resultMsg: Message?
            ): Boolean {
                val popupWebView = WebView(this@MainActivity)
                popupWebView.webViewClient = object : WebViewClient() {
                    override fun shouldOverrideUrlLoading(
                        v: WebView?,
                        request: WebResourceRequest?
                    ): Boolean {
                        request?.url?.toString()?.let { target ->
                            wv.loadUrl(target)
                        }
                        return true
                    }
                }
                val transport = resultMsg?.obj as? WebView.WebViewTransport ?: return false
                transport.webView = popupWebView
                resultMsg.sendToTarget()
                return true
            }
        }

        wv.setDownloadListener { url, userAgent, contentDisposition, mimetype, _ ->
            try {
                val req = DownloadManager.Request(Uri.parse(url)).apply {
                    setMimeType(mimetype)
                    addRequestHeader("User-Agent", userAgent)
                    val filename = URLUtil.guessFileName(url, contentDisposition, mimetype)
                    setDescription("Downloading $filename")
                    setTitle(filename)
                    setNotificationVisibility(DownloadManager.Request.VISIBILITY_VISIBLE_NOTIFY_COMPLETED)
                    setDestinationInExternalPublicDir(Environment.DIRECTORY_DOWNLOADS, filename)
                }
                val dm = getSystemService(Context.DOWNLOAD_SERVICE) as DownloadManager
                dm.enqueue(req)
                Toast.makeText(this, "Downloading file…", Toast.LENGTH_SHORT).show()
            } catch (_: Exception) {
                startActivity(Intent(Intent.ACTION_VIEW, Uri.parse(url)))
            }
        }
    }

    private fun setupControls() {
        binding.swipeRefresh.setColorSchemeResources(R.color.brand_sky, R.color.brand_emerald)
        binding.swipeRefresh.setOnRefreshListener {
            binding.webView.reload()
        }
        binding.retryBtn.setOnClickListener {
            binding.offlineOverlay.visibility = View.GONE
            loadAppUrl(getConfiguredUrl())
        }
        binding.serverUrlBtn.setOnClickListener {
            showServerUrlDialog()
        }
    }

    private fun showServerUrlDialog() {
        val input = EditText(this).apply {
            setText(getConfiguredUrl())
            hint = "https://your-app.vercel.app"
            setPadding(48, 32, 48, 32)
        }
        AlertDialog.Builder(this)
            .setTitle("ClassRecap Server URL")
            .setMessage("Enter your deployed Vercel URL or local server URL (e.g., http://10.0.2.2:8000 for emulator):")
            .setView(input)
            .setPositiveButton("Save & Connect") { _, _ ->
                val url = input.text.toString().trim().ifEmpty { BuildConfig.DEFAULT_WEB_URL }
                prefs.edit().putString("server_url", url).apply()
                binding.offlineOverlay.visibility = View.GONE
                loadAppUrl(url)
            }
            .setNeutralButton("Reset Default") { _, _ ->
                prefs.edit().remove("server_url").apply()
                binding.offlineOverlay.visibility = View.GONE
                loadAppUrl(BuildConfig.DEFAULT_WEB_URL)
            }
            .setNegativeButton("Cancel", null)
            .show()
    }

    private fun loadAppUrl(url: String) {
        binding.webView.loadUrl(url)
    }

    private fun fadeOutLaunchOverlay() {
        if (binding.launchOverlay.visibility == View.VISIBLE) {
            binding.launchOverlay.animate()
                .alpha(0f)
                .setDuration(300)
                .withEndAction { binding.launchOverlay.visibility = View.GONE }
                .start()
        }
    }

    private fun setupBackNavigation() {
        onBackPressedDispatcher.addCallback(this, object : OnBackPressedCallback(true) {
            override fun handleOnBackPressed() {
                if (binding.webView.canGoBack()) {
                    binding.webView.goBack()
                } else {
                    isEnabled = false
                    onBackPressedDispatcher.onBackPressed()
                }
            }
        })
    }
}
