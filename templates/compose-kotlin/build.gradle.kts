// Top-level build file. The real settings live in app/build.gradle.kts.
plugins {
    id("com.android.application") version "9.5.3" apply false
    // AGP 9 compiles Kotlin itself; Compose only needs Kotlin's Compose compiler plugin.
    id("org.jetbrains.kotlin.plugin.compose") version "2.5.0" apply false
}
