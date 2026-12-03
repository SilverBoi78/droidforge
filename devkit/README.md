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

Every tool works on the Gradle project in the current folder (or the nearest folder above it with
`gradlew`). Actions only touch **that project's own app**; there is no "run any adb command" tool.
Every action is logged to `~/.local/state/droidforge/devkit.log`.

`setup.sh` installs the dev kit inside Debian and registers it with Claude Code. You don't
need to do anything here by hand.

## Command line

The same actions work without MCP, for people and for agents without MCP support:

```sh
droidforge-devkit check        # is everything working? (adb, device, aapt, SDK)
droidforge-devkit status
droidforge-devkit build        # or: build clean
droidforge-devkit install
droidforge-devkit launch
droidforge-devkit logs -n 100 -l W
droidforge-devkit screenshot shot.png
```

## Using it with other agents

The server is the command `/root/.local/bin/droidforge-devkit` (inside Debian), speaking MCP over
stdin/stdout. For Claude Code, `setup.sh` already ran:

```sh
claude mcp add --scope user droidforge -- /root/.local/bin/droidforge-devkit
```

Other agents take the same command in their MCP settings. A project-level `.mcp.json`
(read by Claude Code and several other agents) looks like this:

```json
{
  "mcpServers": {
    "droidforge": { "command": "/root/.local/bin/droidforge-devkit" }
  }
}
```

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

TODO(verify-on-device): this setup hasn't been tested on a device yet. If `droidforge-devkit check`
can't reach the device, these settings in `~/.config/droidforge/devkit.env` (inside Debian)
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
