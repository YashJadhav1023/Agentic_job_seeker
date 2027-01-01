package com.yashjadhav.agentic_job_seeker

import android.app.Activity
import android.content.Intent
import android.os.SystemClock
import io.flutter.plugin.common.BinaryMessenger
import io.flutter.plugin.common.MethodCall
import io.flutter.plugin.common.MethodChannel
import java.io.File

/** The Android side of lib/native/native_bridge.dart. */
internal class NativeBridge(private val activity: Activity, messenger: BinaryMessenger) {
    private val channel = MethodChannel(messenger, "nextrole/native")

    /** A tap on the notification that Flutter did not fetch yet. */
    private var tapped: Map<String, Any>? = null

    init {
        channel.setMethodCallHandler { call, result ->
            when (call.method) {
                "setLook" -> {
                    look(call)?.let { it.apply(activity); it.save(activity) }
                    result.success(null)
                }
                "showRun" -> facts(call).let {
                    if (it == null) result.error("facts", null, null)
                    else result.success(RunNotice.show(activity.applicationContext, it))
                }
                "hideRun" -> {
                    if (call.argument<Boolean>("forget") == true) RunNotice.forget(activity.applicationContext)
                    else RunNotice.hide(activity.applicationContext)
                    result.success(null)
                }
                "takeTap" -> {
                    result.success(tapped)
                    tapped = null
                }
                "privateFolder" -> {
                    // Android never puts this folder into a backup or a transfer.
                    val dir = File(activity.noBackupFilesDir, "server-answers")
                    if (dir.isDirectory || dir.mkdirs()) result.success(dir.path) else result.error("folder", null, null)
                }
                else -> result.notImplemented()
            }
        }
    }

    /** Keeps what a tap on the notification asks for. True when it was one. */
    fun take(intent: Intent?): Boolean {
        val run = NoticeRules.runId(intent?.getStringExtra(RunNotice.EXTRA_RUN)) ?: return false
        // Android starts the app again from the list of recent apps with the same intent.
        if (intent!!.flags and Intent.FLAG_ACTIVITY_LAUNCHED_FROM_HISTORY != 0) return false
        tapped = mapOf("run" to run, "stop" to intent.getBooleanExtra(RunNotice.EXTRA_STOP, false))
        intent.removeExtra(RunNotice.EXTRA_RUN)
        channel.invokeMethod("tapped", null)
        return true
    }

    fun close() = channel.setMethodCallHandler(null)

    private fun look(call: MethodCall): Look? {
        return Look(
            call.argument<String>("palette") ?: return null,
            call.argument<Boolean>("dark") ?: return null,
            call.argument<Number>("ground")?.toInt() ?: return null,
            call.argument<Number>("accent")?.toInt() ?: return null,
        )
    }

    private fun facts(call: MethodCall): RunNotice.Facts? {
        return RunNotice.Facts(
            run = NoticeRules.runId(call.argument<String>("run")) ?: return null,
            title = call.argument<String>("title") ?: return null,
            live = call.argument<String>("live") ?: return null,
            seen = call.argument<String>("seen") ?: return null,
            isLive = call.argument<Boolean>("isLive") ?: false,
            done = call.argument<Int>("done") ?: -1,
            total = call.argument<Int>("total") ?: 0,
            canStop = call.argument<Boolean>("canStop") ?: false,
            heardAt = call.argument<Number>("heardAt")?.toLong() ?: return null,
            endsAt = SystemClock.elapsedRealtime() + (call.argument<Number>("stayMs")?.toLong() ?: return null),
        )
    }
}
