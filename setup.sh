#!/usr/bin/env bash
# droidforge setup. Run it in the Termux app:
#
#   bash setup.sh
#
# It's safe to run again at any time: finished steps are checked and skipped.
# Before you start, read docs/manual-steps.md (phone settings you change by hand).

DF_ROOT_SETUP="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=scripts/termux-setup.sh
. "$DF_ROOT_SETUP/scripts/termux-setup.sh"

SAMPLE_APK_IN_DEBIAN="root/droidforge-hello/app/build/outputs/apk/debug/app-debug.apk"

run_debian_provision() {
  tx_copy_into_debian
  info "Copied droidforge's scripts, templates and dev kit to /opt/droidforge inside Debian."
  tx_share_adb_keys_with_debian
  tx_share_port_with_debian
  in_debian bash /opt/droidforge/scripts/debian-provision.sh ||
    die "Setting up Debian didn't finish." \
      "Read the message above, fix what it says, then run bash setup.sh again." \
      "Steps that already worked are skipped next time."
}

# Print where Claude Code is inside Debian (e.g. /root/.local/bin/claude), or return 1.
claude_in_debian() {
  local p
  for p in root/.local/bin/claude usr/local/bin/claude usr/bin/claude; do
    # -L too: the installer creates a symlink whose target only resolves inside Debian.
    if [[ -L $DEBIAN_ROOTFS/$p || -e $DEBIAN_ROOTFS/$p ]]; then
      printf '/%s\n' "$p"
      return 0
    fi
  done
  return 1
}

install_claude_code() {
  step "Claude Code (optional)"
  if claude_in_debian >/dev/null; then
    ok "Already installed"
    return 0
  fi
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

# Tell Claude Code about the dev kit, for every project (user scope).
# TODO(verify-on-device): `claude mcp add` before the user has logged in.
register_devkit() {
  step "Connecting the dev kit to Claude Code"
  local claude
  if ! claude=$(claude_in_debian); then
    info "Claude Code isn't installed, so there's nothing to connect. Other agents can use the"
    info "dev kit as an MCP server: the command is /root/.local/bin/droidforge-devkit (inside Debian)."
    return 0
  fi
  if in_debian "$claude" mcp get droidforge >/dev/null 2>&1; then
    ok "Already connected"
    return 0
  fi
  if in_debian "$claude" mcp add --scope user droidforge -- /root/.local/bin/droidforge-devkit >/dev/null; then
    ok "Claude Code can now use droidforge's build, install, launch, screenshot and logs tools"
  else
    warn "Couldn't connect it automatically. Inside Debian, run:"
    say "  claude mcp add --scope user droidforge -- /root/.local/bin/droidforge-devkit"
  fi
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
  say "Set up: Termux + ADB, Debian, Java, aapt2 (ARM), Android SDK, Gradle settings, dev kit."
  say ""
  say "Next steps:"
  say "  1. Open Debian:       proot-distro login debian"
  say "  2. Start a project:   cp -r /opt/droidforge/templates/hello-java ~/my-app && cd ~/my-app"
  if claude_in_debian >/dev/null; then
    say "  3. Start the agent:   claude"
    say "     Then ask for what you want, e.g. \"turn this into a tip calculator and run it\"."
    say "     It builds, installs, opens and screenshots the app with droidforge's tools."
  else
    say "  3. Build it:          ./gradlew assembleDebug"
    say "     Install and open:  droidforge-devkit install && droidforge-devkit launch"
  fi
  say ""
  say "After a reboot: turn on Wireless debugging, then run this in Termux:"
  say "  bash $DF_ROOT/scripts/termux-setup.sh adb"
  say "Check the dev kit any time:"
  say "  in Debian:  droidforge-devkit check"
  say "  in Termux:  proot-distro login debian -- /root/.local/bin/droidforge-devkit check"
  say ""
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

  part "Part 2 of 3: Debian (Java, Android SDK, Gradle, dev kit)"
  run_debian_provision

  part "Part 3 of 3: Extras"
  install_claude_code
  register_devkit
  try_sample_app

  print_summary
}

if [[ ${BASH_SOURCE[0]} == "$0" ]]; then
  set -euo pipefail
  trap 'printf "\n"; warn "Stopped. Run bash setup.sh again any time; it continues where it left off."; exit 130' INT
  main "$@"
fi
