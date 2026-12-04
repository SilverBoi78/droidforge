# Changelog

All notable changes to droidforge are listed here.

## Unreleased

### Added
- Version tracking: `tools/check_versions.py` compares `scripts/versions.env` with the newest
  stable Android SDK, AGP (and its default build tools), Gradle, Kotlin, Compose BOM and
  activity-compose. A weekly GitHub Actions job opens or updates one issue (label `versions`)
  when something is newer, with the upgrade steps, and closes it when droidforge catches up.
- M7 (verified on the Tab S9): a Kotlin + Jetpack Compose template (`templates/compose-kotlin`),
  now the **default** for `droidforge-devkit new` and the `new_project` tool. Java with XML
  layouts stays available with `--java` (tool: `template="java"`).
  Material 3 with a light/dark theme, edge to edge, and `testTagsAsResourceId` so test tags
  show up as ids in `ui_tree`. Kotlin 2.5.0, Compose BOM 2026.12.00 and activity-compose
  1.13.0 are pinned in `scripts/versions.env`. `AGENTS.md` in Compose projects explains how to
  test them with droidforge.

### Changed
- M6: new apps use the newest versions: Android SDK 37.2 (Android 17, `targetSdk` 37),
  Android Gradle Plugin 9.5.3 and Gradle 9.9.3. The template's build files are now Kotlin
  script (`build.gradle.kts`), and its layout keeps clear of the system bars (apps targeting
  Android 15+ are drawn edge to edge).
- Builds use **Termux's aapt2** (`pkg install aapt2`, Android 16 sources). Debian's aapt2
  (Android 14) can't read SDK 36 or newer. Running `bash setup.sh` again installs it and
  switches Gradle over, keeping a backup of `~/.gradle/gradle.properties`. Apps made earlier
  (SDK 34, AGP 8.5.2) keep building with it.
- `setup.sh` sets an outdated sample app aside (`~/droidforge-hello.old-DATE`) and builds the
  new template.
- The doctor checks Termux's aapt2 and the new SDK, and points out the old aapt2 setting.
- `tools/sdk-probe.sh` now compares the newest versions with droidforge's pins
  (`scripts/versions.env`), using Termux's aapt2.

### Added
- `tools/sdk-probe.sh`: an experiment that tries the newest Android SDK, build tools, Kotlin and
  Compose with each ARM aapt2 on the device (M6, step 1).
- M5: `doctor.sh` checks the whole setup (device, ADB, phone settings, Debian, SDK, Gradle
  settings, dev kit, Claude Code) without changing anything, and says how to fix each problem.
- `docs/troubleshooting.md` and `docs/other-agents.md` (Codex, Gemini CLI, opencode).
- Screenshots in the README; `CONTRIBUTING.md`, `SECURITY.md`, issue and PR templates, and
  GitHub Actions running the shell tests, ShellCheck and the dev kit tests.
- M4 (verified on the Tab S9): dev kit tools to use the app like a person: `ui_tree` (what's on screen, with positions),
  `tap` (by text or position), `swipe`, `type_text`, `key`, plus `stop` and `uninstall`.
  Taps and typing only go to the project's own app.
- `droidforge-devkit new NAME` and the `new_project` tool: start a new app with its own name
  and app id, notes for the agent (`AGENTS.md`/`CLAUDE.md`) and a git repository.
- On phones, Termux comes back to the front after each dev kit action; the app stays open in
  Recents (`DROIDFORGE_RETURN_TO_TERMUX=auto|on|off`).
- M3: the dev kit (`devkit/`), an MCP server with `device_status`, `build`, `install`, `launch`,
  `screenshot` and `logs`, also usable as a command (`droidforge-devkit`). `setup.sh` installs
  it in Debian, gives it ADB access, and registers it with Claude Code.
- M2.5: Android 11 support, warnings for 16 KB page-size devices and low RAM, per-brand notes
  in `docs/manual-steps.md`, and `bash scripts/termux-setup.sh report` for sharing results.

### Fixed
- `doctor.sh`: false "not installed yet" warnings right after `setup.sh`, and a hang at the
  Claude Code check.
- The battery check could miss that Termux is "Unrestricted" (a pipe closed early under
  `pipefail`).
- `logs` after Android closed the app in the background showed unrelated system lines; it now
  shows the log of the app's process from the last launch.
- `launch` without restart no longer opens a second copy of the app's screen.
- The summary's `droidforge-devkit check` only works inside Debian. It now also shows the
  command to run it from Termux.
- The end-of-setup summary printed `adb -s localhost:<port>`, which was wrong after a reboot.

### Added (earlier)
- M2: `setup.sh` (run in Termux), `scripts/termux-setup.sh`, `scripts/debian-provision.sh`,
  `scripts/lib.sh`. Not yet tested on a device.
- `tests/run-shell-tests.sh`: tests for the setup scripts that run without a device.
- M1: project plan (`docs/PLAN.md`), MIT license, README draft.
- `scripts/versions.env`: all pinned versions, download URLs and checksums.
- `docs/manual-steps.md`: phone settings a human has to change.
- `templates/hello-java`: minimal Java app (SDK 34, AGP 8.5.2, Gradle 8.7).
