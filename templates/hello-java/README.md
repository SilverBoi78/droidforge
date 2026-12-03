# hello-java template

The smallest Android app that builds on an ARM Android device: one screen that says hello.

It copies the project that was built by hand on a Galaxy Tab S9 (see `docs/PLAN.md` §3.4).
Each choice keeps the build small and keeps it working on ARM:

| Choice | Why |
|---|---|
| Java only, no Kotlin | Fewer downloads and a faster build. Kotlin comes in a later template. |
| No AndroidX libraries | No extra dependencies. The theme is the built-in `Theme.Material.Light`. |
| `compileSdk`/`targetSdk` 34 | The ARM `aapt2` from Debian is built from Android 14 (API 34) sources. |
| Android Gradle Plugin 8.5.2, Gradle 8.7 | The versions that were verified on the device. |
| `minSdk` 26 | Runs on Android 8.0 and newer. |

The Gradle wrapper (`gradlew`) pins Gradle 8.7. It checks the download against Gradle's
published SHA-256 (`distributionSha256Sum` in `gradle/wrapper/gradle-wrapper.properties`).

## Build and run (inside Debian, after setup)

```sh
cp -r templates/hello-java ~/my-app && cd ~/my-app
./gradlew assembleDebug
# APK: app/build/outputs/apk/debug/app-debug.apk
```

Install and open it on the device (from wherever ADB is connected):

```sh
adb install -r app/build/outputs/apk/debug/app-debug.apk
adb shell am start -n com.example.hello/.MainActivity
```

The ARM build only works if `~/.gradle/gradle.properties` contains
`android.aapt2FromMavenOverride=/usr/bin/aapt2`. Otherwise Gradle downloads Google's
x86-only `aapt2` and the build fails. `setup.sh` will add this line for you.

TODO(verify-on-device): this exact file set has not been built on the Tab S9 yet. It was
rebuilt from the notes in §3.4 when the repo was started.
