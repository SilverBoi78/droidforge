#!/usr/bin/env bash
# droidforge setup. Run it in the Termux app:
#
#   bash setup.sh
#
# It's safe to run again at any time: finished steps are checked and skipped.
# Before you start, read docs/manual-steps.md (phone settings you change by hand).
set -euo pipefail

DF_ROOT_SETUP="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=scripts/termux-setup.sh
. "$DF_ROOT_SETUP/scripts/termux-setup.sh"

trap 'printf "\n"; warn "Stopped. Run bash setup.sh again any time; it continues where it left off."; exit 130' INT

SAMPLE_APK_IN_DEBIAN="root/droidforge-hello/app/build/outputs/apk/debug/app-debug.apk"

run_debian_provision() {
  tx_copy_into_debian
  info "Copied droidforge's Debian scripts and templates to /opt/droidforge inside Debian."
  in_debian bash /opt/droidforge/scripts/debian-provision.sh ||
    die "Setting up Debian didn't finish." \
      "Read the message above, fix what it says, then run bash setup.sh again." \
      "Steps that already worked are skipped next time."
}

install_claude_code() {
  step "Claude Code (optional)"
  local p
  for p in root/.local/bin/claude usr/local/bin/claude usr/bin/claude; do
    # -L too: the installer creates a symlink whose target only resolves inside Debian.
    if [[ -L $DEBIAN_ROOTFS/$p || -e $DEBIAN_ROOTFS/$p ]]; then
      ok "Already installed"
      return 0
    fi
  done
  say "Claude Code is the coding agent. It's installed inside Debian with Anthropic's"
  say "official installer ($CLAUDE_INSTALL_URL). You'll log in yourself the first time you run it."
  if ! ask_yes_no "Install Claude Code now?" y; then
    info "Skipped. To install it later, run inside Debian: curl -fsSL $CLAUDE_INSTALL_URL | bash"
    return 0
  fi
  in_debian bash -c "curl -fsSL '$CLAUDE_INSTALL_URL' | bash" ||
    die "Installing Claude Code failed." \
      "Check your internet connection, then run bash setup.sh again." \
      "Or install it by hand inside Debian: curl -fsSL $CLAUDE_INSTALL_URL | bash"
  ok "Installed"
}

try_sample_app() {
  step "Test: build and open a sample app (optional)"
  if state_has sample_app_ok; then
    ok "Worked before; skipping"
    return 0
  fi
  say "This builds a tiny 'Hello' app and opens it on this device, to prove everything works."
  say "The first build downloads a few hundred MB and can take 5–10 minutes."
  if ! ask_yes_no "Build and open the sample app now?" y; then
    info "Skipped. You can run bash setup.sh again later to try it."
    return 0
  fi
  in_debian bash /opt/droidforge/scripts/debian-provision.sh --build-sample ||
    die "The sample app didn't build." "Read the error above, then run bash setup.sh again."

  local apk="$DEBIAN_ROOTFS/$SAMPLE_APK_IN_DEBIAN"
  [[ -f $apk ]] || die "Can't find the built app at $apk." "Please report this."
  adb_auto_connect || die "ADB isn't connected anymore." "Run: bash scripts/termux-setup.sh adb, then bash setup.sh"
  adbs install -r "$apk" >/dev/null ||
    die "Installing the sample app failed." "Check that Wireless debugging is still on, then run bash setup.sh again."
  adbs shell am start -n com.example.hello/.MainActivity >/dev/null ||
    die "The app installed but didn't open." "Look for 'Hello' in your app drawer."
  ok "The 'Hello' app should be open on your screen now."
  state_set sample_app_ok
}

print_summary() {
  part "All done"
  say "Set up: Termux + ADB, Debian, Java, aapt2 (ARM), Android SDK, Gradle settings."
  say ""
  say "Next steps:"
  say "  1. Open Debian:           proot-distro login debian"
  say "  2. Start a project:       cp -r /opt/droidforge/templates/hello-java ~/my-app && cd ~/my-app"
  say "  3. Start the agent:       claude"
  say "  4. Build an app:          ./gradlew assembleDebug"
  say ""
  say "For now, install and open apps from Termux with adb (the agent's own install,"
  say "screenshot and tap tools come in a later droidforge version):"
  say "  adb -s $ADB_SERIAL install -r $DEBIAN_ROOTFS/root/my-app/app/build/outputs/apk/debug/app-debug.apk"
  say ""
  say "After a reboot, reconnect ADB with:  bash scripts/termux-setup.sh adb"
  say "Turn off Wireless debugging when you're not developing."
}

main() {
  case "${1:-}" in
    "") ;;
    -h | --help)
      sed -n '2,7p' "${BASH_SOURCE[0]}" | sed 's/^# \{0,1\}//'
      exit 0
      ;;
    *)
      echo "Unknown option: $1  (try: bash setup.sh --help)" >&2
      exit 2
      ;;
  esac

  printf '%sdroidforge setup%s: build Android apps on this device.\n' "$_B" "$_N"
  printf 'Safe to run again any time. Log: %s\n' "$DROIDFORGE_LOG"

  part "Part 1 of 3: Termux and phone settings"
  tx_check_environment
  tx_install_packages
  tx_setup_adb
  tx_check_phantom_procs
  tx_check_battery
  tx_install_debian

  part "Part 2 of 3: Debian (Java, Android SDK, Gradle)"
  run_debian_provision

  part "Part 3 of 3: Extras"
  install_claude_code
  try_sample_app

  print_summary
}

main "$@"
