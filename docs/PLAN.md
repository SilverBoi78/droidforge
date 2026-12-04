# Project plan: agent-native Android dev kit (runs ON Android)

> Name: **droidforge** (chosen 2026-12-02). License: **MIT**. Repo: private GitHub repo `droidforge`.
> This plan was written after setting everything up by hand on a real device on 2026-12-02.
> Everything under "Verified recipe" actually worked. Anything marked **VERIFY ON DEVICE** has not been tested yet.

## 1. Goal

Let anyone with a recent ARM64 Android phone or tablet build real apps **on the device itself**, with a coding agent (Claude Code first; Codex, Gemini CLI, opencode, etc. too) doing the work in a full loop:

```
agent writes code → build APK → install → open app → screenshot + error logs → agent fixes → repeat
```

Two parts:

1. **Setup**: one script that installs and configures everything we did by hand, and walks the user through the few phone settings that Android requires a human to flip.
2. **Dev kit**: an MCP server that gives the agent simple, reliable "buttons" (build, install, open, screenshot, errors, tap/type) on top of Gradle and ADB.

Google's new Android CLI (`android build/install/run/screen capture/input`, released April 2026) is the official desktop version of this idea, but it is **Linux x86_64 / macOS / Windows only**, with no Linux ARM64 build. This project fills that gap for ARM devices. Where it makes sense, mirror Android CLI's command names so agent skills transfer. If Google ever ships an ARM64 build, the dev kit should be able to delegate to it.

## 2. Target environment (v1)

- ARM64 (`aarch64`) Android device, Android 12+. Reference device: **Samsung Galaxy Tab S9** (Snapdragon, One UI 8 / Android 16).
- Snapdragon devices **cannot** run Android's built-in Linux Terminal (AVF), so v1 uses **Termux + proot-distro Debian**.
- **Termux from GitHub releases** (`termux/termux-app`, v0.118.3, `arm64-v8a` APK). Not the Play Store.
- **Debian 13 (trixie)** inside Termux via `proot-distro`.
- Claude Code installed **inside Debian** with Anthropic's official installer (`curl -fsSL https://claude.ai/install.sh | bash`), which works because Debian is glibc.

## 3. Verified recipe (worked by hand on the Tab S9)

### 3.1 Manual phone settings (a human must do these)
1. Install Termux APK from GitHub. Samsung **Auto Blocker** may need to be turned off (Settings → Security and privacy → Auto Blocker).
2. Unlock Developer options (Settings → About tablet → Software information → tap Build number ×7).
3. Developer options → **Disable child process restrictions** = ON (stops Android 12+'s phantom process killer from killing Gradle).
   Fallback if missing: `adb shell "settings put global settings_enable_monitor_phantom_procs false"`.
4. Settings → Apps → Termux → Battery → **Unrestricted**.
5. Developer options → **Wireless debugging** = ON ("Always allow on this network"). Requires Wi-Fi.

### 3.2 Termux side
```sh
pkg update && pkg upgrade
pkg install android-tools proot-distro
# Pair once (split screen with Settings → Wireless debugging → Pair device with pairing code):
adb pair localhost:<PAIRING_PORT>      # then type the 6-digit code
adb connect localhost:<CONNECT_PORT>   # port from the main Wireless debugging screen
adb devices                            # → "localhost:NNNNN  device"
proot-distro install debian
```

### 3.3 Debian side (`proot-distro login debian`)
```sh
apt update && apt upgrade -y
apt install -y curl git default-jdk-headless unzip aapt
# Java: OpenJDK 21.0.13 (Debian). Debian package `aapt` 1:14~beta1-3 provides BOTH /usr/bin/aapt and /usr/bin/aapt2 (native arm64).
```

Android SDK command-line tools: **pin version 13114758 (cmdline-tools 19.0)**.
```sh
mkdir -p ~/android-sdk/cmdline-tools && cd ~/android-sdk/cmdline-tools
curl -fLo tools.zip https://dl.google.com/android/repository/commandlinetools-linux-13114758_latest.zip
unzip -q tools.zip && mv cmdline-tools latest && rm tools.zip
echo 'export ANDROID_HOME=$HOME/android-sdk' >> ~/.bashrc
echo 'export PATH=$ANDROID_HOME/cmdline-tools/latest/bin:$PATH' >> ~/.bashrc
source ~/.bashrc
sdkmanager --version                     # → 19.0
sdkmanager --licenses                    # USER must read and accept
sdkmanager "platforms;android-34" "build-tools;34.0.0"
```

**Trap:** do NOT use `commandlinetools-linux_latest.zip`. In current releases `sdkmanager` is a wrapper that calls Google's new `android` binary (Android CLI), which is x86_64-only. On ARM it fails with `.../bin/android: not found` and `unknown (Android CLI)`.

`~/.gradle/gradle.properties`:
```properties
android.aapt2FromMavenOverride=/usr/bin/aapt2
org.gradle.jvmargs=-Xmx2g
```
The Gradle plugin prints a harmless "experimental option" warning for the aapt2 override.

### 3.4 Hello-world project that built successfully
- Java only, no Kotlin, no AndroidX, one Activity, theme `@android:style/Theme.Material.Light`.
- Android Gradle Plugin **8.5.2**, Gradle **8.7** (wrapper with `distributionSha256Sum`).
- `compileSdk 34`, `targetSdk 34`, `minSdk 26`, `buildToolsVersion "34.0.0"`.
- Package `com.example.hello`, activity `.MainActivity`.
- `./gradlew assembleDebug` → **BUILD SUCCESSFUL in ~20 s** on the Tab S9 (after first-run downloads).
- Why SDK 34: Debian's aapt2 is from Android 14 sources, so it matches. Newer SDKs are a later experiment.

### 3.5 Install + launch (from Termux, where ADB is paired)
Debian's files, as seen from Termux, live at:
```
$PREFIX/var/lib/proot-distro/containers/debian/rootfs/        # newer proot-distro (this device)
$PREFIX/var/lib/proot-distro/installed-rootfs/debian/         # older proot-distro — check BOTH
```
```sh
adb install $PREFIX/var/lib/proot-distro/containers/debian/rootfs/root/hello-android/app/build/outputs/apk/debug/app-debug.apk
adb shell am start -n com.example.hello/.MainActivity
```
Both worked.

## 4. Known gotchas (bake all of these into the scripts)

- **Google's x86-only tools:** the Maven aapt2 that Gradle downloads, Android CLI (`android`), SDK `platform-tools` (adb), emulator, NDK/CMake prebuilts, build-tools' native binaries. Use Debian/Termux ARM builds or pure-Java tools.
- **No emulator on-device.** The device itself is the test device.
- **ADB connect port changes** after reboot or toggling Wireless debugging. Pairing persists. Auto-discover with `adb mdns services` (`_adb-tls-connect._tcp`); the pairing port is `_adb-tls-pairing._tcp`. **VERIFY ON DEVICE.**
- **Wi-Fi must be connected** for Wireless debugging (no internet needed).
- **Two worlds:** Claude Code and builds run in **Debian**. ADB was paired in **Termux** (keys in Termux `~/.android/adbkey*`). The dev kit runs in Debian, so it needs a working ADB there. Options, in order to try (**VERIFY ON DEVICE**):
  1. `apt install adb` in Debian, copy Termux's `~/.android/adbkey` and `adbkey.pub` into Debian's `/root/.android/` (same keys = already paired), make sure only ONE adb server runs (both share `localhost:5037`, and different adb versions kill each other's server). Then `adb connect localhost:<port>` from Debian.
  2. Call Termux's `adb` binary from inside Debian (it's Bionic-linked; may or may not run under proot).
  3. Ask Termux to run adb on Debian's behalf (e.g. small helper on the Termux side).
- **Never auto-accept the Android SDK license** (no `yes |`). Show it and let the user answer.
- **Termux add-ons** (e.g. Termux:API) must come from the same source as Termux (GitHub). Optional for v1.
- **Security:** Wireless debugging = powerful access to the device. Docs must say: only on trusted Wi-Fi, turn off when not developing. Dev kit should not expose a raw "run any adb shell command" tool by default.
- **Claude Code auto mode** + ADB means the agent can control the device. Mention in docs.

## 5. Repo structure (proposal)

```
README.md              # what it is, who it's for, quick start, screenshots
LICENSE                # MIT (confirmed)
setup.sh               # entry point, runs in plain Termux
scripts/
  termux-setup.sh      # Termux packages, ADB pairing helper, Debian install
  debian-provision.sh  # runs inside Debian via `proot-distro login debian -- bash ...`
  lib.sh               # shared helpers: logging, prompts, idempotency checks, rootfs path detection
  versions.env         # ALL pinned versions + URLs + checksums in one place
doctor.sh              # checks everything, explains problems in plain English
devkit/                # Python MCP server (the "buttons"); package is droidforge_devkit
  pyproject.toml
  droidforge_devkit/{server,kit,adb,ui,gradle,project,config,runner,cli}.py
  tests/
templates/
  hello-java/          # the verified project from §3.4
docs/
  manual-steps.md      # phone settings with screenshots
  troubleshooting.md
  how-it-works.md
  other-agents.md      # Codex / Gemini CLI / opencode MCP config
tests/
  run-shell-tests.sh   # setup-script tests; run anywhere (fakes in tests/fakes/)
CHANGELOG.md
```

## 6. `setup.sh` requirements

- Runs in **plain Termux**. Checks `uname -m` = `aarch64`; warns otherwise.
- **Idempotent:** safe to re-run; detects and skips completed steps. First real test is re-running it on the already-set-up Tab S9 without breaking anything.
- Guided manual steps (§3.1): explain each in plain language, wait for the user, verify where possible (e.g. `adb devices`; `adb shell settings get global settings_enable_monitor_phantom_procs`, **VERIFY ON DEVICE** whether the Developer options toggle sets this same value).
- ADB pairing helper: discover ports via mDNS if possible; the user types only the 6-digit code. Fallback: ask for the ports.
- Installs Debian if missing (detect both rootfs layouts), then runs `debian-provision.sh` inside it.
- Downloads **only** from official sources (Termux repos, Debian, Google `dl.google.com`, Gradle `services.gradle.org`, Anthropic). Verify checksums where published.
- Claude Code: optional step using Anthropic's official installer. The user logs in themselves.
- Ends with a plain-English summary and "next: `cd` into a project and run `claude`".
- Beginner-friendly output: short, numbered, no jargon walls. Every error says what to do next.

## 7. `doctor.sh` checks

Termux source/version · arch · Wi-Fi + Wireless debugging reachable · ADB connected (and reconnect if the port changed) · child-process restriction off · Debian present · Java · `/usr/bin/aapt2` · SDK + pinned cmdline-tools (and NOT the Android CLI wrapper) · platforms/build-tools installed · gradle.properties override · dev kit MCP registered · free storage and RAM. Each failed check gets a one-line fix.

## 8. Dev kit (MCP server)

- **Python**, official MCP Python SDK. Installed in a venv inside Debian (`apt install python3-venv`).
- Register with Claude Code via `claude mcp add` (and document `.mcp.json` per project). Also document config for other agents.
- **Tools** (names may mirror Android CLI):
  - `device_status`: connected? port? auto-reconnect.
  - `build`: `./gradlew assembleDebug`; return **short** results (success + APK path, or only the error lines with file:line). Never dump full Gradle logs into the agent.
  - `install`: install the latest built APK (`adb install -r`).
  - `launch`: read package/launcher activity from the manifest or `cmd package resolve-activity`; `am start`.
  - `stop` / `uninstall`: limited to the project's own package.
  - `screenshot`: `adb exec-out screencap -p` → return as **image content**, downscaled to keep tokens low.
  - `logs`: logcat for the app's PID (`--pid`), plus the crash buffer (`-b crash`). Trimmed.
  - `ui_tree`: `uiautomator dump` → compact list of on-screen elements with bounds, so taps are precise.
  - `tap` / `swipe` / `type_text` / `key`: `adb shell input ...`.
- **Safety:** default scope is the current project's package. No raw `adb shell` tool unless the user opts in. Log every action.
- Unit-testable without a device (mock the adb/gradle runners) so development on a laptop is possible.

## 9. Milestones

1. **M1:** repo skeleton, README draft, `versions.env`, `docs/manual-steps.md`, `templates/hello-java` (from §3.4), MIT license, private repo.
2. **M2:** `setup.sh` + `debian-provision.sh` + `lib.sh`. Test by re-running on the Tab S9 (idempotency). Later on a clean Termux install.
3. **M3:** solve the "two worlds" ADB question (§4), then dev kit `device_status`, `build`, `install`, `launch`, `screenshot`, `logs`.
4. **M4:** `ui_tree`, `tap`/`type`. End-to-end demo: user says "make me a tip calculator" and the agent builds, installs, checks and fixes it on its own.
5. **M5:** `doctor.sh`, README polish with screenshots, troubleshooting doc, make the repo public.
6. **M6:** newer Android SDK (36, ideally 37), with an ARM aapt2 that can handle it. See §13. Step 1 ✅ (probe on the Tab S9); step 2 ✅ (verified on the Tab S9, 2026-12-04).
7. **M7:** Kotlin + Jetpack Compose template (`droidforge-devkit new NAME --compose`). See §13. ✅ Verified on the Tab S9 (2026-12-04); Compose is now the default for `new`.
8. **Later:** release builds for Google Play (signed AAB); web-app template; Flutter; an AVF path for devices that support Android's Linux Terminal (Pixels, Galaxy Tab S11, Exynos Galaxys), which needs no proot.

## 10. Development workflow (laptop ↔ tablet)

- **Laptop (CachyOS, x86_64):** write code, run unit tests, push to GitHub. Shell scripts can be linted (`shellcheck`) but not truly run, because they target Termux. Optional: pair the laptop with the tablet over Wireless debugging to test dev kit ADB calls from the laptop.
- **Tablet:** `git pull`, run the scripts / dev kit for real, report results (or let the tablet's Claude fix and push).
- Never commit secrets, ADB keys, or personal paths/IPs.
- Mark anything not yet tested on a device with `TODO(verify-on-device)`.

## 11. Prior art / credits

Termux, proot-distro (Termux team), Debian's Android tools packagers (aapt/aapt2 arm64), AOSP, Google's Android CLI (the desktop equivalent). Related community projects exist (e.g. Claude-Code-on-Termux installers, an ARM64 Android devkit skill for Raspberry Pi/ARM servers). Credit them in the README; don't copy their code without checking their license.

## 12. Instructions for the coding agent starting this repo

1. Read this whole file first.
2. Ask the user for the **project name** and **license** (suggest MIT). Then create a **private** GitHub repo with `gh repo create`.
3. Do **M1** only, in small commits with clear messages, then stop and summarize. The user is new to Android development: explain decisions in plain language.
4. Keep this file in the repo as `docs/PLAN.md` and update it as decisions are made or things get verified.

## 13. Plan: newer SDK (M6) and Kotlin + Compose (M7)

The user asked for both (2026-12-03). Facts below were checked on 2026-12-03 against Debian, Termux and Google's docs. Version numbers marked *candidate* are to be confirmed by the experiments in step 1.

### 13.1 Why

- **Google Play:** since 31 Aug 2026, new apps and updates must target **API 36** or higher. Existing apps must target 35+ to stay visible to new users. SDK 34 can't be published there. (developer.android.com/google/play/requirements/target-sdk)
- **Libraries:** current AndroidX and Compose need newer SDKs. Compose 1.12+ requires compileSdk 37 and AGP 9. (developer.android.com/develop/ui/compose/compiler)
- **Kotlin + Compose** is Google's recommended way to write apps today. It's what agents have seen most, and it needs less code per screen.

### 13.2 The blocker: aapt2

Gradle needs aapt2 to package resources. Google's own aapt2 is x86-only. Today droidforge uses Debian's ARM build, which is from **Android 14** sources (`1:14~beta1`).
- That's still the newest in every Debian suite: trixie, forky and sid. Debian's tracker shows upstream 17.0.0_r2 as "not yet packaged".
- Two things are unknown: whether this aapt2 can link against android-36/37's `android.jar`, and whether it understands the options newer AGP versions pass to it.

Candidates, cheapest first:
1. **Debian's aapt2 as it is.** It may just work with a newer `android.jar` (step 1 tests this).
2. **Termux's aapt2.** termux-packages has `aapt` with an `aapt2` subpackage, version 16.0.0.4, built from `termux/android-build-tools`. The user installs it with `pkg install aapt2`, and Debian calls it through a small wrapper script.
   - Unknown: does a Termux (Bionic) program run inside proot Debian? It needs Android's `/system/bin/linker64` and Termux's libraries to be visible.
3. **Build aapt2 inside Debian** from the same `termux/android-build-tools` sources (CMake, against glibc). It's under our control, but compiling it on the device takes a long time and needs build dependencies.
4. **A prebuilt aapt2 from droidforge's own GitHub Releases**, built by GitHub Actions on arm64 runners from public sources, with checksums in `versions.env`. Easiest for users. But it makes droidforge a binary source, which goes against the "official sources only" rule. Last resort, and only with the build fully scripted and reproducible.

Also keep an eye on Debian. If it packages Android 15+ tools, candidate 1 simply gets better.

### 13.3 Target stacks

| | Stack A (safer) | Stack B (newest; preferred if it works) |
|---|---|---|
| compileSdk / targetSdk | 36 | 37 |
| AGP | 8.13.x (min for API 36 is 8.9.1) | 9.5.x (min for API 37 is 9.1.1) |
| Gradle | 8.13 | 9.6.0 |
| JDK | 21 (Debian's, as now) | 21 (AGP 9.5 needs 17+) |
| Build-tools | 36.0.0 | 36.0.0+ |
| Kotlin | KGP plugin, *candidate* 2.4.x | built into AGP 9 |
| Compose | ≤ 1.11.x (*candidate* BOM; 1.12 needs 37) | newest BOM (*candidate* 2026.11.01) |
| Play | meets today's rule (36) | also meets the likely next one (37) |

Stack B is the target. AGP 9 is a bigger change (new DSL, built-in Kotlin) and needs more from aapt2, so Stack A is the fallback. minSdk stays 26.

### 13.4 Steps

**Step 1: experiments on the Tab S9 (decides everything else).** Written 2026-12-03 as `tools/sdk-probe.sh` (Termux), which runs `tools/sdk_probe.py` (Debian).
- Write `tools/sdk-probe.sh`, to run inside Debian.
- It installs `platforms;android-36`, `platforms;android-37` and `build-tools;36.0.0` with sdkmanager. If Google shows a new license, the user answers it; droidforge never accepts it for them.
- For each aapt2 candidate (1, then 2), it builds two small throwaway projects in `/tmp`: hello-java, and a minimal Kotlin + Compose app. It tries Stack A and Stack B.
- It prints a table: works / fails (first error line), build time, peak memory.
- Nothing in the user's setup changes: per-project `gradle.properties` overrides, with nothing written to `~/.gradle`.
- If both candidates fail, try candidate 3 next.
- Laptop part: the script itself, plus a dry run with fakes, like the shell tests.

**Step 2: M6, the SDK upgrade** (using the winning aapt2 and stack).
- `versions.env`:
  - new pins, with checksums for any new download;
  - `SDK_PACKAGES` keeps 34 next to the new SDK, so existing projects still build.
- `setup.sh`:
  - installs the new SDK packages;
  - if it's candidate 2, installs Termux's `aapt2` and a Debian wrapper (for example `/usr/local/bin/droidforge-aapt2`);
  - points `android.aapt2FromMavenOverride` at the new aapt2, keeping a backup.
  - One aapt2 for all projects is the goal. Step 1 must show that the new aapt2 also builds SDK 34 projects. If it doesn't, use per-project overrides, and AGENTS.md changes accordingly.
- `templates/hello-java`:
  - new compileSdk, targetSdk and AGP;
  - a new Gradle wrapper, whose jar is checked against Gradle's published SHA-256.
- `newproject.py` AGENTS.md: the limits now name the new versions.
- Older projects (made on 34) keep building. `docs/troubleshooting.md` explains how to ask the agent to move one to the new SDK.
- `doctor.sh`: checks the new SDK packages and the aapt2 that's in use.
- Tests, both shell and pytest, kept in sync with `versions.env` (§3 of the shell tests already checks template against pins).
- On the device:
  - `setup.sh` re-run on the Tab S9 (upgrade path);
  - build the sample app;
  - make a new app;
  - make sure an existing app (the tip calculator) still builds.

**Step 3: M7, the Kotlin + Compose template.**
- `templates/compose-kotlin`: one `MainActivity` with a Compose screen, Material 3, light/dark theme, and the Compose BOM pinned in `versions.env`.
- `semantics { testTagsAsResourceId = true }` at the root. Without it, Compose `testTag`s don't show up as ids in `uiautomator dump`, and `ui_tree` / `tap(text=...)` lose the `id=` option.
  - Check on the device what `ui_tree` sees in a Compose app (texts, content descriptions, clickable flags).
- `droidforge-devkit new NAME --compose` (and `template` in the `new_project` tool).
  - `newproject.py` already handles `.kt`/`.kts`. It also has to handle the `src/main/kotlin` or `src/main/java` package folder and `build.gradle.kts`.
- AGENTS.md for Compose projects:
  - the same SDK limits;
  - tips for testing with droidforge (testTags, waiting for animations).
- Measure the first and later build times and the memory used. If needed:
  - raise `org.gradle.jvmargs`;
  - set `kotlin.daemon.jvmargs`;
  - or run Kotlin in-process (`kotlin.compiler.execution.strategy=in-process`) to save RAM.
- Default template: still Java for now, until Compose has been verified on the device. Then decide with the user whether `new` defaults to Compose (`--java` for the old one).
- The dev kit already parses Kotlin compiler errors (`e: file://...kt:line:col`), so no change is needed there.
- On the device: the M4-style demo again, a tip calculator in Compose built and tested by the agent.

**Step 4 (later, M8): release builds for Google Play.** Targeting 36+ is necessary but not enough to publish. Play also needs:
- a signed release **AAB** (`bundleRelease`);
- an upload key kept safe and never committed;
- a Play Console account.

Possible dev kit support: a `build_release` tool and a guide to creating and backing up the key.

### 13.5 Risks

- No aapt2 candidate works with API 36/37. Then the order is: candidate 3, then 4, or stay on 34 for the Java template and do M7 on 34 with an older Compose (*candidate* ≤ 1.7.x).
- AGP 9 behaves differently under proot or with an override aapt2. Then use Stack A.
- Builds get too slow or run out of memory on 6–8 GB devices. Measure in step 1, and tune memory settings in step 3.
- Termux's aapt2 is updated by `pkg upgrade` behind our back. Pin it and check it in the doctor, or prefer candidate 3.

## 14. Decision log

- **2026-12-02 — M1 done.**
  - Name **droidforge**, license **MIT**, private GitHub repo.
  - Checksums found and pinned in `scripts/versions.env`:
    - SDK cmdline-tools 13114758: Google publishes only **SHA-1** (`5fdcc763…6088b041e70`, from `repository2-3.xml`). No official SHA-256 exists, so the scripts must check the SHA-1.
    - Gradle 8.7: SHA-256 from `services.gradle.org` for the distribution and the wrapper jar. The template's `gradle-wrapper.jar` matches.
    - Termux v0.118.3 APK: **no checksum published** in the GitHub release. The user installs it by hand, so we only link to it.
  - `templates/hello-java` uses the Groovy DSL (`build.gradle`, not `.kts`). Groovy files are shorter and easier for beginners to read, and AGP 8.5.2 supports both.
  - The ARM-specific `aapt2` override stays in the **user-level** `~/.gradle/gradle.properties` (written by setup). The template does not contain it, so the template also builds unchanged on a normal x86 laptop.
  - ~~TODO(verify-on-device): build `templates/hello-java` exactly as committed on the Tab S9.~~ Done: `setup.sh` builds it as the sample app on the Tab S9.

- **2026-12-02 — M2 written on the laptop, not yet run on a device.**
  - Written on the laptop, tested on the tablet (§10). Claude inside Debian can't run the Termux half, and a bug in `debian-provision.sh` could break the Debian that Claude runs in.
  - `setup.sh` (Termux) copies `scripts/` and `templates/` into Debian at `/opt/droidforge` and runs `debian-provision.sh` there, because Debian may not see Termux's home folder.
  - Progress and answers are saved in `~/.local/state/droidforge/` (Termux) as one small file per key. The log is `setup.log` in the same folder (Debian has its own under `/root`).
  - Existing hand-made setups are respected: an `ANDROID_HOME=` line already in `~/.bashrc` is left alone, and existing `gradle.properties` values are only changed after asking (with a backup). A different cmdline-tools version is moved aside, not deleted.
  - ADB: the saved port is tried first, then every `_adb-tls-connect._tcp` port from mDNS. Other devices on the same Wi-Fi may show up there too, so each port is tried on `localhost`. Then the user is asked for the port. The serial in use is saved, so `adb -s` is always used (adb may list the same device twice).
  - Phantom process killer: read `settings_enable_monitor_phantom_procs`. If it isn't `false` after the user flips the switch, offer to set it with ADB. Android 12 (API 31) only gets the `device_config` commands printed.
  - Optional last step: build `templates/hello-java` in Debian, then install and launch it from Termux. This is the end-to-end check.
  - The sample app is built in `~/droidforge-hello` with package `com.example.hello`. That's the same package as the hand-made `~/hello-android` on the Tab S9, so installing it replaces that app.
  - Laptop checks: `bash -n` plus `tests/run-shell-tests.sh` (54 checks, including the ADB logic against a fake `adb`). ShellCheck is still to do.
  - **M2 device test checklist (Tab S9):**
    1. Re-run on the already set-up tablet: `bash setup.sh`. Expect every step to say ✓ / already done, with no reinstalls. Report anything that redoes work or asks something odd.
    2. `bash scripts/termux-setup.sh adb` after toggling Wireless debugging off/on (new port). Does mDNS find it? (TODO(verify-on-device))
    3. Check what `settings get global settings_enable_monitor_phantom_procs` returns with the Developer options switch ON.
    4. Check `dumpsys deviceidle whitelist` contains `com.termux` with battery set to Unrestricted.
    5. Check `echo $TERMUX_VERSION $TERMUX_APK_RELEASE` in Termux.
    6. Let the sample-app step run: does it build, install and open?
    7. Later: the same on a clean Termux install.

- **2026-12-02 — Tab S9 result (user report):** `setup.sh` works, including re-runs and reconnecting ADB after a reboot. After a reboot the user still turns on Wireless debugging by hand. We looked at automating that (grant Termux `WRITE_SECURE_SETTINGS`, Termux:Boot) and **decided not to**: entering it by hand is fine, and it keeps Wireless debugging off unless the user turns it on.

- **2026-12-03 — M2.5: more devices.**
  - Minimum is now **Android 11** (API 30), the first version with Wireless debugging. Android 11 has no phantom process killer, so that step is skipped. Android 12 (API 31) has no switch, so setup offers the `device_config` fix through ADB.
  - Setup warns on **16 KB page-size** devices (untested with Termux/proot) and on less than 5 GB RAM.
  - `bash scripts/termux-setup.sh report` prints device, versions and the end of both logs, with IPs and ADB device IDs removed, for sharing results from other devices.
  - Brand notes in `docs/manual-steps.md` (Pixel/stock, Samsung, Xiaomi, OnePlus/OPPO/realme). Only Samsung is tested; the rest follow the brands' usual menus.

- **2026-12-03 — M3: dev kit written on the laptop, not yet run on a device.**
  - **Two worlds (§4), chosen approach: option 1 with a twist.** Debian installs its own `adb` (apt). `setup.sh` copies Termux's `adbkey`/`adbkey.pub` into `/root/.android/`, so Debian is already trusted. The dev kit runs its **own adb server on port 5038**, while Termux's uses 5037. Two servers means no version fights and no "only one server" rule. Termux writes the current connect port into Debian (`/root/.local/state/droidforge/adb_connect_port`) every time it connects; the dev kit also tries mDNS.
  - Fallbacks, switchable in `~/.config/droidforge/devkit.env` without reinstalling: share Termux's server (`DROIDFORGE_ADB_SERVER_PORT=5037`) or use another adb binary (`DROIDFORGE_ADB=...`).
  - MCP SDK is **2.x** (`mcp>=2.3,<3`; `FastMCP` was renamed `MCPServer` in 2.0). Sync tools run in a worker thread, so a long build doesn't block the server.
  - The package is named `droidforge_devkit` (not `devkit`) to avoid clashing with other packages. It installs into a venv at `/root/.local/share/droidforge/devkit-venv`, with `droidforge-devkit` linked into `/root/.local/bin`. It's registered with `claude mcp add --scope user droidforge -- /root/.local/bin/droidforge-devkit`.
  - Package name and launcher activity come from the built APK via Debian's `aapt dump badging`. Fallback: `applicationId`/`namespace` in `app/build.gradle(.kts)`, plus `cmd package resolve-activity` on the device.
  - `logs` uses the device clock at launch (`logcat -t <epoch>.000`) plus `--pid`, so it shows only this run of this app. Crash reports are filtered to our package.
  - `launch` force-stops first, waits about 2 s, and if the process is gone it returns the crash right away. That saves the agent a separate `logs` call in the most common failure.
  - Screenshots are scaled to 1024 px on the longest side (about 900 tokens on a 16:10 tablet). The tool reports the scale factor so M4's `tap` can convert coordinates.
  - Laptop tests: 36 pytest tests (fake adb/aapt/Gradle, including real MCP calls in memory), 72 shell checks, plus a clean non-editable install from a copied folder, the same way the tablet does it.
  - **M3 device test checklist (Tab S9):**
    1. `git pull` in Termux, then `bash setup.sh`. Expect new steps: Debian installs `adb` + `python3-venv`, then "droidforge dev kit", then "Checking that the dev kit can reach this device". **The last one is the key test.** Paste its output whether it says yes or no.
    2. In Debian: `droidforge-devkit check`, then from `~/droidforge-hello`: `droidforge-devkit build`, `install`, `launch`, `screenshot shot.png`, `logs`.
    3. After that works, the same through Claude Code: `cd ~/droidforge-hello && claude`, ask it to "change the greeting text and show me a screenshot".
    4. Reboot, turn on Wireless debugging, `bash scripts/termux-setup.sh adb` in Termux. Does `droidforge-devkit status` in Debian reconnect without anything else?
    5. Observe: while the agent runs in Termux, `launch` brings the app to the front, covering Termux. Does split screen help? (UX question for M4.)
    6. If step 1 says "not fully working": try `echo DROIDFORGE_ADB_SERVER_PORT=5037 > ~/.config/droidforge/devkit.env` in Debian (mkdir the folder first), then `droidforge-devkit check` again, and report both outputs.

- **2026-12-03 — M3 on the Tab S9: step 1 passes.**
  - The tablet now runs **Android 17 (API 37)**.
  - `setup.sh` re-run: the dev kit installed, Claude Code registration succeeded, and the sample app step was skipped ("worked before").
  - `droidforge-devkit check` in Debian: Debian's adb 1.0.41 on its own server (port 5038), using the key copied from Termux, connected as `localhost:<port>`. No second pairing was needed. aapt and the SDK were found. **The two-worlds approach works**, so the fallback (step 6) isn't needed.
  - Small fix: the user first ran `droidforge-devkit check` in Termux and got "command not found". The summary now also shows the Termux form: `proot-distro login debian -- /root/.local/bin/droidforge-devkit check`.
  - Steps 2–5 later the same day: "All works great". That covers the dev kit by hand, the full loop through Claude Code, and reconnecting after a reboot. **M3 is verified on the Tab S9.**
  - UX: on a tablet, split screen (Termux and the app side by side) helps. **Phones are the open question.** The screen is too small for split screen, so the app covers Termux on every `launch`. The decision is in the next entry.

- **2026-12-03 — Decided: on phones, bring Termux back after each action.** (The user agreed: "lets just go with what you suggest".)
  - The agent only needs the app in front while it acts on it (launch, screenshot, and in M4 tap/type). The person only needs it in front when they want to look.
  - After an action, the dev kit brings Termux back with `am start -n com.termux/.app.TermuxActivity`. ADB's shell may start activities, so Android's background-start limits don't apply. The app keeps running behind Termux. The agent's reply says "the app is open; switch to it with Recents to look".
  - Setting `DROIDFORGE_RETURN_TO_TERMUX=auto|on|off`. `auto` turns it on for phones and off for tablets, where split screen works. It decides from the screen's smallest width (`wm size` and `wm density`): under 600 dp is a phone, which is Android's own tablet cut-off.
  - **Kept for later, if needed:** run the app on a hidden virtual display (as scrcpy's `--new-display` does), so it never covers Termux. Screenshots would use `screencap -d <display>` and taps `input -d <display>`. Not chosen now: it's complex, support varies by Android version, and the person can't see the app. Worth revisiting if bouncing between the app and Termux feels bad on phones.
  - TODO(verify-on-device): needs a phone to test.

- **2026-12-03 — M4: using the app like a person (written on the laptop).**
  - New tools: `ui_tree`, `tap`, `swipe`, `type_text`, `key`, plus `stop` and `uninstall` from §8. `uninstall` is marked destructive, and the agent is told to ask first.
  - **Coordinates are always pixels in the last screenshot**, and `ui_tree` shows the same numbers. The scale is saved in `~/.local/state/droidforge/screen-scale`. Without a screenshot yet, it comes from `wm size` and the default screenshot size. The agent never converts coordinates itself, the most common source of missed taps.
  - `tap(text=...)` finds an element by text, description or id: exact match first, then "contains". When several match, the only clickable one wins; otherwise it lists them. Reading the screen uses `uiautomator dump --compressed` into `/data/local/tmp`.
  - **Safety:** before each tap, swipe, type or key, the app is brought to the front with a launcher-style intent (`-a MAIN -c LAUNCHER`). That resumes it without a restart. Then `dumpsys activity activities` checks what's resumed. If another app stays in front, the action is refused. Android's permission controller is allowed, since the app opens it itself. In split screen, Termux plus the app counts as fine. `ui_tree` hides other apps' elements. Keys are limited to a list: no power, volume or home.
    - Known gap: in split screen, a coordinate `tap` could land on Termux's half. Checking that would need a screen dump before every tap (1–2 s each). Not worth it for now.
  - **Phones:** the decision above is implemented as `DROIDFORGE_RETURN_TO_TERMUX=auto|on|off`. `device_status` and `check` show what was chosen. Several actions in one tool call (for example `tap(..., screenshot=true)`) share one trip to the app and back.
  - `type_text` is ASCII only, because `adb shell input text` can't do more. Spaces are sent as `%s`, and a real `%s` is typed in pieces.
  - Fixes from the M3 device test: `logs` after Android closed the app in the background showed SurfaceFlinger lines that mentioned the package. `launch` now saves the process id and `logs` uses it. APK sizes now show in KB, not "0.0 MB". `launch(restart=false)` now resumes the app instead of starting a second copy of its activity.
  - Laptop tests: 75 pytest tests (new: `test_ui.py`, `test_interact.py`, one MCP-level tap+screenshot test). Mutation checks confirmed the tests catch removing the "another app in front" check and the phone return.
  - **M4 device test checklist (Tab S9):**
    1. `git pull` in Termux, then `bash setup.sh` (it reinstalls the dev kit because its files changed).
    2. In Debian: `droidforge-devkit status`. Expect "… dp wide (tablet)" and "the app stays in front".
    3. In `~/droidforge-hello`: `launch`, then `droidforge-devkit ui`. Does it list the greeting text with a position? How long does it take?
    4. `droidforge-devkit screenshot shot.png`, then `droidforge-devkit tap --text "hello from"`. It should find "Hello from your own device!" and not error, even though the text isn't a button. Then `key BACK`: the app should close.
    5. **Pretend to be a phone:** `echo DROIDFORGE_RETURN_TO_TERMUX=on >> ~/.config/droidforge/devkit.env` (run `mkdir -p ~/.config/droidforge` first), then `launch`. The app should flash up and Termux should come back. Then `screenshot shot.png`, which should show the app, not Termux. Remove the line afterwards.
    6. **The M4 demo:** `cd ~ && droidforge-devkit new tip-calculator && cd ~/tip-calculator && claude`, then ask for "a tip calculator: amount field, tip % buttons (10, 15, 20), and the result. Build it, run it, and test it by typing an amount and tapping the buttons." Watch whether it uses `ui_tree`/`tap`/`type_text` and fixes its own mistakes.
    7. Report what went wrong, in screenshots or the end of `~/.local/state/droidforge/devkit.log`.

- **2026-12-03 — New apps: `droidforge-devkit new NAME` and the `new_project` tool.**
  - The user asked how to start a brand new app, and whether reusing the same template hurts quality. It doesn't: the template is only the build setup plus one empty screen, which is how Android Studio's "New project" works too. But copying it by hand gave every app the id `com.example.hello`, so apps replaced each other on the device.
  - `new` copies `templates/hello-java` from `/opt/droidforge/templates` (setting `DROIDFORGE_TEMPLATES`). It sets the app id (made from the name, or `--package`), moves the Java package folder, and sets `rootProject.name` and `app_name`. The name is escaped for `strings.xml`, e.g. `Mom\'s Recipes`.
  - It writes **`AGENTS.md`** with this setup's limits: SDK 34 only, keep AGP 8.5.2 and the Gradle 8.7 wrapper, don't set the aapt2 override in the project, libraries need internet on first build. **`CLAUDE.md`** imports it with `@AGENTS.md`. This is the main quality lever: without it, agents tend to "upgrade" to versions that aren't installed. It also writes a `.gitignore`, and runs `git init` plus a first commit when git has an identity. It never invents one.
  - Location: an empty current folder (hidden files ignored) becomes the project; otherwise `./<slug>`. It refuses non-empty targets and creating inside another project. After `new_project`, the MCP server's tools work on the new project.
  - Started from a template rather than generated from scratch: Gradle's wrapper includes a binary jar that an agent can't write, and the versions must match what setup installed.
  - Verified on the Tab S9 the same day: see the next entry.
  - Later, maybe: a Kotlin (+ Compose) template, chosen with `new --kotlin`.

- **2026-12-03 — M4 demo on the Tab S9: works.** The user: "Worked amazing. Got the app running, it was switching between the app and the terminal taking screenshots, and commited everything."
  - A project made by `droidforge-devkit new` builds on the device, and Claude Code ran the full loop on it: build, install, launch, screenshots, and its own git commits.
  - Bringing the app to the front for screenshots works on Android 17.
  - **Tapping and typing work.** The user: "It did tap and type. And it was testing different scenarios. He typed the longest number, small numbers, different scenarios". The agent tested edge cases on its own (very long and very small amounts) and restarted the app between scenarios.
  - The switching between the app and Termux was the agent closing and reopening the app between test cases, not the phone mode. Auto-detection on the tablet is fine.
  - **M4 is verified on the Tab S9.**
  - Still open:
    - Phone mode (`DROIDFORGE_RETURN_TO_TERMUX=on`, checklist step 5) hasn't been tried.
    - `RESUMED_RE` isn't confirmed on Android 17. If the format doesn't match, `resumed_packages()` is empty and the "another app in front" check is skipped without a word. Check with `adb shell "dumpsys activity activities | grep ResumedActivity"`.
    - Typing `%` isn't tested (only numbers were typed).

- **2026-12-03 — M5 started: `doctor.sh`, troubleshooting, other agents.**
  - `doctor.sh` runs in Termux and changes nothing. The one exception: it reconnects ADB if the port changed, and tells the dev kit in Debian the new port.
    - It checks the device, ADB, child process restrictions, battery, and the Termux packages.
    - It checks Debian, and whether the clone has changes that `setup.sh` hasn't installed yet. That check compares a fingerprint of the files with `/opt/droidforge`.
    - Each failed check prints ✗ with a one-line fix. Smaller worries print `!`. It exits 1 if anything failed.
  - The Debian checks are `debian-provision.sh --doctor`, so they share setup's variables. They cover the packages, Java, aapt2, the sdkmanager version, the license, the SDK packages, the Gradle override, the dev kit (installed, up to date, and `droidforge-devkit check`), and Claude Code's MCP registration.
    - `doctor.sh` copies the clone's version into Debian for each run, so it never runs old checks.
    - Run inside Debian by mistake, it checks Debian's half and says so.
  - ShellCheck is now clean (installed from PyPI's `shellcheck-py` on the laptop). It found a real bug: the battery check used `grep -q` in a pipe under `pipefail`, and could miss that Termux is unrestricted.
  - `docs/troubleshooting.md` is organized by symptom. `docs/other-agents.md` covers Codex (syntax checked with the installed CLI), and Gemini CLI and opencode (from their docs; opencode uses the newer `mcp.servers` format). Only Claude Code has actually been tested.
  - `docs/how-it-works.md` from §5 was skipped: the README and `devkit/README.md` already cover it.
  - Laptop: 92 shell checks, including the doctor against a fake Debian and a fake Termux.
  - **M5 device test (Tab S9):**
    1. `git pull`, then `bash doctor.sh`. Expect one `!` ("changes that aren't installed yet"), because setup hasn't run since the pull.
    2. `bash setup.sh`, then `bash doctor.sh` again. Expect no ✗.
    3. Turn Wireless debugging off, then run `bash doctor.sh`. Expect ✗ "ADB isn't connected", with the fix. Turn it back on.
  - Still to do for M5:
    - screenshots for the README and `manual-steps.md`, which need the user;
    - a final check of the repo and its history for anything private;
    - making the repo public, which needs the user's go-ahead.

- **2026-12-03 — Split screen, screenshots, getting ready to go public.**
  - The user noticed the app didn't open next to Termux; it opened full screen. Asked to fix that, the agent improvised with its own shell (raw `adb`): it first got full screen again, then a floating window on the right half (screenshot in the README). **That's the expected behaviour today.** The dev kit opens apps the normal way and never arranges windows, and the README says the user sets up split screen.
    - Likely snag, TODO(verify-on-device): `launch` with restart (force-stop, then start) probably drops the app out of split screen. Bringing it to the front without a restart should keep it where it was.
    - **Idea for later (not started; the user doesn't mind for now):** an opt-in such as `DROIDFORGE_WINDOW=split|float`, so `launch` opens the app next to Termux on tablets. It would use `am start --windowingMode` and launch bounds. It needs device experiments: support differs by Android version and brand (Samsung has its own pop-up view).
  - Screenshots from the user are in `docs/images/`, scaled down and stripped of metadata: Claude Code next to the to-do app, the tip calculator, and the to-do app in dark mode. The raw files in the repo root are now git-ignored.
  - Added for a public repo: `CONTRIBUTING.md`, `SECURITY.md` (private reporting), issue templates (bug, device report), a PR template, and GitHub Actions (shell tests, ShellCheck, pytest).
  - **Steps to make the repo public** (the user said not yet):
    1. ~~Decide about the author email.~~ Done 2026-12-03 at the user's request. All history now uses the author name SilverBoi78 and GitHub's noreply address. GitHub kept the old commits reachable by their IDs after the force push, so the repo was recreated with the clean history. The old one was renamed `droidforge-old-delete-me`, and the user deletes it in the browser.
    2. `gh repo edit SilverBoi78/droidforge --visibility public --accept-visibility-change-consequences`
    3. Turn on private vulnerability reporting, which `SECURITY.md` relies on: `gh api -X PUT repos/SilverBoi78/droidforge/private-vulnerability-reporting`
    4. Check that the README's images and links render on GitHub, and that the Actions run passes.
  - First doctor run on the Tab S9, after `setup.sh`, found two bugs:
    - Two false warnings ("changes that aren't installed yet" and "the installed dev kit is older"). `pip install` leaves `build/` and `*.egg-info` in `/opt/droidforge/devkit`, and both fingerprints counted them. They're now ignored, with a test that fails without the fix.
    - It hung at the Claude Code step. It ran `claude mcp get` under `timeout`, which takes the terminal away from `claude`, so `claude` probably stopped and waited for it. The doctor now reads `~/.claude.json` (`mcpServers.droidforge`, the place `claude mcp add --scope user` writes to; checked on the laptop with a throwaway home) and doesn't run `claude` at all.
  - After the fix (`git pull`, `setup.sh`, `doctor.sh`), the user reported "Doctor ran clean, no problems". **`doctor.sh` is verified on the Tab S9.** Not tried yet: the doctor with Wireless debugging off (M5 checklist step 3).


- **2026-12-03 — The repo is public** (the user: "make it public"). https://github.com/SilverBoi78/droidforge
  - Private vulnerability reporting is on, for `SECURITY.md`. Checked without logging in: the README images load, and every relative link in the docs points to an existing file. "New issue" and "Report a vulnerability" ask visitors to log in, as expected.
  - **M5 is done.** Still open from earlier milestones:
    - phone mode on a real phone;
    - `RESUMED_RE` on Android 17;
    - the doctor with Wireless debugging off;
    - the split-screen idea.
  - Next ideas from §9 "Later": a Kotlin + Compose template, newer SDKs, and devices other than the Tab S9.

- **2026-12-03 — Next: M6 (newer SDK) and M7 (Kotlin + Compose).** The user wants both. The plan is §13. It starts with an experiment script on the Tab S9 to find out which ARM aapt2 can build for API 36/37 (Debian's Android 14 build, or Termux's 16.0.0.4).

- **2026-12-03 — M6 step 1: the SDK probe is written** (`bash tools/sdk-probe.sh` in Termux). The user asked for "the latest version of everything", and for a way to keep up with new versions.
  - `tools/latest_versions.py` looks up the newest stable versions from official sources: Google's Maven (AGP, Compose BOM, activity-compose), Google's SDK repository (platforms, build-tools), Gradle's version service, and Maven Central (Kotlin). Standard library only.
    - Google now publishes minor API levels (`platforms;android-37.0`, `37.1`, `37.2`). The probe uses major 37, which is what Play checks, and lets AGP fetch the exact package it wants. The license is already accepted. If Google asks for a new one, the probe stops and says to run `sdkmanager --licenses`.
    - For the API 36 fallback, it picks the newest Compose BOM and activity-compose whose AARs say `minCompileSdk` ≤ 36 (read from `aar-metadata.properties`).
  - Versions found on 2026-12-03:
    - newest: API 37 (37.2), AGP 9.5.3, Gradle 9.9.3, Kotlin 2.5.0, Compose BOM 2026.12.00, activity-compose 1.13.0, build-tools 37.0.0;
    - fallback: API 36, AGP 8.13.2, Gradle 8.14.8, Compose BOM 2026.06.01.
  - What the probe does, for each aapt2 (Debian's `/usr/bin/aapt2`; Termux's `/data/data/com.termux/files/usr/bin/aapt2`), each stack and each app (Java, Compose):
    - builds a throwaway project in `~/droidforge-probe`;
    - installs and opens it with the dev kit;
    - checks that `ui_tree` sees the text and that `tap --text` works, which also tests Compose with the dev kit;
    - uninstalls it again.
    - The aapt2 is passed with `-P` on the command line (it beats `~/.gradle/gradle.properties`), so nothing in the setup changes.
  - Current proot-distro (Python rewrite) binds `$PREFIX`, `/system`, `/apex` and the linker config into normal guests by default (`session_command.py`), so Termux's aapt2 should be callable from Debian as it is.
  - Laptop: 10 offline tests (fake web, generated projects), and a dry run that looks up live versions and writes the projects. Builds can only happen on the device (no Android SDK on the laptop).
  - **Keeping up with new versions (planned):** a weekly GitHub Actions job, `tools/check_versions.py`, compares `versions.env` with `latest_versions.py` and opens or updates an issue listing what's newer. It won't upgrade by itself: every bump needs the probe on a device first, because aapt2 compatibility can break. Do this once M6 has moved the pins; until then it would only report what we already know.


- **2026-12-03 — First SDK probe run on the Tab S9 (Android 17, 10.9 GB RAM).**
  - **Debian's aapt2 (2.19, Android 14) can't read android-36 or android-37.0.** Every build failed at `processDebugResources` with `LoadedArsc.cpp:94 RES_TABLE_TYPE_TYPE entry offsets overlap actual entry data`, then `failed to load include path .../android.jar`. The resource table format changed, so candidate 1 is out for new SDKs.
  - **Termux's aapt2 (2.20-android-16.0.0_r4, `pkg install aapt2`) works when Debian calls it at `/data/data/com.termux/files/usr/bin/aapt2`**, with no wrapper or env.
    - Newest stack, Java (API 37.0, AGP 9.5.3, Gradle 9.9.3): built in 24 s; opens; `ui_tree` sees the text.
    - AGP 8 stack (API 36): Java built in 25 s; Compose (BOM 2026.06.01) built in 43 s, opens, `ui_tree` sees the text, and `tap --text` works on a Compose button.
    - Today's stack (API 34, AGP 8.5.2): Java built in 41 s and opens. So **one aapt2 (Termux's) can serve old and new projects.**
    - Peak memory 1.1–2.1 GB. These times are after the downloads.
  - **The newest Compose failed on both aapt2s** at `checkDebugAarMetadata`: `androidx.compose.foundation:foundation-android:1.13.1` needs compileSdk **37.1** or later. That's a minor API level, and the probe asked for plain 37. The probe now uses the newest minor level from Google's SDK repository (37.2) with AGP's `compileSdk { version = release(37) { minorApiLevel = 2 } }` (syntax from developer.android.com/about/versions/16/qpr2/setup-sdk). `targetSdk` stays 37.
    - Still unknown: whether Termux's Android-16 aapt2 reads android-37.2's `android.jar`. Re-run `bash tools/sdk-probe.sh --stacks latest --aapt2 termux`.
  - Sharing the report: `termux-open --send` shared it as the wrong file type ("apk"), and `~/storage` didn't exist because `termux-setup-storage` had never run. The wrapper now also copies the report to Downloads when `~/storage` exists, and otherwise says how.
  - Re-run with the minor API level (`--stacks latest --aapt2 termux`): **both pass.** Stack: compileSdk 37.2, targetSdk 37, AGP 9.5.3, Gradle 9.9.3, Kotlin 2.5.0 (AGP 9's built-in Kotlin with the compose plugin), Compose BOM 2026.12.00, activity-compose 1.13.0.
    - Java built in 1m01s (~1.0 GB peak); it opens, and `ui_tree` sees the text.
    - Compose built in 37 s (~1.9 GB peak); it opens, `ui_tree` sees the text, and `tap --text` works.
    - Termux's aapt2 (Android 16 sources) reads android-37.2's `android.jar`. The report reached Downloads by itself.
  - **Step 1 is done. Decision: M6 uses Termux's aapt2 and the newest stack (Stack B).** Debian's aapt2 stays installed, because the dev kit uses Debian's `aapt dump badging` to read APKs. Step 2 should check that it can still read API 37 APKs; launching worked in the probe either way.

- **2026-12-03 — M6 step 2 written (to verify on the Tab S9).**
  - **Pins** (`versions.env`): `platforms;android-37.2` and `build-tools;36.0.0`; COMPILE_SDK 37 + COMPILE_SDK_MINOR 2, TARGET_SDK 37; AGP 9.5.3; Gradle 9.9.3. The distribution and wrapper-jar SHA-256 come from services.gradle.org, and the wrapper files were made by Gradle 9.9.3's own `wrapper` task.
  - **Build-tools 36.0.0** is AGP 9.5.3's default (`ToolsRevisionUtils` in `builder-9.5.3.jar`), and the probe built with it. The template doesn't set `buildToolsVersion`; setup installs 36.0.0 up front. A future AGP bump must re-check its default.
  - **aapt2:**
    - `aapt2` is now a Termux package. Debian calls it directly at `AAPT2_PATH=/data/data/com.termux/files/usr/bin/aapt2`, with no wrapper (the probe showed none is needed).
    - Setup switches the old `/usr/bin/aapt2` override without asking, keeping a backup. It asks before changing any other value.
    - The doctor flags the old value. Debian's `aapt` stays for `aapt dump badging`; if that can't read a new APK, the dev kit falls back to `build.gradle(.kts)`.
  - **Changed from §13.4: SDK 34 isn't installed next to the new SDK.**
    - Existing setups already have it, and new setups have no SDK 34 projects.
    - If an old project comes to a new setup, AGP downloads the missing platform by itself, since the license is already accepted. The probe relied on exactly that for android-36/37.0 and build-tools 36.0.0.
  - **Template:** Kotlin script build files, the same shape the probe built. `android.useAndroidX=true` as in the probe; `nonTransitiveRClass` dropped (it's the default). The root layout has `fitsSystemWindows` because of edge-to-edge (targetSdk 35+).
  - **AGENTS.md for new projects:**
    - Names the new versions.
    - AGP 9's built-in Kotlin: no `kotlin.android` plugin; the compose plugin is enough.
    - Edge-to-edge.
    - Android 16+ ignoring orientation locks on tablets.
    - Shell tests check that it agrees with `versions.env`.
  - **The probe's `current` stack** reads `versions.env`. When Kotlin/Compose pins are added (M7), it builds a Compose app with them too. Default aapt2 is now `termux`.
  - **To verify on the Tab S9:**
    - re-run `bash setup.sh` (aapt2 switch, SDK 37.2 install, sample build);
    - `droidforge-devkit new` + build/install/launch;
    - an existing SDK 34 app still builds;
    - whether `aapt dump badging` (Debian, Android 14) reads an API 37 APK. If it doesn't, the package name still comes from the Gradle file, but `launch` loses the activity name.

- **2026-12-04 — M6 step 2 verified on the Tab S9.** `setup.sh` re-run (aapt2 switch, SDK 37.2, new sample) and `doctor.sh` came back clean. Claude Code made a new app (a calorie tracker) from the new template, then built, installed and tested it: taps and typed numbers worked. Not reported yet: whether an existing SDK 34 app (the tip calculator) still builds. The probe's `current` stack (API 34 with Termux's aapt2) passed earlier, so it's expected to.
- **2026-12-04 — M7 (step 3) written: `templates/compose-kotlin`, to verify on the Tab S9.**
  - **Template:** the same wrapper, SDK, AGP and gradle.properties as the Java one.
    - Compose compiler plugin (Kotlin 2.5.0), no `kotlin.android` (AGP 9).
    - BOM 2026.12.00 (ui 1.13.1, material3 1.5.0) and activity-compose 1.13.0, pinned in `versions.env`. The shell tests check the template against them.
    - `kotlin.compiler.execution.strategy=in-process` in the project's gradle.properties, as in the probe.
  - **Screen:**
    - `enableEdgeToEdge()` + `Scaffold`; a light/dark `AppTheme` with dynamic colors on 31+;
    - a greeting from `strings.xml` (so `new` renames it), and a button with `testTag("tap_button")`;
    - `Modifier.semantics { testTagsAsResourceId = true }` on the root.
  - **No opt-in for `testTagsAsResourceId`.** It's stable in ui 1.13.1: the class has no experimental marker. `ExperimentalComposeUiApi` isn't in ui-android 1.13.1, so an `@OptIn` for it would break the build.
  - **Checked on the laptop:**
    - Gradle 9.9.3 configures the project and resolves all dependencies;
    - every class the screen uses exists in the resolved AARs.
    - Not compiled: the laptop has no Android SDK and no javac.
  - **`newproject.py`:**
    - `template` = `java` (default) or `compose`;
    - renames the package folder under `src/main/java` or `src/main/kotlin`;
    - Kotlin hard keywords added to the reserved package words;
    - `AGENTS.md` = shared limits + per-template notes. The Compose notes cover the BOM, keeping in-process Kotlin, test tags, contentDescription, tapping fields before typing, and animations.
  - **The default stays Java** until Compose is verified on the device. Then decide with the user (plan §13.4).
  - **To verify on the Tab S9:** `droidforge-devkit new NAME --compose`, then build/install/launch; `ui_tree` shows `id=tap_button`; tap by text and by id; light and dark mode; first and later build times.
- **2026-12-04 — M7 verified on the Tab S9; Compose is the default.**
  - On the device: `new --compose` built, opened, tapped, and followed dark mode.
  - The user chose Compose as the default for `new` and `new_project`. It's Google's current way to build Android UIs, and what most examples and agents expect.
  - `--java` / `template="java"` keeps the Java template.
  - setup's sample build stays on the Java template: it's a quick check of the toolchain and doesn't download Compose.
  - Next: weekly version tracking (`tools/check_versions.py` + a GitHub Actions job).
- **2026-12-04 — Version tracking added.**
  - `tools/check_versions.py` (stdlib) compares `versions.env` with `latest_versions.py`: SDK platform including the minor level, AGP, Gradle, the newest AGP's default build-tools (read from its `builder` jar), Kotlin, Compose BOM and activity-compose.
  - Exit codes: 0 = current, 10 = newer exists, 1 = couldn't check. A single failed lookup shows as "couldn't check" instead of failing the whole run.
  - `.github/workflows/versions.yml` runs Mondays at 06:17 UTC and on demand. When something is newer, it opens or edits the one open issue labelled `versions`; when droidforge catches up, it closes it.
  - It never upgrades anything: every bump goes through the probe on a device first.
  - `read_env` moved to `latest_versions.py`; the probe uses it.
