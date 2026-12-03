# droidforge

**Build Android apps on your Android device, with a coding agent doing the work.**

> Status: early work in progress (milestone M1). The setup script and the dev kit don't
> exist yet. See [the plan](docs/PLAN.md).

droidforge turns a recent ARM64 Android phone or tablet into a full app-development
machine. A coding agent (Claude Code first; Codex, Gemini CLI, opencode and others later) can
run the whole loop on the device:

```
agent writes code → build APK → install → open app → screenshot + error logs → agent fixes → repeat
```

No laptop and no emulator. The device you build on is also the device you test on.

## Who it's for

- Anyone with a recent **ARM64 Android device (Android 12+)** who wants to build apps on it.
- Reference device: Samsung Galaxy Tab S9 (Snapdragon, One UI 8 / Android 16).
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
2. Debian provides Java, an ARM-native `aapt2`, the Android SDK and Gradle.
3. **Wireless debugging + ADB** lets the device install and control apps on itself.
4. A small **MCP server** (the "dev kit") gives the agent simple buttons: build, install,
   launch, screenshot, logs, tap, type.

## Quick start

Not ready yet. For now:

1. Do the phone settings in **[docs/manual-steps.md](docs/manual-steps.md)**.
2. Follow the hand-verified recipe in [docs/PLAN.md §3](docs/PLAN.md#3-verified-recipe-worked-by-hand-on-the-tab-s9).
3. Start from the template in [`templates/hello-java`](templates/hello-java).

Later this becomes one command in Termux: `bash setup.sh`.

## What's in the repo

| Path | What it is | Status |
|---|---|---|
| `docs/PLAN.md` | Full project plan and the verified manual recipe | ✅ |
| `docs/manual-steps.md` | Phone settings you have to change by hand | ✅ |
| `scripts/versions.env` | Every pinned version, URL and checksum in one place | ✅ |
| `templates/hello-java/` | Smallest app that builds on ARM | ✅ (re-test on device) |
| `setup.sh`, `scripts/*.sh` | One-command setup, safe to re-run | M2 |
| `devkit/` | MCP server with the agent's build/test tools | M3–M4 |
| `doctor.sh` | Checks your setup and explains how to fix problems | M5 |

## Security

Wireless debugging gives powerful access to your device. Only turn it on when you're on
Wi-Fi you trust, and turn it off when you're not developing. If a coding agent runs
on its own (for example Claude Code's auto mode), it can control your device through ADB.
The dev kit limits itself to your project's own app by default.

## Credits

Built on [Termux](https://termux.dev) and
[proot-distro](https://github.com/termux/proot-distro) (Termux team), Debian's Android tools
packagers (the ARM64 `aapt`/`aapt2` packages), and AOSP. Inspired by Google's Android CLI. See
[docs/PLAN.md §11](docs/PLAN.md#11-prior-art--credits).

## License

[MIT](LICENSE)
