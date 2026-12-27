import os

# 1. Chèn quyền và Service vào AndroidManifest.xml gốc (tránh lỗi Manifest Merger)
m_path = "android/app/src/main/AndroidManifest.xml"
m_txt = open(m_path).read()
perms = """    <uses-permission android:name="android.permission.INTERNET" />
    <uses-permission android:name="android.permission.SYSTEM_ALERT_WINDOW" />
    <uses-permission android:name="android.permission.FOREGROUND_SERVICE" />
    <uses-permission android:name="android.permission.FOREGROUND_SERVICE_SPECIAL_USE" />
    <uses-permission android:name="android.permission.POST_NOTIFICATIONS" />
    <uses-permission android:name="android.permission.REQUEST_IGNORE_BATTERY_OPTIMIZATIONS" />
"""
svc_xml = """        <service
            android:name=".LockOverlayService"
            android:enabled="true"
            android:exported="false"
            android:foregroundServiceType="specialUse">
            <property
                android:name="android.app.PROPERTY_SPECIAL_USE_FGS_SUBTYPE"
                android:value="Screen time lock" />
        </service>
    </application>"""

m_txt = m_txt.replace("<application", perms + "    <application", 1)
m_txt = m_txt.replace("</application>", svc_xml, 1)
open(m_path, "w").write(m_txt)

# 2. Tạo MainActivity.kt và LockOverlayService.kt
pkg = "android/app/src/main/kotlin/com/example/screen_time_guard"
os.makedirs(pkg, exist_ok=True)

main_kt = """package com.example.screen_time_guard

import android.content.Context
import android.content.Intent
import android.net.Uri
import android.os.Build
import android.provider.Settings
import io.flutter.embedding.android.FlutterActivity
import io.flutter.embedding.engine.FlutterEngine
import io.flutter.plugin.common.MethodChannel

class MainActivity : FlutterActivity() {
    override fun configureFlutterEngine(flutterEngine: FlutterEngine) {
        super.configureFlutterEngine(flutterEngine)
        MethodChannel(flutterEngine.dartExecutor.binaryMessenger, "com.example.screen_time_guard/control")
            .setMethodCallHandler { call, result ->
                val prefs = getSharedPreferences("guard_prefs", Context.MODE_PRIVATE)
                when (call.method) {
                    "checkOverlayPermission" -> result.success(Settings.canDrawOverlays(this))
                    "requestOverlayPermission" -> {
                        startActivity(Intent(Settings.ACTION_MANAGE_OVERLAY_PERMISSION, Uri.parse("package:$packageName")))
                        result.success(true)
                    }
                    "requestBatteryOptimization" -> {
                        try {
                            startActivity(Intent(Settings.ACTION_REQUEST_IGNORE_BATTERY_OPTIMIZATIONS, Uri.parse("package:$packageName")))
                        } catch (_: Exception) {
                            startActivity(Intent(Settings.ACTION_IGNORE_BATTERY_OPTIMIZATION_SETTINGS))
                        }
                        result.success(true)
                    }
                    "startGuard" -> {
                        prefs.edit()
                            .putString("pin", call.argument<String>("pin") ?: "1234")
                            .putString("botToken", call.argument<String>("botToken") ?: "")
                            .putInt("remainingSeconds", (call.argument<Int>("minutes") ?: 30) * 60)
                            .putBoolean("isRunning", true)
                            .putBoolean("isLocked", false)
                            .apply()
                        val svc = Intent(this, LockOverlayService::class.java)
                        if (Build.VERSION.SDK_INT >= 26) startForegroundService(svc) else startService(svc)
                        result.success(true)
                    }
                    "stopGuard" -> {
                        prefs.edit().putBoolean("isRunning", false).putBoolean("isLocked", false).apply()
                        stopService(Intent(this, LockOverlayService::class.java))
                        result.success(true)
                    }
                    "getStatus" -> result.success(mapOf(
                        "isRunning" to prefs.getBoolean("isRunning", false),
                        "isLocked" to prefs.getBoolean("isLocked", false),
                        "remainingSeconds" to prefs.getInt("remainingSeconds", 0),
                        "pin" to (prefs.getString("pin", "1234") ?: "1234"),
                        "botToken" to (prefs.getString("botToken", "") ?: "")
                    ))
                    else -> result.notImplemented()
                }
            }
    }
}
"""
open(f"{pkg}/MainActivity.kt", "w").write(main_kt)

svc_kt = """package com.example.screen_time_guard

import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.Service
import android.content.Context
import android.content.Intent
import android.graphics.Color
import android.graphics.PixelFormat
import android.graphics.Typeface
import android.os.Build
import android.os.Handler
import android.os.IBinder
import android.os.Looper
import android.os.PowerManager
import android.provider.Settings
import android.view.Gravity
import android.view.KeyEvent
import android.view.View
import android.view.WindowManager
import android.widget.Button
import android.widget.GridLayout
import android.widget.LinearLayout
import android.widget.TextView
import androidx.core.app.NotificationCompat
import org.json.JSONObject
import java.net.URL
import java.net.URLEncoder

class LockOverlayService : Service() {
    private val handler = Handler(Looper.getMainLooper())
    private var wm: WindowManager? = null
    private var view: View? = null
    @Volatile private var active = false
    private var pinInput = ""
    private var addMins = 30
    private var pinTv: TextView? = null
    private var errTv: TextView? = null

    private val ticker = object : Runnable {
        override fun run() {
            if (!active) return
            val prefs = getSharedPreferences("guard_prefs", Context.MODE_PRIVATE)
            if (!prefs.getBoolean("isRunning", false)) {
                hideOverlay()
                stopSelf()
                return
            }
            val pm = getSystemService(Context.POWER_SERVICE) as PowerManager
            var locked = prefs.getBoolean("isLocked", false)
            var rem = prefs.getInt("remainingSeconds", 0)
            if (!locked && pm.isInteractive) {
                rem -= 1
                if (rem <= 0) {
                    rem = 0
                    locked = true
                    prefs.edit().putBoolean("isLocked", true).putInt("remainingSeconds", 0).apply()
                } else {
                    prefs.edit().putInt("remainingSeconds", rem).apply()
                }
            }
            if (locked) showOverlay() else hideOverlay()
            handler.postDelayed(this, 1000)
        }
    }

    override fun onCreate() {
        super.onCreate()
        active = true
        wm = getSystemService(Context.WINDOW_SERVICE) as WindowManager
        if (Build.VERSION.SDK_INT >= 26) {
            val ch = NotificationChannel("guard_ch", "Guard", NotificationManager.IMPORTANCE_LOW)
            getSystemService(NotificationManager::class.java).createNotificationChannel(ch)
        }
        val notif = NotificationCompat.Builder(this, "guard_ch")
            .setContentTitle("Quan ly thoi gian")
            .setSmallIcon(android.R.drawable.ic_lock_idle_lock)
            .build()
        startForeground(1001, notif)
        handler.post(ticker)

        Thread {
            val host = "https://telegram.org"
            while (active) {
                try {
                    val prefs = getSharedPreferences("guard_prefs", Context.MODE_PRIVATE)
                    val tk = prefs.getString("botToken", "") ?: ""
                    if (tk.isNotBlank()) {
                        val lid = prefs.getLong("lastUpdateId", 0L)
                        val json = JSONObject(URL(host + tk + "/getUpdates?offset=" + (lid + 1) + "&timeout=1").readText())
                        if (json.optBoolean("ok")) {
                            val arr = json.getJSONArray("result")
                            for (i in 0 until arr.length()) {
                                val u = arr.getJSONObject(i)
                                prefs.edit().putLong("lastUpdateId", u.getLong("update_id")).apply()
                                val m = u.optJSONObject("message") ?: continue
                                val cid = m.getJSONObject("chat").getLong("id")
                                val txt = m.optString("text", "").trim()
                                when {
                                    txt.startsWith("/unlock") -> {
                                        val mins = txt.split(" ").getOrNull(1)?.toIntOrNull() ?: 30
                                        prefs.edit().putBoolean("isRunning", true).putBoolean("isLocked", false).putInt("remainingSeconds", mins * 60).apply()
                                        handler.post { hideOverlay() }
                                        URL(host + tk + "/sendMessage?chat_id=" + cid + "&text=" + URLEncoder.encode("Da mo khoa +$mins phut", "UTF-8")).readText()
                                    }
                                    txt.startsWith("/lock") -> {
                                        prefs.edit().putBoolean("isRunning", true).putBoolean("isLocked", true).putInt("remainingSeconds", 0).apply()
                                        handler.post { showOverlay() }
                                        URL(host + tk + "/sendMessage?chat_id=" + cid + "&text=" + URLEncoder.encode("Da khoa ngay!", "UTF-8")).readText()
                                    }
                                    txt.startsWith("/status") -> {
                                        val r = prefs.getInt("remainingSeconds", 0)
URL(host + tk + "/sendMessage?chat_id=" + cid + "&text=" + URLEncoder.encode("Con lai: ${r / 60}p ${r % 60}s", "UTF-8")).readText()
}
}
}
}
}
} catch (_: Exception) {}
try { Thread.sleep(3500) } catch (_: Exception) { break }
}
}.start()
}
override fun onStartCommand(intent: Intent?, flags: Int, startId: Int): Int = START_STICKY
override fun onDestroy() {
active = false
handler.removeCallbacks(ticker)
hideOverlay()
super.onDestroy()
}
override fun onBind(intent: Intent?): IBinder? = null
private fun showOverlay() {
if (view != null || !Settings.canDrawOverlays(this)) return
pinInput = ""
val root = object : LinearLayout(this) {
override fun dispatchKeyEvent(e: KeyEvent): Boolean = true
}.apply {
orientation = LinearLayout.VERTICAL
gravity = Gravity.CENTER
setBackgroundColor(Color.parseColor("#F2121212"))
setPadding(40, 60, 40, 60)
}
root.addView(TextView(this).apply {
text = "HET THOI GIAN XEM DIEN THOAI"
setTextColor(Color.RED)
textSize = 22f
typeface = Typeface.DEFAULT_BOLD
gravity = Gravity.CENTER
})
val durBtn = Button(this).apply {
text = "Cap them: $addMins phut (Bam de doi)"
setOnClickListener {
addMins = if (addMins == 15) 30 else if (addMins == 30) 60 else 15
text = "Cap them: $addMins phut (Bam de doi)"
}
}
root.addView(durBtn)
pinTv = TextView(this).apply { text = "----"; setTextColor(Color.WHITE); textSize = 28f; gravity = Gravity.CENTER }
errTv = TextView(this).apply { text = ""; setTextColor(Color.YELLOW); textSize = 14f; gravity = Gravity.CENTER }
root.addView(pinTv)
root.addView(errTv)
val grid = GridLayout(this).apply { columnCount = 3 }
for (k in listOf("1", "2", "3", "4", "5", "6", "7", "8", "9", "Xoa", "0", "Mo")) {
val b = Button(this).apply {
text = k
textSize = 18f
setOnClickListener {
val real = getSharedPreferences("guard_prefs", Context.MODE_PRIVATE).getString("pin", "1234") ?: "1234"
errTv?.text = ""
if (k == "Xoa") {
pinInput = ""
pinTv?.text = "----"
} else if (k == "Mo") {
if (pinInput == real) {
getSharedPreferences("guard_prefs", Context.MODE_PRIVATE).edit()
.putBoolean("isLocked", false)
.putInt("remainingSeconds", addMins * 60)
.apply()
hideOverlay()
} else {
pinInput = ""
pinTv?.text = "----"
errTv?.text = "Sai ma PIN!"
}
} else if (pinInput.length < 8) {
pinInput += k
pinTv?.text = "*".repeat(pinInput.length)
}
}
}
grid.addView(b, GridLayout.LayoutParams().apply { width = 200; height = 130; setMargins(8, 8, 8, 8) })
}
root.addView(grid)
val overlayType = if (Build.VERSION.SDK_INT >= 26) {
WindowManager.LayoutParams.TYPE_APPLICATION_OVERLAY
} else {
@Suppress("DEPRECATION")
WindowManager.LayoutParams.TYPE_PHONE
}
val lp = WindowManager.LayoutParams(
WindowManager.LayoutParams.MATCH_PARENT,
WindowManager.LayoutParams.MATCH_PARENT,
overlayType,
WindowManager.LayoutParams.FLAG_LAYOUT_IN_SCREEN or WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON,
PixelFormat.OPAQUE
)
view = root
wm?.addView(root, lp)
}
private fun hideOverlay() {
val v = view ?: return
try { wm?.removeView(v) } catch (_: Exception) {}
view = null
}
}
"""
open(f"{pkg}/LockOverlayService.kt", "w").write(svc_kt)
g = "android/app/build.gradle.kts"
if os.path.exists(g):
    txt = open(g).read().replace("minSdk = flutter.minSdkVersion", "minSdk = 23")
    txt += '\nandroid {\n    lint {\n        checkReleaseBuilds = false\n        abortOnError = false\n    }\n    buildTypes {\n        getByName("release") {\n            isMinifyEnabled = false\n            isShrinkResources = false\n        }\n    }\n}\n'
    open(g, "w").write(txt)

s = "android/settings.gradle.kts"
if os.path.exists(s):
    stxt = open(s).read()
    mirrors = 'maven("https://aliyun.com")\n        maven("https://aliyun.com")\n        maven("https://aliyun.com")\n        mavenCentral()'
    stxt = stxt.replace("mavenCentral()", mirrors)
    open(s, "w").write(stxt)
