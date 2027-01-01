package com.yashjadhav.agentic_job_seeker

import android.app.Activity
import android.content.Context
import android.graphics.Color
import android.graphics.drawable.ColorDrawable
import android.os.Build
import android.view.WindowManager
import androidx.core.content.ContextCompat
import androidx.core.view.WindowCompat

/**
 * The theme chosen in the app, kept where Android can read it before Flutter runs.
 * Only the colours, nothing private.
 */
internal data class Look(val palette: String, val dark: Boolean, val ground: Int, val accent: Int) {

    /** Window colour and bar icons, so nothing else shows before the first frame or behind it. */
    fun apply(activity: Activity) {
        val window = activity.window
        window.setBackgroundDrawable(ColorDrawable(ground))
        WindowCompat.setDecorFitsSystemWindows(window, false)
        if (Build.VERSION.SDK_INT < Build.VERSION_CODES.VANILLA_ICE_CREAM) {
            @Suppress("DEPRECATION")
            window.statusBarColor = Color.TRANSPARENT
            // Android 7 cannot draw dark buttons, so a light page keeps a black strip there.
            val clear = dark || Build.VERSION.SDK_INT >= Build.VERSION_CODES.O
            @Suppress("DEPRECATION")
            window.navigationBarColor = if (clear) Color.TRANSPARENT else Color.BLACK
        }
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.Q) {
            window.isNavigationBarContrastEnforced = false
        }
        // What Android 15 does for every app: the page also reaches beside the camera on a phone
        // on its side. Flutter gets the insets.
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.R) {
            window.attributes = window.attributes.apply {
                layoutInDisplayCutoutMode = WindowManager.LayoutParams.LAYOUT_IN_DISPLAY_CUTOUT_MODE_ALWAYS
            }
        }
        WindowCompat.getInsetsController(window, window.decorView).apply {
            isAppearanceLightStatusBars = !dark
            isAppearanceLightNavigationBars = !dark
        }
    }

    fun save(activity: Activity) {
        prefs(activity).edit()
            .putString(PALETTE, palette).putBoolean(DARK, dark)
            .putInt(GROUND, ground).putInt(ACCENT, accent).apply()
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.S) {
            activity.splashScreen.setSplashScreenTheme(
                when {
                    palette == "plum" && dark -> R.style.LaunchTheme_PlumDark
                    palette == "plum" -> R.style.LaunchTheme_PlumLight
                    dark -> R.style.LaunchTheme_BlueDark
                    else -> R.style.LaunchTheme_BlueLight
                }
            )
        }
    }

    companion object {
        private const val PALETTE = "palette"
        private const val DARK = "dark"
        private const val GROUND = "ground"
        private const val ACCENT = "accent"

        fun prefs(context: Context) = context.getSharedPreferences("nextrole_native", Context.MODE_PRIVATE)

        /** Null before the first start of a version that saves it. */
        fun saved(context: Context): Look? = prefs(context).let {
            val palette = it.getString(PALETTE, null) ?: return null
            Look(palette, it.getBoolean(DARK, false), it.getInt(GROUND, 0), it.getInt(ACCENT, 0))
        }

        fun orFirst(context: Context) = saved(context) ?: Look(
            "blue", false,
            ContextCompat.getColor(context, R.color.ground_blue_light),
            ContextCompat.getColor(context, R.color.notice_accent)
        )
    }
}
