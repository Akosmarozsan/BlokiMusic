package io.github.akosmarozsan.blokimusic

import android.app.Activity
import android.content.Context
import android.content.res.Configuration
import android.os.Build
import android.os.Bundle
import android.os.Handler
import android.os.Looper
import android.text.InputType
import android.view.View
import android.view.Window
import android.view.WindowInsets
import android.view.WindowInsetsController
import android.view.inputmethod.InputMethodManager
import android.widget.Button
import android.widget.EditText
import android.widget.LinearLayout
import android.widget.ScrollView
import android.widget.TextView
import com.chaquo.python.Python
import com.chaquo.python.android.AndroidPlatform
import org.json.JSONObject
import java.io.File
import kotlin.concurrent.thread

/** The trial's only screen: it runs proba.py and shows what that says. */
class ProbaActivity : Activity() {

    // Kept for the whole process: a run goes on when the screen is rebuilt, and there is never a second one.
    private companion object {
        var running = false
        var said = ""
        var screen: ProbaActivity? = null
    }

    private lateinit var root: ScrollView
    private lateinit var start: Button
    private lateinit var result: TextView

    override fun onCreate(savedInstanceState: Bundle?) {
        // DayNight exists from Android 10
        setTheme(
            if (Build.VERSION.SDK_INT >= 29) android.R.style.Theme_DeviceDefault_DayNight
            else android.R.style.Theme_DeviceDefault
        )
        super.onCreate(savedInstanceState)
        requestWindowFeature(Window.FEATURE_NO_TITLE)

        val heading = TextView(this).apply {
            text = "BlokiMusic próba"
            textSize = 22f
        }
        val link = EditText(this).apply {
            id = android.R.id.edit          // with an id the typed link survives a rebuilt screen
            hint = "YouTube-link (üresen a beépített minta fut)"
            inputType = InputType.TYPE_CLASS_TEXT or InputType.TYPE_TEXT_VARIATION_URI
        }
        start = Button(this).apply {
            text = "Indítás"
            setOnClickListener {
                // a typed link's field lets go of the focus and the keyboard, see the column below
                (parent as View).requestFocus()
                getSystemService(InputMethodManager::class.java).hideSoftInputFromWindow(windowToken, 0)
                run(link.text.toString())
            }
        }
        result = TextView(this).apply { setTextIsSelectable(true) }

        val column = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            // or the link field has the focus, and turning the phone covers the screen with the keyboard
            isFocusableInTouchMode = true
            val pad = (16 * resources.displayMetrics.density).toInt()
            setPadding(pad, pad, pad, pad)
            addView(heading)
            addView(link)
            addView(start)
            addView(result)
        }
        root = ScrollView(this).apply { addView(column) }
        setContentView(root)
        keepClearOfSystemBars()

        screen = this
        show()
    }

    override fun onDestroy() {
        if (screen === this) screen = null
        super.onDestroy()
    }

    /** From Android 15 the window reaches under the bars, the camera hole and the keyboard. */
    private fun keepClearOfSystemBars() {
        if (Build.VERSION.SDK_INT < 35) return     // below that the system keeps the window clear itself
        root.setOnApplyWindowInsetsListener { view, insets ->
            val taken = insets.getInsets(
                WindowInsets.Type.systemBars() or WindowInsets.Type.displayCutout() or WindowInsets.Type.ime()
            )
            view.setPadding(taken.left, taken.top, taken.right, taken.bottom)
            WindowInsets.CONSUMED
        }
        // dark icons on the light background
        val night = resources.configuration.uiMode and Configuration.UI_MODE_NIGHT_MASK
        val light = WindowInsetsController.APPEARANCE_LIGHT_STATUS_BARS or
            WindowInsetsController.APPEARANCE_LIGHT_NAVIGATION_BARS
        window.insetsController?.setSystemBarsAppearance(
            if (night == Configuration.UI_MODE_NIGHT_YES) 0 else light, light
        )
    }

    private fun show() {
        start.isEnabled = !running
        root.keepScreenOn = running
        result.text = if (running) "Fut, ez pár percig is eltarthat…" else said
    }

    private fun run(link: String) {
        if (running) return
        running = true
        show()
        val app = applicationContext
        thread {
            val answer = trial(app, link)
            Handler(Looper.getMainLooper()).post {
                said = answer
                running = false
                screen?.show()
            }
        }
    }

    /** Off the main thread: it takes minutes. */
    private fun trial(app: Context, link: String): String = try {
        if (!Python.isStarted()) Python.start(AndroidPlatform(app))
        val json = Python.getInstance().getModule("proba").callAttr(
            "run", app.applicationInfo.nativeLibraryDir, File(app.filesDir, "proba").path, link
        ).toString()
        val answer = JSONObject(json)
        val first = if (answer.getBoolean("ok")) "Sikerült." else answer.getString("error")
        // Android's JSON writes / as \/, which would spoil every path and link in a copied result
        first + "\n\n" + answer.toString(2).replace("\\/", "/")
    } catch (e: Throwable) {
        "Nem indult el a Python.\n\n" + e.stackTraceToString()
    }
}
