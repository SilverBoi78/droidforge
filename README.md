# droidforge

**Build Android apps on your Android device, with a coding agent doing the work.**

> Status: early, but the whole loop works on a Galaxy Tab S9. Claude Code builds a new app,
> installs it, opens it, taps and types through its own test cases, and fixes what it finds.
> Phones and other tablets haven't been tested yet. See [the plan](docs/PLAN.md).

![Claude Code in Termux on the left, the to-do app it just built on the right](docs/images/agent-and-app.jpg)

*Claude Code (left) has just added dark mode to a to-do app and is checking it on the same tablet
(right). The app was started with `droidforge-devkit new` and built from a couple of plain requests.*

droidforge turns a recent ARM64 Android phone or tablet into a full app-development
machine. A coding agent (Claude Code first; Codex, Gemini CLI, opencode and others later) can
run the whole loop on the device:

```
agent writes code → build APK → install → open app → tap around, screenshot, read errors → agent fixes → repeat
```

No laptop and no emulator. The device you build on is also the device you test on.

## Who it's for

- Anyone with a **64-bit ARM Android device running Android 11 or newer** who wants to build apps
  on it. About 6 GB free storage; 6 GB+ RAM recommended.
- Reference device: Samsung Galaxy Tab S9 (Snapdragon, One UI 8, Android 17).
- You don't need to know Android development. The agent writes the code, and droidforge
  gives it reliable tools for building and testing.

## Why this exists

Google's official Android CLI (April 2026) gives agents
commands like `android build`, `android install` and `android screen capture`. But it only runs
on x86_64 Linux, macOS and Windows. Several of Google's Android build tools are x86-only too.
droidforge fills that gap for ARM devices. It uses ARM builds from Termux and Debian, and
mirrors Android CLI's command names where it makes sense.

## How it works (short version)

1. **Termux** (a terminal app) runs **Debian Linux** inside it with `proot-distro`.
2. Debian provides Java, the Android SDK and Gradle; Termux provides an ARM-native `aapt2`.
   New apps use the newest Android (17, API 37) and build tools.
3. **Wireless debugging + ADB** lets the device install and control apps on itself.
4. A small **MCP server** (the "dev kit") gives the agent simple buttons: build, install,
   launch, screenshot, logs, tap, type.

## Quick start

1. Install Termux and change the phone settings in **[docs/manual-steps.md](docs/manual-steps.md)**
   (about 10 minutes, once).
2. In Termux:
   ```sh
   pkg install git
   git clone https://github.com/SilverBoi78/droidforge
   cd droidforge
   bash setup.sh
   ```
   The script explains each step and asks before doing anything you need to decide.
   It's safe to run again: it skips whatever is already done.
3. When it's finished:
   ```sh
   proot-distro login debian
   droidforge-devkit new tip-calculator
   cd ~/tip-calculator && claude
   ```
   Then describe the app you want ("a tip calculator: I type the bill and pick 10, 15 or 20%").
   Claude Code uses droidforge's tools to build the app, install it, open it, tap and type in
   it, take screenshots and read the error logs, and fixes what goes wrong.

   `droidforge-devkit new` starts each app from a small template that's known to build on the
   device, with its own name and app id, so apps don't replace each other. Apps are Kotlin with
   Jetpack Compose (Material 3, light and dark mode); add `--java` for Java with classic
   layouts instead. It also writes notes
   for the agent (`AGENTS.md`) about what this setup can and can't do. You can also start
   `claude` in an empty folder and say "make me an app that…": it creates the project itself.

   On a phone the app covers the whole screen, so after each step droidforge switches back to
   Termux for you; the app stays open in Recents. On a tablet, put Termux and the app side by
   side to watch both: open Recents, tap the app's icon, and choose split screen. droidforge
   doesn't arrange windows for you.

Apps Claude Code made this way, each from one request and a few follow-ups:

<p>
  <img src="docs/images/tip-calculator.jpg" width="49%" alt="A tip calculator: bill amount, tip buttons from 10 to 25%, split between people, round up">
  <img src="docs/images/todo-dark.jpg" width="49%" alt="A to-do list app in dark mode with filters and a progress bar">
</p>

After a reboot, Wireless debugging gets a new port. Reconnect with
`bash scripts/termux-setup.sh adb` (in Termux, inside the `droidforge` folder).

**Something not working?** Run `bash doctor.sh` in Termux. It checks the whole setup, changes
nothing, and says how to fix each problem. More in [docs/troubleshooting.md](docs/troubleshooting.md).

**Other coding agents** (Codex, Gemini CLI, opencode): see [docs/other-agents.md](docs/other-agents.md).

## What's in the repo

| Path | What it is | Status |
|---|---|---|
| `docs/PLAN.md` | Full project plan and the verified manual recipe | ✅ |
| `docs/manual-steps.md` | Phone settings you have to change by hand | ✅ |
| `docs/troubleshooting.md` | Common problems and how to fix them | ✅ |
| `docs/other-agents.md` | Using the dev kit with Codex, Gemini CLI, opencode | ✅ (only Claude Code tested) |
| `scripts/versions.env` | Every pinned version, URL and checksum in one place | ✅ |
| `templates/compose-kotlin/` | New apps: Kotlin + Jetpack Compose (default for `new`) | ✅ |
| `templates/hello-java/` | Smallest app that builds on ARM (Java, XML layouts; `new --java`) | ✅ |
| `setup.sh`, `scripts/*.sh` | One-command setup, safe to re-run | ✅ |
| `tests/run-shell-tests.sh` | Tests for the setup scripts; run on any computer, no device needed | ✅ |
| `devkit/` | MCP server with the agent's build/test tools ([details](devkit/README.md)) | ✅ |
| `doctor.sh` | Checks your setup and explains how to fix problems | ✅ |

## Tested devices

| Device | Android | Result |
|---|---|---|
| Samsung Galaxy Tab S9 (Snapdragon) | 17 (API 37) | ✅ `setup.sh` works, including re-runs and reconnecting after a reboot. Claude Code built and tested a tip calculator on its own. |

Other devices should work; see the brand notes in
[docs/manual-steps.md](docs/manual-steps.md#other-phones-and-tablets). If you try one, run
`bash scripts/termux-setup.sh report` in Termux and share the output (IP addresses and device
IDs are removed), whether it worked or not.

## Contributing

Bug reports, device reports and pull requests are welcome; see [CONTRIBUTING.md](CONTRIBUTING.md).
Most useful right now: trying droidforge on a phone or a non-Samsung device, and sharing the
result of `bash scripts/termux-setup.sh report`.

## Security

Wireless debugging gives powerful access to your device. Only turn it on when you're on
Wi-Fi you trust, and turn it off when you're not developing. If a coding agent runs
on its own (for example Claude Code's auto mode), it can control your device through ADB.
The dev kit limits itself to your project's own app by default. To report a security problem,
see [SECURITY.md](SECURITY.md).

## Credits

Built on [Termux](https://termux.dev) and
[proot-distro](https://github.com/termux/proot-distro) (Termux team), Debian's Android tools
packagers (the ARM64 `aapt`/`aapt2` packages), and AOSP. Inspired by Google's Android CLI. See
[docs/PLAN.md §11](docs/PLAN.md#11-prior-art--credits).

## License

[MIT](LICENSE)
