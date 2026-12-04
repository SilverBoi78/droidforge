# compose-kotlin template

A one-screen Android app in Kotlin with Jetpack Compose and Material 3, made to build on an
ARM Android device. `droidforge-devkit new NAME` copies it (it's the default; `--java` uses
`templates/hello-java` instead). Verified on a Galaxy Tab S9: builds, opens, tap by text and by
test tag, light and dark mode.

| Choice | Why |
|---|---|
| Kotlin + Jetpack Compose, Material 3 | Google's current way to build Android UIs. |
| Light/dark theme, wallpaper colors on Android 12+ | Looks at home on the device. |
| `Scaffold` + `enableEdgeToEdge()` | Apps that target Android 15+ are drawn behind the system bars; `Scaffold` keeps content clear of them. |
| `testTagsAsResourceId = true` on the root | `Modifier.testTag(...)` names show up as ids in droidforge's `ui_tree`, so the agent can tap by them. |
| No `kotlin.android` plugin | AGP 9 compiles Kotlin itself; Compose only needs Kotlin's Compose compiler plugin. |
| `kotlin.compiler.execution.strategy=in-process` | One JVM instead of two: saves about 1 GB of memory on the device. |
| Compose BOM 2026.12.00, activity-compose 1.13.0, Kotlin 2.5.0 | Verified on a Galaxy Tab S9 with `tools/sdk-probe.sh`. Compose 1.13 needs `compileSdk` 37.1+. |
| `compileSdk` 37.2, `targetSdk` 37, AGP 9.5.3, Gradle 9.9.3 | The same as the Java template. |

All versions come from [scripts/versions.env](../../scripts/versions.env); the shell tests
check that this template agrees with it. The Gradle wrapper files are the same as in
`templates/hello-java`.

The first build downloads the Compose libraries and the Kotlin compiler (a few hundred MB),
so it takes several minutes. Later builds take well under a minute.
