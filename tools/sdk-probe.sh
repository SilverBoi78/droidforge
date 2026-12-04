#!/usr/bin/env bash
# droidforge SDK probe: do the newest Android SDK, Gradle, Kotlin and Compose work here?
# Run it in Termux, inside the droidforge folder, before raising scripts/versions.env:
#
#   bash tools/sdk-probe.sh            # newest versions + droidforge's pins (can take an hour)
#   bash tools/sdk-probe.sh --help     # options, e.g. --stacks latest --apps compose
#
# It builds small throwaway apps inside Debian and opens them on this device. It changes
# nothing in your setup. The result is saved to ~/droidforge-sdk-probe.txt (in Termux).

DF_TOOLS="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=scripts/termux-setup.sh
. "$DF_TOOLS/../scripts/termux-setup.sh"

PROBE_DIR_IN_DEBIAN="root/.cache/droidforge-probe"

probe_main() {
  if [[ ${1:-} == -h || ${1:-} == --help ]]; then
    sed -n '2,9p' "${BASH_SOURCE[0]}" | sed 's/^# \{0,1\}//'
    echo
    echo "Options (passed to tools/sdk_probe.py inside Debian):"
    echo "  --stacks latest,current,agp8   --aapt2 termux,debian   --apps java,compose"
    echo "  --no-device (only build)   --timeout MINUTES   --dry-run"
    return 0
  fi
  [[ ${PREFIX:-} == */com.termux/* ]] || die "Run this in Termux: bash tools/sdk-probe.sh"
  DEBIAN_ROOTFS=$(find_debian_rootfs) || die "Debian isn't installed." "Run: bash setup.sh"

  part "droidforge SDK probe"
  say "Builds small test apps with the newest Android SDK, build tools, Kotlin and Compose,"
  say "and with droidforge's current versions, then opens them on this device."
  say "New versions download 1–2 GB and can take an hour. Your setup isn't changed."

  step "Termux's aapt2 (the ARM aapt2 builds use)"
  if have aapt2; then
    ok "Installed: $(aapt2 version 2>&1 | head -n1)"
  elif ask_yes_no "Termux's aapt2 isn't installed. Install it now (setup.sh does too)?" y; then
    pkg install -y aapt2 || die "Installing aapt2 failed." "Check your internet connection and try again."
  else
    die "The probe needs Termux's aapt2." "Run: pkg install aapt2"
  fi

  step "ADB (to open the test apps)"
  if adb_auto_connect; then
    ok "Connected ($ADB_SERIAL)"
    tx_share_port_with_debian >/dev/null
  else
    warn "ADB isn't connected, so the apps will only be built, not opened."
    say "To include that: turn on Wireless debugging, run bash scripts/termux-setup.sh adb, then this again."
    set -- --no-device "$@"
  fi

  local dir="$DEBIAN_ROOTFS/$PROBE_DIR_IN_DEBIAN"
  rm -rf "$dir"
  mkdir -p "$dir/tools" "$dir/scripts" "$dir/templates/hello-java/gradle/wrapper" || die "Couldn't write into Debian."
  cp "$DF_TOOLS/latest_versions.py" "$DF_TOOLS/sdk_probe.py" "$dir/tools/"
  cp "$DF_ROOT/scripts/versions.env" "$dir/scripts/"
  cp "$DF_ROOT/templates/hello-java/gradlew" "$dir/templates/hello-java/"
  cp "$DF_ROOT/templates/hello-java/gradle/wrapper/gradle-wrapper.jar" "$dir/templates/hello-java/gradle/wrapper/"

  step "Running the probe inside Debian"
  have termux-wake-lock && termux-wake-lock  # keep running with the screen off
  local status=0
  in_debian python3 "/$PROBE_DIR_IN_DEBIAN/tools/sdk_probe.py" "$@" || status=$?
  have termux-wake-unlock && termux-wake-unlock

  if [[ -f $DEBIAN_ROOTFS/root/droidforge-sdk-probe.txt ]]; then
    cp "$DEBIAN_ROOTFS/root/droidforge-sdk-probe.txt" "$HOME/droidforge-sdk-probe.txt"
    ok "Result saved to ~/droidforge-sdk-probe.txt"
    if [[ -d $HOME/storage/downloads ]]; then
      cp "$HOME/droidforge-sdk-probe.txt" "$HOME/storage/downloads/" &&
        ok "Also copied to your Downloads folder, to share it from there."
    else
      say "To also get it in your Downloads folder: run termux-setup-storage once (tap Allow),"
      say "then: cp ~/droidforge-sdk-probe.txt ~/storage/downloads/"
    fi
  fi
  return "$status"
}

if [[ ${BASH_SOURCE[0]} == "$0" ]]; then
  set -uo pipefail
  probe_main "$@"
fi
