package com.yashjadhav.agentic_job_seeker

import android.app.AlarmManager
import android.app.Notification
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import android.graphics.drawable.Icon
import android.os.Build
import android.os.SystemClock

/**
 * The quiet notification of the task that runs now.
 *
 * It only repeats what the app last heard from the server. The server sends no progress to a closed app, so
 * the words change to "Last seen 9:05" when the app leaves the screen, and Android itself removes the
 * notification after a while, also when the app is no longer alive.
 */
internal object RunNotice {
    const val EXTRA_RUN = "nextrole.run"
    const val EXTRA_STOP = "nextrole.stop"
    const val EXTRA_ENDS = "nextrole.ends"
    private const val CHANNEL = "nextrole_running"
    private const val TAG = "nextrole_run"
    private const val ID = 4101
    private const val SWIPED = "swiped_run"

    /** The words come from lib/native/run_notice.dart, where they are tested. */
    class Facts(
        val run: String,
        val title: String,
        val live: String,
        val seen: String,
        val isLive: Boolean,
        val done: Int,
        val total: Int,
        val canStop: Boolean,
        val heardAt: Long,
        val endsAt: Long,
    )

    private var last: Facts? = null

    /** False from the moment the app leaves the screen. */
    private var onScreen = false

    /** -> shown, swiped (by the owner, for this task), off (not allowed) or ended (the news is too old). */
    fun show(context: Context, facts: Facts): String {
        last = facts
        return post(context, facts)
    }

    fun onScreen(context: Context, value: Boolean) {
        onScreen = value
        // Coming back changes nothing: the next answer of the server does.
        if (!value) last?.let { post(context, it) }
    }

    fun hide(context: Context) {
        last = null
        manager(context)?.cancel(TAG, ID)
        if (Build.VERSION.SDK_INT < Build.VERSION_CODES.O) {
            alarms(context)?.cancel(broadcast(context, RunNoticeReceiver.ENDED, "", 0))
        }
    }

    /** Another server: what was swiped away there says nothing about this one. */
    fun forget(context: Context) {
        hide(context)
        Look.prefs(context).edit().remove(SWIPED).apply()
    }

    fun swiped(context: Context, run: String) {
        if (last?.run == run) last = null
        Look.prefs(context).edit().putString(SWIPED, run).apply()
    }

    private fun post(context: Context, facts: Facts): String {
        val manager = manager(context) ?: return "off"
        val stay = NoticeRules.stayMs(facts.endsAt - SystemClock.elapsedRealtime())
        if (stay == 0L) {
            hide(context)
            return "ended"
        }
        if (Look.prefs(context).getString(SWIPED, null) == facts.run) return "swiped"
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
            manager.createNotificationChannel(
                NotificationChannel(
                    CHANNEL, context.getString(R.string.run_channel), NotificationManager.IMPORTANCE_LOW
                ).apply {
                    description = context.getString(R.string.run_channel_about)
                    setShowBadge(false)
                    lockscreenVisibility = Notification.VISIBILITY_PRIVATE
                }
            )
            if (manager.getNotificationChannel(CHANNEL)?.importance == NotificationManager.IMPORTANCE_NONE) return "off"
        }
        // The app asks for the permission for its alerts. This never asks again.
        if (!manager.areNotificationsEnabled()) return "off"
        return try {
            manager.notify(TAG, ID, build(context, facts, stay))
            if (Build.VERSION.SDK_INT < Build.VERSION_CODES.O) {
                alarms(context)?.set(
                    AlarmManager.ELAPSED_REALTIME, facts.endsAt,
                    broadcast(context, RunNoticeReceiver.ENDED, facts.run, facts.endsAt)
                )
            }
            "shown"
        } catch (_: SecurityException) {
            "off"
        }
    }

    private fun build(context: Context, facts: Facts, stay: Long): Notification {
        val live = onScreen && facts.isLive
        val text = if (live) facts.live else facts.seen
        val accent = Look.orFirst(context).accent
        val builder = plain(context)
            .setSmallIcon(R.drawable.ic_notice)
            .setColor(accent)
            .setContentTitle(facts.title)
            .setContentText(text)
            .setWhen(facts.heardAt)
            .setShowWhen(true)
            .setOnlyAlertOnce(true)
            .setLocalOnly(true)
            .setOngoing(live)
            .setCategory(Notification.CATEGORY_PROGRESS)
            .setVisibility(Notification.VISIBILITY_PRIVATE)
            .setPublicVersion(
                plain(context).setSmallIcon(R.drawable.ic_notice).setColor(accent)
                    .setContentTitle(context.getString(R.string.run_public)).build()
            )
            .setContentIntent(open(context, facts.run, stop = false))
            .setDeleteIntent(broadcast(context, RunNoticeReceiver.GONE, facts.run, facts.endsAt))
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) builder.setTimeoutAfter(stay)
        if (facts.canStop) {
            builder.addAction(
                Notification.Action.Builder(
                    null as Icon?, context.getString(R.string.run_stop), open(context, facts.run, stop = true)
                ).apply {
                    if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.S) setAuthenticationRequired(true)
                }.build()
            )
        }
        when {
            !NoticeRules.hasCount(facts.done, facts.total) ->
                builder.setStyle(Notification.BigTextStyle().bigText(text))
            Build.VERSION.SDK_INT >= Build.VERSION_CODES.BAKLAVA ->
                builder.setStyle(
                    Notification.ProgressStyle()
                        .setProgressSegments(listOf(Notification.ProgressStyle.Segment(facts.total).setColor(accent)))
                        .setProgress(facts.done)
                )
            else -> builder.setProgress(facts.total, facts.done, false)
        }
        return builder.build()
    }

    @Suppress("DEPRECATION")
    private fun plain(context: Context) =
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) Notification.Builder(context, CHANNEL)
        else Notification.Builder(context).setPriority(Notification.PRIORITY_LOW)

    /** Stop opens the app, which asks its own question first. Nothing is stopped from here. */
    private fun open(context: Context, run: String, stop: Boolean): PendingIntent = PendingIntent.getActivity(
        context, if (stop) 2 else 1,
        Intent(context, MainActivity::class.java)
            .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK or Intent.FLAG_ACTIVITY_SINGLE_TOP)
            .putExtra(EXTRA_RUN, run).putExtra(EXTRA_STOP, stop),
        PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE
    )

    private fun broadcast(context: Context, action: String, run: String, ends: Long): PendingIntent =
        PendingIntent.getBroadcast(
            context, 3,
            Intent(context, RunNoticeReceiver::class.java).setAction(action)
                .putExtra(EXTRA_RUN, run).putExtra(EXTRA_ENDS, ends),
            PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE
        )

    private fun manager(context: Context) = context.getSystemService(NotificationManager::class.java)
    private fun alarms(context: Context) = context.getSystemService(AlarmManager::class.java)
}

class RunNoticeReceiver : BroadcastReceiver() {
    override fun onReceive(context: Context, intent: Intent) {
        when (intent.action) {
            ENDED -> RunNotice.hide(context)
            GONE -> {
                val run = NoticeRules.runId(intent.getStringExtra(RunNotice.EXTRA_RUN)) ?: return
                val ends = intent.getLongExtra(RunNotice.EXTRA_ENDS, 0)
                if (NoticeRules.swiped(SystemClock.elapsedRealtime(), ends)) RunNotice.swiped(context, run)
            }
        }
    }

    internal companion object {
        const val GONE = "com.yashjadhav.agentic_job_seeker.RUN_GONE"
        const val ENDED = "com.yashjadhav.agentic_job_seeker.RUN_ENDED"
    }
}
