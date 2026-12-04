# droidforge dev kit

An [MCP](https://modelcontextprotocol.io) server that gives a coding agent simple, reliable
"buttons" for Android development **on the device it runs on**:

| Tool | What it does |
|---|---|
| `device_status` | Is the device connected over ADB? Model, Android version, screen size. Reconnects if the port changed. |
| `build` | `./gradlew assembleDebug`. Returns success + APK path, or **only** the errors as `file:line: message`. The full log is saved to a file. |
| `install` | Installs the newest built APK (`adb install -r`, keeps app data). Explains common failures. |
| `launch` | Opens the app fresh. Says whether it is still running a moment later; includes the crash if it died on start-up. |
| `screenshot` | Screenshot of the device, scaled down (default: longest side 1024 px) to save tokens. Warns if the screen is black. |
| `logs` | The app's logcat since the last launch (its own process only), crashes first. |
| `ui_tree` | The app's buttons, texts and fields, each with its center (x, y), size and state (clickable, focused, checked...). Cheaper and more exact than a screenshot. |
| `tap` | Tap an element by its text, description or id (`tap(text="Calculate")`), or at (x, y). |
| `swipe` | Swipe `up`/`down`/`left`/`right` across the app, or between two points. |
| `type_text` | Type into the focused field (plain ASCII; new lines press Enter). |
| `key` | Press BACK, ENTER, DEL (backspace), TAB, arrows and a few more. No power or volume keys. |
| `stop` | Force-stop the app. |
| `uninstall` | Uninstall the app. This deletes its data, so the agent is told to ask first. |
| `new_project` | Start a new app from droidforge's templates (Java, or Kotlin + Compose), with its own name and app id (see below). |

Every tool works on the Gradle project in the current folder (or the nearest folder above it with
`gradlew`). Actions only touch **that project's own app**; there is no "run any adb command" tool.
Every action is logged to `~/.local/state/droidforge/devkit.log`.

**Coordinates** are always pixels in the last screenshot (the scaled-down image the agent sees),
and `ui_tree` shows the same numbers. The dev kit converts them to real screen pixels.

**Taps and typing go only to the project's app.** Before each one, the dev kit brings the app to
the front, the way the launcher does: it isn't restarted and keeps its state. If another app stays
in front, it refuses. The exception is Android's permission dialogs ("Allow camera?"), because the
app opens those itself. `ui_tree` hides other apps' elements.

`tap`, `swipe`, `type_text` and `key` take `screenshot=true` to act and look in one step.
If an input makes the app crash, the reply says so and includes the crash.

## New apps

`droidforge-devkit new NAME` (or the `new_project` tool) copies a template that's known to
build on the device, and makes it a new app. `templates/hello-java` (Java, classic XML
layouts) is the default; `--compose` (tool: `template="compose"`) uses
`templates/compose-kotlin` (Kotlin, Jetpack Compose, Material 3). Each new app gets:

- its own **app id** (`com.example.tipcalculator`, or `--package com.you.tips`) and Java package
  folder, so apps don't replace each other on the device;
- the **name** shown on the home screen ("Tip Calculator");
- **`AGENTS.md`** for the coding agent: how to build and test here, and this setup's limits
  (keep the installed SDK and the Gradle plugin and wrapper versions, no x86-only aapt2,
  edge-to-edge layouts). `CLAUDE.md`
  points Claude Code to it;
- a `.gitignore` and a git repository with the starting point saved, if git has your name and
  email.

Where: an empty current folder becomes the project; otherwise a new folder named after the app
is made inside the current one (`--folder` to choose). It refuses to write into a folder that
isn't empty, or into another project.

The template only decides the starting point. The agent can change anything if you ask.
For Compose apps, `AGENTS.md` also explains how to test them with droidforge: test tags show up
as ids in `ui_tree` (the template turns on `testTagsAsResourceId`), and icons need a
`contentDescription` to be found.

## Phones and tablets

The app covers Termux whenever it's in front. On a **tablet**, put Termux and the app side by side
(split screen) to watch both. On a **phone** that's too small, so after each action the dev kit
brings Termux back to the front, and the app stays open in Recents. The agent is told to ask you
to switch to the app (Recents button) when there's something to look at.

The dev kit decides from the screen's "smallest width": under 600 dp is a phone (Android's own
rule). `droidforge-devkit status` shows what it decided. To choose yourself, put this in
`~/.config/droidforge/devkit.env` inside Debian:

```sh
DROIDFORGE_RETURN_TO_TERMUX=on    # or off; auto is the default
```

`setup.sh` installs the dev kit inside Debian and registers it with Claude Code. You don't
need to do anything here by hand.

## Command line

The same actions work without MCP, for people and for agents without MCP support:

```sh
droidforge-devkit new tip-calculator   # start a new app in ~/tip-calculator (run from ~)
droidforge-devkit new tip-calculator --compose   # the same in Kotlin + Jetpack Compose
droidforge-devkit check        # is everything working? (adb, device, aapt, SDK)
droidforge-devkit status
droidforge-devkit build        # or: build clean
droidforge-devkit install
droidforge-devkit launch
droidforge-devkit logs -n 100 -l W
droidforge-devkit screenshot shot.png
droidforge-devkit ui                # what's on screen, with positions
droidforge-devkit tap --text Calculate
droidforge-devkit tap 320 590       # pixels in the last screenshot
droidforge-devkit swipe up
droidforge-devkit type "12.50"
droidforge-devkit key BACK
droidforge-devkit stop
droidforge-devkit uninstall         # asks first
```

## Using it with other agents

The server is the command `/root/.local/bin/droidforge-devkit` (inside Debian), speaking MCP over
stdin/stdout. For Claude Code, `setup.sh` already ran:

```sh
claude mcp add --scope user droidforge -- /root/.local/bin/droidforge-devkit
```

Claude Code asks before each tool call. To let it use droidforge's tools without asking, type
`/permissions` in Claude Code and allow `mcp__droidforge` (all of droidforge's tools). It will
still ask about anything else, such as shell commands.

Other agents (Codex, Gemini CLI, opencode, …) take the same command in their MCP settings.
See [docs/other-agents.md](../docs/other-agents.md).

## How it reaches the device

Termux paired ADB with the device over Wireless debugging. Inside Debian, the dev kit uses
Debian's own `adb` with:

- **the same ADB key** as Termux (`setup.sh` copies it to `/root/.android/`), so Debian is already
  trusted and no second pairing is needed;
- **its own adb server on port 5038** (Termux's uses 5037), so two different adb versions don't
  shut each other's server down;
- **the current Wireless debugging port**, which `bash scripts/termux-setup.sh adb` in Termux writes
  to `~/.local/state/droidforge/adb_connect_port` in Debian. The dev kit also looks for the port
  over mDNS.

After a reboot, the user turns Wireless debugging on and runs `termux-setup.sh adb` in Termux.
The agent can't do that part; the dev kit's error messages tell it exactly what to ask for.

This works on the Galaxy Tab S9 (Android 17). If `droidforge-devkit check` can't reach the
device on another one, these settings in `~/.config/droidforge/devkit.env` (inside Debian)
switch to other approaches without reinstalling:

```sh
# Share Termux's adb server instead of running a second one (if Debian's adb is the same version):
DROIDFORGE_ADB_SERVER_PORT=5037
# Use a different adb program:
DROIDFORGE_ADB=/path/to/adb
```

All settings are listed at the top of [`droidforge_devkit/config.py`](droidforge_devkit/config.py).

## Development (on any computer)

No device needed: tests use a fake device, a fake aapt and a fake Gradle.

```sh
cd devkit
python3 -m venv .venv
.venv/bin/pip install -e '.[test]'
.venv/bin/python -m pytest
```
