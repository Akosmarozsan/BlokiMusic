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
        const val RUNNING = "Fut, ez pár percig is eltarthat. Addig ne lépj ki az appból."
    }

    private val main = Handler(Looper.getMainLooper())
    private val tick = Runnable { show() }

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
    }

    override fun onResume() {
        super.onResume()
        screen = this          // here: a second copy of the screen takes it over, and gives it back on its way out
        show()
    }

    override fun onPause() {
        main.removeCallbacks(tick)
        super.onPause()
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
        main.removeCallbacks(tick)
        val text = if (running) {
            main.postDelayed(tick, 1000)
            saved()?.let { RUNNING + "\n\n" + report(it) } ?: RUNNING
        } else {
            if (said.isEmpty()) said = lastRun()
            said
        }
        // setting it again would drop what is being selected
        if (result.text.toString() != text) result.text = text
    }

    /** What proba.py has written so far, see allapot.json there. */
    private fun state() = File(filesDir, "proba/allapot.json")

    private fun saved(): JSONObject? = try {
        JSONObject(state().readText())
    } catch (e: Exception) {
        null               // none yet
    }

    /** The last run of an app that Android has ended since. */
    private fun lastRun(): String {
        val answer = saved() ?: return ""
        if (answer.optString("now").isNotEmpty()) return "Az előző próba félbeszakadt.\n\n" + report(answer)
        answer.remove("now")
        return outcome(answer)
    }

    private fun outcome(answer: JSONObject): String =
        (if (answer.getBoolean("ok")) "Sikerült." else answer.getString("error")) + "\n\n" + report(answer)

    /** Which app on which phone, and the JSON. */
    private fun report(answer: JSONObject): String {
        val version = packageManager.getPackageInfo(packageName, 0).versionName
        // Android's JSON writes / as \/, which would spoil every path and link in a copied result
        return "BlokiMusic próba $version, Android ${Build.VERSION.RELEASE}, ${Build.MODEL}\n" +
            answer.toString(2).replace("\\/", "/")
    }

    private fun run(link: String) {
        if (running) return
        running = true
        state().delete()       // or the one before would be shown as this one's news
        show()
        val app = applicationContext
        thread {
            val answer = trial(app, link)
            main.post {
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
        outcome(JSONObject(json))
    } catch (e: Throwable) {
        "Nem indult el a Python.\n\n" + e.stackTraceToString()
    }
}
