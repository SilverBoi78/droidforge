# Troubleshooting

**Start here:** run the doctor in Termux. It checks everything and says how to fix what's wrong.
It doesn't change anything.

```sh
cd ~/droidforge
bash doctor.sh
```

Fix problems from the top down: a later problem often goes away once an earlier one is fixed.
If you're stuck, run `bash scripts/termux-setup.sh report` and share the output in a
[GitHub issue](https://github.com/SilverBoi78/droidforge/issues). IP addresses and device IDs
are removed from it.

A reminder of where things run:

- **Termux** is the terminal app. `setup.sh`, `doctor.sh` and `termux-setup.sh adb` run here.
- **Debian** runs inside Termux. Open it with `proot-distro login debian`, and leave it with
  `exit`. Your apps, Claude Code and `droidforge-devkit` live here.

---

## Connecting (ADB and Wireless debugging)

### "The device isn't connected over ADB" / nothing works after a reboot

Wireless debugging turns off after a reboot, and it gets a new port each time it's turned on.

1. Connect to Wi-Fi. It doesn't need internet access.
2. Settings → Developer options → **Wireless debugging** → on.
3. In Termux: `bash ~/droidforge/scripts/termux-setup.sh adb`

You don't need to pair again. If it says it can't connect, check that Wireless debugging is
still on: some phones turn it off when the Wi-Fi changes.

### Pairing fails ("Wrong password or connection was dropped")

- The pairing code expires when the **Pair device with pairing code** window closes. Keep it
  open (use split screen) and type the code shown right now.
- The pairing port is the one under the code, not the one on the main Wireless debugging screen.
- Still failing? In Wireless debugging, remove the old entries under **Paired devices**. Then
  run `bash scripts/termux-setup.sh adb` and answer **yes** when it asks "Pair again?".

### "The device hasn't allowed this ADB connection yet"

Look for an **Allow debugging?** prompt on the screen and tap **Allow**.

### `droidforge-devkit: command not found`

It lives in Debian, not Termux. Open Debian first (`proot-distro login debian`), or run it from
Termux like this:

```sh
proot-distro login debian -- /root/.local/bin/droidforge-devkit check
```

If it's also missing in Debian, run `bash setup.sh` in Termux again.

---

## Building

### The build stops halfway, or "Gradle build daemon disappeared unexpectedly"

Android closed Gradle in the background. Check both:

- Settings → Developer options → **Disable child process restrictions** → on (Android 12+).
  `bash doctor.sh` tells you if it's off; `bash setup.sh` can turn it on through ADB.
- Settings → Apps → Termux → Battery → **Unrestricted**, so Termux isn't paused when the
  screen turns off.

On devices with 4–6 GB of RAM, close other apps while building. Gradle needs about 2 GB.

### An error mentioning `aapt2` ("Daemon startup failed", "Syntax error", "not found")

Gradle is using Google's own aapt2, which only runs on x86 computers. droidforge tells Gradle
to use Termux's ARM build instead (the `aapt2` package in Termux), in
`~/.gradle/gradle.properties` (inside Debian):

```properties
android.aapt2FromMavenOverride=/data/data/com.termux/files/usr/bin/aapt2
```

`bash doctor.sh` checks this, and `bash setup.sh` sets it. Also make sure the project's own
`gradle.properties` doesn't set a different `android.aapt2FromMavenOverride`.

Setups from before December 2026 used Debian's aapt2 (`/usr/bin/aapt2`). It comes from
Android 14 and can't read SDK 36 or newer: builds fail with *"RES_TABLE_TYPE_TYPE entry offsets
overlap actual entry data"* and *"failed to load include path …/android.jar"*. Run
`bash setup.sh` again in Termux; it installs Termux's aapt2 and switches Gradle to it.

The warning *"The option setting 'android.aapt2FromMavenOverride' is experimental"* is
expected. You can ignore it.

### `sdkmanager`: ".../bin/android: not found"

Newer SDK command-line tools call a Google program that only runs on x86. droidforge pins a
version that works on ARM. Run `bash setup.sh`, which offers to replace the newer version.

### "Failed to find target" / "requires libraries … to compile against version 37.1 or later"

The project asks for an Android SDK version that isn't installed. droidforge installs
**Android 37.2** (Android 17) with build-tools 36.0.0, and new projects use it:

```kotlin
compileSdk {
    version = release(37) {
        minorApiLevel = 2
    }
}
```

and `targetSdk = 37` (in `app/build.gradle.kts`). Newer libraries, such as Compose 1.13, need
37.1 or later, so plain `compileSdk = 37` isn't enough for them.

Apps made before December 2026 use SDK 34 with Android Gradle Plugin 8.5.2. They keep building
as they are. To move one to the new versions, ask the coding agent to update it to match a new
project from `droidforge-devkit new` (Android Gradle Plugin 9.5.3, Gradle 9.9.3, the
`compileSdk` above).

### "Could not resolve …" / "Could not GET …"

Gradle couldn't download a library or plugin. The first build, and the first build after
adding a library, needs internet. Check the connection and build again; what's already
downloaded is kept.

### The first build takes forever

The first build of each project downloads Gradle and the Android build plugin and warms up
Java. 5–10 minutes is normal. Later builds take seconds to a minute.

---

## Testing the app (the dev kit)

### "Another app is in front of …, so droidforge won't tap or type there"

Something covered the app: a notification, the keyboard's settings, another app. Close it, or
ask the agent to `launch` the app again.

### The screenshot is completely black

The screen is off or locked, or the app blocks screenshots (banking apps and some video
players do; apps you build don't, unless they set `FLAG_SECURE`). Unlock the screen and try
again.

### "Couldn't read the screen's elements … idle"

The app is animating all the time, so Android can't take a snapshot of what's on screen. The
agent can use screenshots instead. Turning down **Developer options → Animator duration scale**
also helps.

### Typing doesn't work for some characters

`type_text` can only type plain ASCII (English letters, digits, punctuation). That's a limit of
Android's `input text` command. Emoji and accented letters don't work.

### On a tablet, the app opens full screen instead of next to Termux

That's expected: droidforge opens the app the normal way and doesn't arrange windows. Put the
two side by side yourself: open Recents, tap the app's icon at the top of its card, and choose
split screen (the menu's wording differs by brand). When the agent opens the app again
without restarting it, it stays where you put it.

A restart (`launch`, which by default starts the app fresh) may open it full screen again.
Then put it back the same way.

### On a phone, the app keeps disappearing

That's on purpose: on phones, droidforge switches back to Termux after every action, so you
can see what the agent is doing. The app stays open: switch to it with the **Recents** button.
To keep the app in front instead, put this in `~/.config/droidforge/devkit.env` inside Debian:

```sh
DROIDFORGE_RETURN_TO_TERMUX=off
```

### "INSTALL_FAILED_UPDATE_INCOMPATIBLE"

An app with the same id but a different signature is already installed, for example one built
on another computer. It has to be uninstalled first, which deletes its data. The agent is told
to ask you before doing that.

### Xiaomi, Redmi, POCO: installing or tapping fails

Turn on **Install via USB** and **USB debugging (Security settings)** in Developer options.
See [manual-steps.md](manual-steps.md#other-phones-and-tablets).

---

## Claude Code

### Claude asks permission for every tool call

Type `/permissions` in Claude Code and allow `mcp__droidforge`. That allows all of droidforge's
tools; Claude still asks about anything else, such as shell commands.

### Claude doesn't have droidforge's tools

Inside Debian:

```sh
claude mcp add --scope user droidforge -- /root/.local/bin/droidforge-devkit
```

Then restart Claude Code. `bash doctor.sh` checks this.

### Installing a new app replaced another one

Each app needs its own app id (`applicationId` in `app/build.gradle`). Apps made with
`droidforge-devkit new` get their own. If you copied a project by hand, change its
`applicationId` to something new, like `com.example.myotherapp`.

---

## Updating droidforge

```sh
cd ~/droidforge
git pull
bash setup.sh
```

`setup.sh` skips what's already done and reinstalls the dev kit if it changed. `bash doctor.sh`
warns when you pulled an update but haven't run `setup.sh` yet.
