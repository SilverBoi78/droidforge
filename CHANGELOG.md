# Changelog

All notable changes to droidforge are listed here.

## Unreleased

### Added
- M3: the dev kit (`devkit/`), an MCP server with `device_status`, `build`, `install`, `launch`,
  `screenshot` and `logs`, also usable as a command (`droidforge-devkit`). `setup.sh` installs
  it in Debian, gives it ADB access, and registers it with Claude Code.
- M2.5: Android 11 support, warnings for 16 KB page-size devices and low RAM, per-brand notes
  in `docs/manual-steps.md`, and `bash scripts/termux-setup.sh report` for sharing results.

### Fixed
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
