# Security

## Reporting a problem

Please **don't open a public issue** for security problems. Use GitHub's private reporting
instead: on the repository page, open the **Security** tab and choose **Report a
vulnerability**. We'll reply as soon as we can.

## What droidforge does that matters for security

droidforge turns on a powerful, intentional capability. Knowing it helps you judge what counts
as a vulnerability.

- **Wireless debugging (ADB)** lets the device control itself: install apps, read the screen,
  tap and type. droidforge pairs Termux with it once, and copies the same ADB key into Debian
  so the dev kit can use it. **The key never leaves the device.**
- **The coding agent** runs in Debian and can use the dev kit. The dev kit only acts on the
  current project's own app: no "run any adb command" tool, and no taps or typing into other
  apps. It refuses to uninstall Termux. An agent that is allowed to run shell commands can
  still call `adb` directly. That's the user's permission choice, not a droidforge bug.
- **Downloads** come only from official sources (Termux, Debian, Google, Gradle, PyPI,
  Anthropic). Checksums are verified where they're published (see
  [scripts/versions.env](scripts/versions.env)).
- **The Android SDK license** is always shown to the user, never accepted for them.

## Examples of what we'd treat as vulnerabilities

- A way for the dev kit to act on another app, or to run arbitrary device commands, through
  its tools.
- ADB keys, pairing codes or other secrets written somewhere they shouldn't be, logged, or
  sent off the device.
- A download that skips checksum verification, or that can be redirected to an unofficial
  source.
- `termux-setup.sh report` leaking data it says it removes (IP addresses, device IDs).

## Advice for users

- Only turn on Wireless debugging on Wi-Fi you trust, and turn it off when you're not developing.
- If you let an agent run on its own (for example Claude Code's auto mode), it can control
  your device through ADB. Keep an eye on what it does.
- Anyone with your unlocked device can use the paired ADB connection. To revoke it, go to
  Settings → Developer options → **Revoke USB debugging authorizations**, or remove the
  entries under Wireless debugging → Paired devices.
