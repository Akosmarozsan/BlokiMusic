plugins {
    id("com.android.application")
    id("com.chaquo.python")
}

// One ABI per APK, so that its size is what a phone would download.
val abi = providers.gradleProperty("abi").getOrElse("arm64-v8a")

android {
    namespace = "io.github.akosmarozsan.blokimusic"
    compileSdk = 36

    defaultConfig {
        applicationId = "io.github.akosmarozsan.blokimusic.proba"
        minSdk = 24
        targetSdk = 36
        versionCode = 1
        versionName = "proba-1"
        ndk { abiFilters += abi }
        testInstrumentationRunner = "androidx.test.runner.AndroidJUnitRunner"
    }

    // FFmpeg, ffprobe and QuickJS are programs under lib*.so names: they can only be started once unpacked.
    packaging { jniLibs { useLegacyPackaging = true } }
}

// Only for the test on a virtual phone (ProbaTest), nothing of it goes into the app.
dependencies {
    androidTestImplementation("androidx.test:runner:1.7.0")
    androidTestImplementation("androidx.test.ext:junit:1.3.0")
    androidTestImplementation("androidx.test.uiautomator:uiautomator:2.4.1")
}

// The core is not copied into the repository: the build takes it from the desktop program, without its windows.
val coreDir = layout.buildDirectory.dir("core")
val copyCore = tasks.register<Sync>("copyCore") {
    from(rootDir.parentFile) {
        include("blokimusic/__init__.py", "blokimusic/core/**")
        exclude("**/__pycache__/**")
    }
    into(coreDir)
}

// Chaquopy takes only the paths of its source folders, so the order has to be said here
// (its task is called merge<Variant>PythonSources).
tasks.matching { it.name.matches(Regex("merge\\w*PythonSources")) }.configureEach { dependsOn(copyCore) }

chaquopy {
    defaultConfig {
        version = "3.13"
        buildPython("python3.13")
        pip {
            // the minimums of the root requirements.txt (a test compares them), without curl-cffi:
            // it needs cffi 2, and that has no Android wheel
            install("yt-dlp[default]>=2026.12.12")
            install("mutagen>=1.47")
            install("Pillow>=10.0")
        }
    }
    sourceSets {
        getByName("main") { srcDir(coreDir) }
    }
}
