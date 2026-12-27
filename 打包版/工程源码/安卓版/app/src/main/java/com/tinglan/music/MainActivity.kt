package com.tinglan.music

import android.Manifest
import android.annotation.SuppressLint
import android.app.DownloadManager
import android.content.Context
import android.content.Intent
import android.content.pm.PackageManager
import android.graphics.Color
import android.graphics.Typeface
import android.graphics.drawable.GradientDrawable
import android.net.Uri
import android.os.Build
import android.os.Bundle
import android.provider.DocumentsContract
import android.util.TypedValue
import android.view.Gravity
import android.view.View
import android.view.ViewGroup
import android.webkit.JavascriptInterface
import android.webkit.WebChromeClient
import android.webkit.WebSettings
import android.webkit.WebView
import android.webkit.WebViewClient
import android.widget.FrameLayout
import android.widget.LinearLayout
import android.widget.ProgressBar
import android.widget.TextView
import android.widget.Toast
import androidx.activity.OnBackPressedCallback
import androidx.activity.result.contract.ActivityResultContracts
import androidx.appcompat.app.AppCompatActivity
import androidx.core.content.ContextCompat
import androidx.core.view.WindowInsetsControllerCompat
import com.chaquo.python.Python
import com.chaquo.python.android.AndroidPlatform
import org.json.JSONObject
import kotlin.concurrent.thread

class AudioWebView(context: Context) : WebView(context) {
    @Volatile
    var keepAliveInBackground: Boolean = false

    override fun onWindowVisibilityChanged(visibility: Int) {
        // Keep Chromium HTML5 <audio> and download polling alive when screen turns off
        if (visibility != View.VISIBLE && keepAliveInBackground) {
            super.onWindowVisibilityChanged(View.VISIBLE)
        } else {
            super.onWindowVisibilityChanged(visibility)
        }
    }
}

class MainActivity : AppCompatActivity() {

    private lateinit var rootLayout: FrameLayout
    private lateinit var webView: AudioWebView
    private lateinit var splashOverlay: LinearLayout
    private lateinit var splashStatus: TextView

    @Volatile
    private var isPlayingOrDownloading = false
    private var lastBackAt = 0L

    private val folderPickerLauncher = registerForActivityResult(
        ActivityResultContracts.OpenDocumentTree()
    ) { uri: Uri? ->
        if (uri != null) {
            val infoJson = StorageHelper.setCustomTreeUri(uri)
            notifyJsFolderChanged(infoJson)
        }
    }

    private val legacyStoragePermLauncher = registerForActivityResult(
        ActivityResultContracts.RequestMultiplePermissions()
    ) { _ -> }

    @SuppressLint("SetJavaScriptEnabled")
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        StorageHelper.init(applicationContext)
        requestRuntimePermissionsIfNeeded()

        rootLayout = FrameLayout(this).apply {
            setBackgroundColor(Color.parseColor("#F6F7FB"))
        }

        webView = AudioWebView(this).apply {
            layoutParams = FrameLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT,
                ViewGroup.LayoutParams.MATCH_PARENT
            )
            setBackgroundColor(Color.parseColor("#F6F7FB"))
            isVerticalScrollBarEnabled = false
            overScrollMode = View.OVER_SCROLL_NEVER

            settings.apply {
                javaScriptEnabled = true
                domStorageEnabled = true
                databaseEnabled = true
                mediaPlaybackRequiresUserGesture = false
                mixedContentMode = WebSettings.MIXED_CONTENT_ALWAYS_ALLOW
                cacheMode = WebSettings.LOAD_DEFAULT
                textZoom = 100
                allowFileAccess = false
                allowContentAccess = false
            }

            addJavascriptInterface(AndroidBridge(), "AndroidBridge")
            webChromeClient = WebChromeClient()
            webViewClient = object : WebViewClient() {
                override fun onPageFinished(view: WebView?, url: String?) {
                    super.onPageFinished(view, url)
                    hideSplash()
                }
            }
        }

        splashOverlay = buildSplashOverlay()
        rootLayout.addView(webView)
        rootLayout.addView(splashOverlay)
        setContentView(rootLayout)

        setupBackHandling()
        bootPythonBackend()
    }

    private fun buildSplashOverlay(): LinearLayout {
        val dp = { v: Int ->
            TypedValue.applyDimension(
                TypedValue.COMPLEX_UNIT_DIP,
                v.toFloat(),
                resources.displayMetrics
            ).toInt()
        }

        val badge = TextView(this).apply {
            text = "♫"
            setTextColor(Color.WHITE)
            setTextSize(TypedValue.COMPLEX_UNIT_SP, 28f)
            gravity = Gravity.CENTER
            background = GradientDrawable(
                GradientDrawable.Orientation.TL_BR,
                intArrayOf(Color.parseColor("#797DFC"), Color.parseColor("#585BE8"))
            ).apply {
                cornerRadius = dp(18).toFloat()
            }
            layoutParams = LinearLayout.LayoutParams(dp(64), dp(64)).apply {
                bottomMargin = dp(16)
            }
        }

        val title = TextView(this).apply {
            text = "音乐搜索"
            setTextColor(Color.parseColor("#1B1E2E"))
            setTextSize(TypedValue.COMPLEX_UNIT_SP, 20f)
            typeface = Typeface.DEFAULT_BOLD
            gravity = Gravity.CENTER
        }

        splashStatus = TextView(this).apply {
            text = "正在准备曲库服务…"
            setTextColor(Color.parseColor("#7B819A"))
            setTextSize(TypedValue.COMPLEX_UNIT_SP, 13f)
            gravity = Gravity.CENTER
            layoutParams = LinearLayout.LayoutParams(
                ViewGroup.LayoutParams.WRAP_CONTENT,
                ViewGroup.LayoutParams.WRAP_CONTENT
            ).apply {
                topMargin = dp(6)
                bottomMargin = dp(18)
            }
        }

        val spinner = ProgressBar(this).apply {
            isIndeterminate = true
            layoutParams = LinearLayout.LayoutParams(dp(26), dp(26))
        }

        return LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            gravity = Gravity.CENTER
            setBackgroundColor(Color.parseColor("#F6F7FB"))
            layoutParams = FrameLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT,
                ViewGroup.LayoutParams.MATCH_PARENT
            )
            addView(badge)
            addView(title)
            addView(splashStatus)
            addView(spinner)
        }
    }

    private fun hideSplash() {
        if (splashOverlay.visibility == View.VISIBLE) {
            splashOverlay.animate()
                .alpha(0f)
                .setDuration(180L)
                .withEndAction {
                    splashOverlay.visibility = View.GONE
                }
                .start()
        }
    }

    private fun bootPythonBackend() {
        thread(name = "python-bootstrap", isDaemon = true) {
            try {
                if (!Python.isStarted()) {
                    Python.start(AndroidPlatform(applicationContext))
                }
                val py = Python.getInstance()
                val mod = py.getModule("mobile_server")
                val url = mod.callAttr(
                    "start_android_server",
                    filesDir.absolutePath,
                    cacheDir.absolutePath
                ).toString()

                runOnUiThread {
                    webView.loadUrl(url)
                }
            } catch (err: Throwable) {
                runOnUiThread {
                    splashStatus.setTextColor(Color.parseColor("#D93848"))
                    splashStatus.text = "服务启动失败：${err.message}"
                }
            }
        }
    }

    private fun requestRuntimePermissionsIfNeeded() {
        val needed = mutableListOf<String>()
        if (Build.VERSION.SDK_INT <= Build.VERSION_CODES.P) {
            if (ContextCompat.checkSelfPermission(
                    this,
                    Manifest.permission.WRITE_EXTERNAL_STORAGE
                ) != PackageManager.PERMISSION_GRANTED
            ) {
                needed.add(Manifest.permission.WRITE_EXTERNAL_STORAGE)
            }
        }
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.TIRAMISU) {
            if (ContextCompat.checkSelfPermission(
                    this,
                    Manifest.permission.POST_NOTIFICATIONS
                ) != PackageManager.PERMISSION_GRANTED
            ) {
                needed.add(Manifest.permission.POST_NOTIFICATIONS)
            }
        }
        if (needed.isNotEmpty()) {
            legacyStoragePermLauncher.launch(needed.toTypedArray())
        }
    }

    private fun setupBackHandling() {
        onBackPressedDispatcher.addCallback(this, object : OnBackPressedCallback(true) {
            override fun handleOnBackPressed() {
                webView.evaluateJavascript(
                    "(window.__handleAndroidBack && window.__handleAndroidBack()) || false"
                ) { result ->
                    if (result == "true") return@evaluateJavascript
                    if (isPlayingOrDownloading) {
                        // Move to background without cutting off music playback or active download
                        moveTaskToBack(true)
                        return@evaluateJavascript
                    }
                    val now = System.currentTimeMillis()
                    if (now - lastBackAt < 1900L) {
                        finish()
                    } else {
                        lastBackAt = now
                        Toast.makeText(this@MainActivity, "再按一次退出", Toast.LENGTH_SHORT).show()
                    }
                }
            }
        })
    }

    private fun notifyJsFolderChanged(infoJson: String) {
        val safeArg = JSONObject.quote(infoJson)
        runOnUiThread {
            webView.evaluateJavascript(
                "window.__onAndroidFolderChanged && window.__onAndroidFolderChanged($safeArg);",
                null
            )
        }
    }

    override fun onDestroy() {
        KeepAliveService.updateState(this, false, "")
        try {
            webView.destroy()
        } catch (_: Throwable) {
        }
        super.onDestroy()
    }

    inner class AndroidBridge {
        @JavascriptInterface
        fun getFolderInfo(): String {
            return StorageHelper.getFolderInfoJson()
        }

        @JavascriptInterface
        fun chooseFolder() {
            runOnUiThread {
                try {
                    val initial = StorageHelper.getSavedTreeUri()
                    folderPickerLauncher.launch(initial)
                } catch (e: Throwable) {
                    Toast.makeText(
                        this@MainActivity,
                        "当前系统不支持目录选择器，已使用默认下载文件夹",
                        Toast.LENGTH_SHORT
                    ).show()
                }
            }
        }

        @JavascriptInterface
        fun resetFolder(): String {
            val info = StorageHelper.resetToDefaultFolder()
            notifyJsFolderChanged(info)
            return info
        }

        @JavascriptInterface
        fun openSystemDownloads() {
            runOnUiThread {
                try {
                    val customUri = StorageHelper.getSavedTreeUri()
                    if (customUri != null) {
                        val docUri = DocumentsContract.buildDocumentUriUsingTree(
                            customUri,
                            DocumentsContract.getTreeDocumentId(customUri)
                        )
                        val viewIntent = Intent(Intent.ACTION_VIEW).apply {
                            setDataAndType(docUri, DocumentsContract.Document.MIME_TYPE_DIR)
                            addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION)
                        }
                        if (viewIntent.resolveActivity(packageManager) != null) {
                            startActivity(viewIntent)
                            return@runOnUiThread
                        }
                    }
                    startActivity(Intent(DownloadManager.ACTION_VIEW_DOWNLOADS))
                } catch (_: Throwable) {
                    Toast.makeText(
                        this@MainActivity,
                        "请在手机「文件管理」中查看已下载的歌曲",
                        Toast.LENGTH_SHORT
                    ).show()
                }
            }
        }

        @JavascriptInterface
        fun setKeepAlive(active: Boolean, title: String) {
            isPlayingOrDownloading = active
            webView.keepAliveInBackground = active
            KeepAliveService.updateState(this@MainActivity, active, title)
        }

        @JavascriptInterface
        fun applySystemBarTheme(isDark: Boolean) {
            runOnUiThread {
                try {
                    val bg = Color.parseColor(if (isDark) "#11131C" else "#F6F7FB")
                    val navBg = Color.parseColor(if (isDark) "#171A26" else "#FFFFFF")
                    window.statusBarColor = bg
                    window.navigationBarColor = navBg
                    val controller = WindowInsetsControllerCompat(window, window.decorView)
                    controller.isAppearanceLightStatusBars = !isDark
                    controller.isAppearanceLightNavigationBars = !isDark
                } catch (_: Throwable) {
                }
            }
        }
    }
}
