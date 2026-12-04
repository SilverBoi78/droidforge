# hello-java template

The smallest Android app that builds on an ARM Android device: one screen that says hello.
`droidforge-devkit new NAME --java` copies it (new apps are Compose by default). `setup.sh`
builds it as the sample app, a quick check that the toolchain works.

| Choice | Why |
|---|---|
| Java only, no Kotlin | Fewer downloads and a faster build. Kotlin + Compose is `templates/compose-kotlin`. |
| No AndroidX libraries | No extra dependencies. The theme is the built-in `Theme.Material.Light`. |
| `compileSdk` 37.2, `targetSdk` 37 | The newest Android (17). 37.2 is a "minor" SDK level, written as `release(37) { minorApiLevel = 2 }`. |
| Android Gradle Plugin 9.5.3, Gradle 9.9.3 | The newest versions, verified on a Galaxy Tab S9 with `tools/sdk-probe.sh`. |
| No `buildToolsVersion` | AGP uses its default (36.0.0), which `setup.sh` installs. |
| `fitsSystemWindows` on the root layout | Apps that target Android 15+ are drawn behind the status and navigation bars. |
| `minSdk` 26 | Runs on Android 8.0 and newer. |

All versions come from [scripts/versions.env](../../scripts/versions.env); the shell tests
check that this template agrees with it.

The Gradle wrapper (`gradlew`) pins Gradle 9.9.3. It checks the download against Gradle's
published SHA-256 (`distributionSha256Sum` in `gradle/wrapper/gradle-wrapper.properties`).
The wrapper files were made by Gradle 9.9.3's own `gradle wrapper` task.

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
`android.aapt2FromMavenOverride=/data/data/com.termux/files/usr/bin/aapt2` (Termux's ARM
aapt2). Otherwise Gradle downloads Google's x86-only `aapt2` and the build fails. `setup.sh`
adds this line for you.
