# Phone settings you have to change yourself

Android does not let apps or scripts change these settings. You have to flip them by hand,
once. It takes about 10 minutes. `setup.sh` will walk you through the same steps and check
your work where it can.

Menu names below are from a **Samsung Galaxy Tab S9 (One UI 8, Android 16)**. Other phones use
similar names, but the menus may be in different places. If you can't find something, use the
search box at the top of the Settings app.

> Screenshots: TODO, to be added in M5.

---

## Before you start: is this a security risk?

These steps turn on **Wireless debugging**. While it is on, a paired computer or app on your
device can install apps, read the screen and tap buttons. droidforge needs that so the coding
agent can test the apps it builds.

- Only turn on Wireless debugging on a **Wi-Fi network you trust**, such as your home network.
  Don't use it on public Wi-Fi.
- **Turn it off when you're done developing.** (Developer options → Wireless debugging → off.)
- If you let a coding agent run on its own (for example Claude Code's auto mode), it can
  control your device through ADB. Keep an eye on what it does.

---

## Step 1: Install Termux from GitHub

Termux is a terminal app. Everything else runs inside it.

1. On the device, open this page in the browser:
   <https://github.com/termux/termux-app/releases/tag/v0.118.3>
2. Download **`termux-app_v0.118.3+github-debug_arm64-v8a.apk`** and open it to install.
3. If Android blocks the install:
   - Allow your browser to "install unknown apps" when asked.
   - On Samsung, you may also need to turn off **Auto Blocker**:
     Settings → Security and privacy → Auto Blocker → off. You can turn it back on after Termux
     is installed.

**Why GitHub and not the Play Store?** The Play Store version of Termux is old and no longer
updated. Termux add-ons, like Termux:API, must come from the same place as Termux itself.

## Step 2: Turn on Developer options

1. Settings → About tablet (or About phone) → **Software information**.
2. Tap **Build number** 7 times. Enter your PIN if asked.
3. You'll see "Developer mode has been turned on". A new **Developer options** menu now
   appears at the bottom of Settings.

## Step 3: Stop Android from killing long builds

Android 12 and newer close background processes when an app starts "too many" of them. This is
called the *phantom process killer*. A Gradle build starts a lot of them, so builds can die
partway through for no clear reason.

1. Settings → Developer options.
2. Turn on **Disable child process restrictions**.

If your device doesn't have this switch, `setup.sh` can apply the same fix through ADB
after Step 5:
`adb shell "settings put global settings_enable_monitor_phantom_procs false"`.

## Step 4: Let Termux run in the background

1. Settings → Apps → **Termux** → Battery.
2. Choose **Unrestricted**.

Without this, Android can pause Termux, and your build, when the screen turns off or you
switch apps.

## Step 5: Turn on Wireless debugging and pair

ADB (Android Debug Bridge) is the tool that installs apps, takes screenshots and taps buttons.
Wireless debugging lets ADB inside Termux talk to the device it runs on.

1. Connect to **Wi-Fi**. Wireless debugging only works on Wi-Fi. It doesn't need internet
   access, only the Wi-Fi connection.
2. Settings → Developer options → **Wireless debugging** → on. Choose **"Always allow on this
   network"** if asked.
3. Pairing (only once). Use split screen so you can see Termux and Settings at the same time:
   - In Settings, tap **Wireless debugging** (the words, not the switch) → **Pair device with
     pairing code**. A 6-digit code and an address like `192.168.1.5:41234` appear. The
     number after the colon is the **pairing port**.
   - In Termux, `setup.sh` will try to find the port for you and ask only for the 6-digit code.
     To do it by hand:
     ```sh
     adb pair localhost:<PAIRING_PORT>     # then type the 6-digit code
     ```
4. Connect. The main Wireless debugging screen shows **IP address & Port**. That port is the
   **connect port**. It is different from the pairing port.
   ```sh
   adb connect localhost:<CONNECT_PORT>
   adb devices          # should show:  localhost:NNNNN   device
   ```

**The connect port changes** after a reboot or when you switch Wireless debugging off and on.
You don't need to pair again, only to connect again. droidforge's tools will try to
reconnect for you automatically (TODO(verify-on-device): automatic port discovery via mDNS).

---

## Other phones and tablets

droidforge should work on any **64-bit ARM device with Android 11 or newer**. Android 11 is
the first version with Wireless debugging. The steps are the same everywhere, but the menus
are in different places, and some brands add extra switches. If a menu below doesn't match,
use the search box in Settings.

> Only the Samsung Galaxy Tab S9 has been tested so far. The notes for other brands come
> from their usual menu layouts, not from tests. If you try droidforge on another device, please
> share `bash scripts/termux-setup.sh report` so we can fix this list.

**What your device needs**

- Android 11 or newer, 64-bit ARM (almost every phone and tablet from the last ~6 years).
- About 6 GB of free storage.
- 6 GB of RAM or more is recommended. With 4 GB, builds are slow and may fail.

**Google Pixel and phones close to stock Android (Motorola, Nothing, Nokia, …)**
- Build number: Settings → About phone → Build number.
- Developer options: Settings → System → Developer options.
- Termux battery: Settings → Apps → Termux → App battery usage → Unrestricted.

**Samsung Galaxy**
- These are the menus described in the steps above.
- If installing Termux is blocked, turn off Auto Blocker (Settings → Security and privacy).

**Xiaomi, Redmi, POCO (HyperOS / MIUI)**
- Build number: Settings → About phone → tap **OS version** (or **MIUI version**) 7 times.
- Developer options: Settings → Additional settings → Developer options.
- Also turn on **Install via USB**. Without it, ADB can't install apps.
- Also turn on **USB debugging (Security settings)**. Without it, the agent can't tap or type
  on the screen. Xiaomi may ask you to sign in to a Mi account first.
- Termux battery: Settings → Apps → Manage apps → Termux → Battery saver → **No restrictions**.
  Also turn on **Autostart** for Termux on the same screen.

**OnePlus, OPPO, realme (OxygenOS / ColorOS)**
- Build number: Settings → About device → Version → Build number.
- Developer options: Settings → System settings (or Additional settings) → Developer options.
- Termux battery: App info → Battery usage → allow **background activity**.
- If ADB can't install apps or tap, look for **Disable permission monitoring** in Developer
  options and turn it on.

**Android 11 and 12**
- Android 11 doesn't kill long builds, so step 3 isn't needed.
- Android 12 has no "Disable child process restrictions" switch. `setup.sh` offers to fix the
  same problem through ADB instead.

**Not supported**
- Android 10 and older (no Wireless debugging), 32-bit devices, and x86 Chromebooks.
- Devices with **16 KB memory pages** (some new Android 15+ devices) are untested.
  `setup.sh` warns if yours is one.

---

## Done

The rest is automatic: `setup.sh` installs Debian, Java, the Android SDK and (optionally)
Claude Code. When you stop developing, turn off **Wireless debugging**.
