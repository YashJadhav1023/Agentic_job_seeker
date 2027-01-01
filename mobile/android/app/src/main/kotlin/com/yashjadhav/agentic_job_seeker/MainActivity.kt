package com.yashjadhav.agentic_job_seeker

import android.app.Notification
import android.app.NotificationChannel
import android.app.NotificationManager
import android.content.Intent
import android.os.Build
import android.os.Bundle
import io.flutter.embedding.android.FlutterActivity
import io.flutter.embedding.engine.FlutterEngine

class MainActivity : FlutterActivity() {
    private var updates: DirectUpdates? = null
    private var native: NativeBridge? = null

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        // After super: FlutterActivity sets its own theme and a grey status bar there.
        Look.orFirst(this).apply(this)
        // A restored app shows the page it was on, not the tap that once opened it.
        if (savedInstanceState == null) native?.take(intent)
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
            val channel = NotificationChannel(
                "nextrole_urgent",
                "Urgent Job Alerts",
                NotificationManager.IMPORTANCE_HIGH
            ).apply {
                description = "Immediate alerts when NextRole needs an answer, login, or OTP."
                enableVibration(true)
                lockscreenVisibility = Notification.VISIBILITY_PRIVATE
            }
            getSystemService(NotificationManager::class.java)?.createNotificationChannel(channel)
        }
    }

    /**
     * The saved theme, so the first Flutter frame has the colour of the splash. The extras of the
     * intent are not used: other apps can open this activity.
     */
    override fun getDartEntrypointArgs(): List<String> =
        Look.saved(this)?.let { listOf("--look=${it.palette}-${if (it.dark) "dark" else "light"}") } ?: emptyList()

    override fun onNewIntent(intent: Intent) {
        super.onNewIntent(intent)
        native?.take(intent)
    }

    override fun onStart() {
        super.onStart()
        RunNotice.onScreen(applicationContext, true)
    }

    override fun onStop() {
        RunNotice.onScreen(applicationContext, false)
        super.onStop()
    }

    override fun configureFlutterEngine(flutterEngine: FlutterEngine) {
        super.configureFlutterEngine(flutterEngine)
        updates = DirectUpdates(this, flutterEngine.dartExecutor.binaryMessenger)
        native = NativeBridge(this, flutterEngine.dartExecutor.binaryMessenger)
    }

    override fun cleanUpFlutterEngine(flutterEngine: FlutterEngine) {
        updates?.close()
        updates = null
        native?.close()
        native = null
        super.cleanUpFlutterEngine(flutterEngine)
    }
}
