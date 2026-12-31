package io.github.akosmarozsan.blokimusic

import android.content.Intent
import android.os.Build
import android.os.SystemClock
import android.util.Log
import androidx.test.ext.junit.runners.AndroidJUnit4
import androidx.test.platform.app.InstrumentationRegistry
import androidx.test.uiautomator.By
import androidx.test.uiautomator.BySelector
import androidx.test.uiautomator.UiDevice
import androidx.test.uiautomator.UiObject2
import androidx.test.uiautomator.Until
import com.chaquo.python.Python
import com.chaquo.python.android.AndroidPlatform
import org.json.JSONObject
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.FixMethodOrder
import org.junit.Test
import org.junit.runner.RunWith
import org.junit.runners.MethodSorters
import java.io.ByteArrayOutputStream
import java.io.File
import java.util.regex.Pattern
import kotlin.concurrent.thread

/** The trial on a virtual phone (US-82). By name order: the screen goes first, while Python is still cold, so its
 *  run is long enough to turn the phone during it. */
@RunWith(AndroidJUnit4::class)
@FixMethodOrder(MethodSorters.NAME_ASCENDING)
class ProbaTest {

    private val instrumentation = InstrumentationRegistry.getInstrumentation()
    private val app = instrumentation.targetContext
    private val device = UiDevice.getInstance(instrumentation)

    @Test
    fun aTapMakesTheSampleWhileThePhoneIsTurned() {
        val button = By.pkg(app.packageName).clazz("android.widget.Button")
        val running = By.textStartsWith("Fut, ")
        device.executeShellCommand("mkdir -p $SHOTS")
        device.setOrientationNatural()
        open()
        shot("1-indulas")

        find(button).click()
        assertTrue("the run did not start", device.wait(Until.hasObject(running), 10_000))
        device.setOrientationLeft()
        device.waitForIdle()
        assertTrue("the phone did not turn", device.displayWidth > device.displayHeight)
        assertFalse("the run was over before the phone turned", find(button).isEnabled)
        device.setOrientationNatural()

        assertTrue("no result in 5 minutes", device.wait(Until.gone(running), 300_000))
        // the last text on the screen is the result
        val said = device.findObjects(By.pkg(app.packageName).clazz("android.widget.TextView")).last().text
        log("screen", said)
        assertTrue(said, said.startsWith("Sikerült."))
        assertTrue(find(button).isEnabled)
        shot("2-eredmeny")

        if (Build.VERSION.SDK_INT >= 29) {       // DayNight exists from Android 10
            device.executeShellCommand("cmd uimode night yes")
            try {
                open()                           // the theme is chosen when the screen is built
                find(By.pkg(app.packageName).text(Pattern.compile("Sikerült\\..*", Pattern.DOTALL)))
                SystemClock.sleep(3_000)         // the system's splash screen may still be over it
                shot("3-eredmeny-sotet")
            } finally {
                device.executeShellCommand("cmd uimode night no")
            }
        }
        device.unfreezeRotation()
    }

    @Test
    fun theCoreMakesTheSample() {
        if (!Python.isStarted()) Python.start(AndroidPlatform(app))
        val answer = JSONObject(Python.getInstance().getModule("proba").callAttr(
            "run", app.applicationInfo.nativeLibraryDir, File(app.filesDir, "proba-teszt").path, ""
        ).toString())
        log("core", answer.toString(2).replace("\\/", "/"))
        assertTrue(answer.getString("error") + "\n" + answer.getString("detail"), answer.getBoolean("ok"))
        val file = File(answer.getJSONArray("files").getString(0))
        assertTrue("$file is missing or empty", file.length() > 0)
    }

    /** HTTPS and a script in QuickJS, on the phone. What YouTube answers is only logged: it may take GitHub's
     *  addresses for a robot, and a slow line is no fault of the app. Last by name. */
    @Test
    fun youTubeIsTried() {
        if (!Python.isStarted()) Python.start(AndroidPlatform(app))
        val folder = File(app.filesDir, "proba-youtube")
        var answer: String? = null
        val trial = thread {
            answer = Python.getInstance().getModule("proba").callAttr(
                "run", app.applicationInfo.nativeLibraryDir, folder.path,
                "https://www.youtube.com/watch?v=aqz-KE-bpKQ"       // Big Buck Bunny, Blender Foundation, CC, 10 min
            ).toString()
        }
        trial.join(6 * 60_000L)
        val state = File(folder, "allapot.json")
        val said = JSONObject(answer ?: if (state.exists()) state.readText() else "{}")
        log("youtube", said.toString(2).replace("\\/", "/"))
        assertFalse(said.optString("detail"), said.optString("error") == "A próba váratlan hibával leállt.")
    }

    private fun open() {
        app.startActivity(
            Intent(app, ProbaActivity::class.java)
                .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK or Intent.FLAG_ACTIVITY_CLEAR_TASK)
        )
        find(By.pkg(app.packageName).clazz("android.widget.Button"))
        device.waitForIdle()
    }

    /** Waits for it: after a turn or a new screen it is not there at once. */
    private fun find(what: BySelector): UiObject2 = device.wait(Until.findObject(what), 30_000) ?: run {
        val tree = ByteArrayOutputStream().also { device.dumpWindowHierarchy(it) }.toString()
        log("not found", tree.replace("><", ">\n<"))
        throw AssertionError("not on the screen: $what")
    }

    /** Taken by the shell into a folder that stays after the app is removed; CI pulls it from there. */
    private fun shot(name: String) {
        device.waitForIdle()
        device.executeShellCommand("screencap -p $SHOTS/api${Build.VERSION.SDK_INT}-$name.png")
    }

    /** Line by line and in pieces: Logcat cuts a line at about 4000 bytes. */
    private fun log(from: String, text: String) {
        Log.i("PROBA", "--- $from, API ${Build.VERSION.SDK_INT} ---")
        text.lineSequence().flatMap { it.chunkedSequence(1000) }.forEach { Log.i("PROBA", it) }
    }

    private companion object {
        const val SHOTS = "/data/local/tmp/kepek"
    }
}
