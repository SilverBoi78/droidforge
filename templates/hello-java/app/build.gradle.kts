plugins {
    id("com.android.application")
}

android {
    namespace = "com.example.hello"
    // Android 37.2, installed by setup.sh (see scripts/versions.env in droidforge).
    // 37.2 is a "minor" SDK level; newer libraries such as Compose 1.13 need it.
    compileSdk {
        version = release(37) {
            minorApiLevel = 2
        }
    }

    defaultConfig {
        applicationId = "com.example.hello"
        minSdk = 26
        targetSdk = 37
        versionCode = 1
        versionName = "1.0"
    }

    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }
}

// No dependencies on purpose: no AndroidX, no Kotlin. Fewer downloads, faster builds.
