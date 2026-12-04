#!/usr/bin/env bash
# droidforge: the Termux side of setup.
#
# Normally you don't run this directly; `bash setup.sh` uses it. You can run one
# part on its own:
#   bash scripts/termux-setup.sh adb      # reconnect ADB (e.g. after a reboot)
#   bash scripts/termux-setup.sh report   # info to share when asking for help
#   bash scripts/termux-setup.sh help
#
# Things marked TODO(verify-on-device) have not been tested on a real device yet.

DF_SCRIPTS="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
DF_ROOT="$(dirname "$DF_SCRIPTS")"
# shellcheck source=scripts/versions.env
. "$DF_SCRIPTS/versions.env"
# shellcheck source=scripts/lib.sh
. "$DF_SCRIPTS/lib.sh"

DEBIAN_ROOTFS=""   # set by tx_install_debian
ADB_SERIAL=""      # set by adb_auto_connect, e.g. localhost:37865
_SLEEP="${DF_SLEEP:-1}"

# ---------------------------------------------------------------------------
# 1. Is this Termux on a suitable device?
# ---------------------------------------------------------------------------
tx_check_environment() {
  step "Checking this device"
  if [[ ${PREFIX:-} != */com.termux/* ]] || ! have pkg; then
    die "This doesn't look like Termux." \
      "Open the Termux app and run: bash setup.sh" \
      "If you're inside Debian, type 'exit' first to get back to Termux."
  fi

  local arch
  arch=$(uname -m)
  if [[ $arch == "$REQUIRED_ARCH" ]]; then
    ok "64-bit ARM processor ($arch)"
  else
    warn "This device reports '$arch'. droidforge is made for $REQUIRED_ARCH and may not work here."
    ask_yes_no "Continue anyway?" n || exit 1
  fi

  local sdk release
  sdk=$(getprop ro.build.version.sdk 2>/dev/null || true)
  release=$(getprop ro.build.version.release 2>/dev/null || true)
  if [[ $sdk =~ ^[0-9]+$ ]] && ((sdk < MIN_ANDROID_SDK_INT)); then
    warn "Android $release is older than Android 11, which is the first version with Wireless debugging."
    say "droidforge can't install or test apps on this device without a computer."
    ask_yes_no "Continue anyway?" n || exit 1
  else
    ok "Android ${release:-unknown}"
  fi

  # TODO(verify-on-device): Termux exports TERMUX_VERSION and TERMUX_APK_RELEASE.
  case "${TERMUX_APK_RELEASE:-}" in
    GITHUB) ok "Termux ${TERMUX_VERSION:-} from GitHub" ;;
    F_DROID) ok "Termux ${TERMUX_VERSION:-} from F-Droid (fine; add-ons must also come from F-Droid)" ;;
    GOOGLE_PLAY_STORE)
      warn "This Termux came from the Play Store. droidforge is tested with the GitHub version."
      say "Get it here: $TERMUX_APK_URL"
      ask_yes_no "Continue anyway?" n || exit 1
      ;;
    *) info "Couldn't tell where Termux was installed from (GitHub is recommended)." ;;
  esac

  # Some new devices use 16 KB memory pages. Termux and proot are mostly tested on 4 KB pages.
  local page
  page=$(getconf PAGESIZE 2>/dev/null || true)
  if [[ $page == 16384 ]]; then
    warn "This device uses 16 KB memory pages. droidforge hasn't been tested on such devices yet."
    say "Please share your results (bash scripts/termux-setup.sh report) so we can fix problems."
  fi

  local mem_kb
  mem_kb=$(awk '/^MemTotal:/ { print $2 }' /proc/meminfo 2>/dev/null || true)
  if [[ $mem_kb =~ ^[0-9]+$ ]]; then
    # Phones sold as "6 GB" report a bit less, so warn below 5 GB.
    if ((mem_kb < 5 * 1024 * 1024)); then
      warn "This device has about $(((mem_kb + 524288) / 1048576)) GB of RAM. Gradle builds need a lot;"
      say "they may be slow or fail. Close other apps while building."
    else
      ok "About $(((mem_kb + 524288) / 1048576)) GB of RAM"
    fi
  fi

  local free_kb
  free_kb=$(df -Pk "$HOME" 2>/dev/null | awk 'NR == 2 { print $4 }')
  if [[ $free_kb =~ ^[0-9]+$ ]]; then
    if ((free_kb < 6 * 1024 * 1024)); then
      warn "Only $((free_kb / 1024 / 1024)) GB free. Setup needs about 6 GB (Debian, Java, Android SDK, Gradle)."
      ask_yes_no "Continue anyway?" n || exit 1
    else
      ok "$((free_kb / 1024 / 1024)) GB of free storage"
    fi
  fi
}

# ---------------------------------------------------------------------------
# 2. Termux packages
# ---------------------------------------------------------------------------
tx_install_packages() {
  step "Termux packages ($TERMUX_PACKAGES)"
  local -a want missing=()
  local p
  read -r -a want <<<"$TERMUX_PACKAGES"
  for p in "${want[@]}"; do pkg_installed "$p" || missing+=("$p"); done
  if ((${#missing[@]} == 0)); then
    ok "Already installed"
    return 0
  fi

  info "Updating Termux and installing: ${missing[*]}. This can take a few minutes."
  # Keep existing config files instead of stopping to ask.
  # TODO(verify-on-device): pkg passes these -o options through to apt.
  local -a keep_conf=(-o Dpkg::Options::=--force-confdef -o Dpkg::Options::=--force-confold)
  pkg upgrade -y "${keep_conf[@]}" ||
    die "Updating Termux packages failed." \
      "Check your internet connection, then run setup.sh again." \
      "If it keeps failing, run 'termux-change-repo', pick another mirror, and try again."
  pkg install -y "${keep_conf[@]}" "${missing[@]}" ||
    die "Installing ${missing[*]} failed." "Check your internet connection, then run setup.sh again."
  ok "Installed ${missing[*]}"
}

# ---------------------------------------------------------------------------
# 3. ADB over Wireless debugging
# ---------------------------------------------------------------------------
adbs() { adb -s "$ADB_SERIAL" "$@"; }

# adb_state SERIAL  — prints device / offline / unauthorized / nothing
adb_state() { adb devices 2>/dev/null | awk -v s="$1" 'NR > 1 && $1 == s { print $2; exit }'; }

# adb_discover_ports SERVICE  — ports advertised over mDNS (may list other devices on the Wi-Fi too).
# TODO(verify-on-device): does `adb mdns services` work from Termux?
adb_discover_ports() { { adb mdns services 2>/dev/null || true; } | mdns_ports "$1"; }

# Use a device that's already connected. Prefers the one we used last time.
adb_find_connected() {
  local list saved
  list=$(adb devices 2>/dev/null | awk 'NR > 1 && $2 == "device" { print $1 }') || true
  [[ -n $list ]] || return 1
  saved=$(state_get adb_serial)
  if [[ -n $saved ]] && grep -qxF "$saved" <<<"$list"; then
    ADB_SERIAL=$saved
  elif grep -qE '^(localhost|127\.0\.0\.1):' <<<"$list"; then
    ADB_SERIAL=$(grep -m1 -E '^(localhost|127\.0\.0\.1):' <<<"$list")
  else
    ADB_SERIAL=$(head -n1 <<<"$list")
  fi
  state_set adb_serial "$ADB_SERIAL"
}

# adb_try_connect_port PORT
adb_try_connect_port() {
  local serial="localhost:$1" out
  out=$(adb connect "$serial" 2>&1 || true)
  _log "adb connect $serial: $out"
  for _ in 1 2 3; do
    if [[ $(adb_state "$serial") == device ]]; then
      ADB_SERIAL=$serial
      state_set adb_serial "$serial"
      state_set adb_connect_port "$1"
      return 0
    fi
    sleep "$_SLEEP"
  done
  return 1
}

# Connect without asking the user anything. Returns 1 if that wasn't possible.
adb_auto_connect() {
  local p stale
  adb start-server >/dev/null 2>&1 || true
  adb_find_connected && return 0

  # Old entries (e.g. last boot's port) show up as "offline" and confuse adb. Drop them.
  for stale in $(adb devices 2>/dev/null | awk 'NR > 1 && $2 == "offline" { print $1 }'); do
    adb disconnect "$stale" >/dev/null 2>&1 || true
  done

  p=$(state_get adb_connect_port)
  if [[ -n $p ]] && adb_try_connect_port "$p"; then return 0; fi
  for p in $(adb_discover_ports _adb-tls-connect._tcp); do
    adb_try_connect_port "$p" && return 0
  done
  return 1
}

# Pair Termux's adb with this device (needed once). Returns 1 if pairing failed.
adb_pair() {
  local port="" code out
  say "Pairing is needed once. Put Settings and Termux side by side (split screen), then:"
  say "  1. Settings → Developer options → Wireless debugging (tap the words, not the switch)."
  say "  2. Tap 'Pair device with pairing code'. Leave that window open."
  pause_for_user "Press Enter when you can see the 6-digit code."

  info "Looking for the pairing port..."
  for _ in 1 2 3 4 5; do
    port=$(adb_discover_ports _adb-tls-pairing._tcp | head -n1)
    [[ -n $port ]] && break
    sleep "$_SLEEP"
  done
  if [[ -n $port ]]; then
    ok "Found the pairing port ($port)"
  else
    say "Couldn't find it automatically. Under the code there's an address like 192.168.1.5:41234."
    ask_value port "Type the number after the colon (the pairing port):" '^[0-9]{2,5}$' \
      "Type only the number after the colon, e.g. 41234."
  fi
  ask_value code "Type the 6-digit pairing code:" '^[0-9]{6}$' "The code has exactly 6 digits."

  out=$(adb pair "localhost:$port" "$code" 2>&1 || true)
  _log "adb pair localhost:$port: $out"
  if grep -qi 'successfully paired' <<<"$out"; then
    ok "Paired"
    state_set adb_paired
    return 0
  fi
  warn "Pairing didn't work: $out"
  return 1
}

tx_setup_adb() {
  step "Connecting ADB (Wireless debugging)"
  have adb || die "adb isn't installed." "Run: bash setup.sh"
  if adb_auto_connect; then
    ok "Connected ($ADB_SERIAL)"
    tx_share_port_with_debian
    return 0
  fi

  say "ADB lets droidforge install apps, take screenshots and tap buttons on this device."
  say "It needs Wi-Fi and Wireless debugging (see docs/manual-steps.md, steps 2 and 5):"
  say "  • Connect to a Wi-Fi network you trust. (No internet needed, only Wi-Fi.)"
  say "  • Settings → Developer options → Wireless debugging → ON."
  pause_for_user "Press Enter when Wireless debugging is on."

  local port
  for _ in 1 2 3; do
    if adb_auto_connect; then break; fi

    if ! state_has adb_paired; then
      if ask_yes_no "Have you already paired Termux with Wireless debugging on this device?" n; then
        state_set adb_paired
      else
        adb_pair || continue
        if adb_auto_connect; then break; fi
      fi
    fi

    say "On the Wireless debugging screen, look at 'IP address & Port' (e.g. 192.168.1.5:37865)."
    say "This port is different from the pairing port, and it changes after a reboot."
    ask_value port "Type the number after the colon:" '^[0-9]{2,5}$' "Type only the number, e.g. 37865."
    if adb_try_connect_port "$port"; then break; fi

    warn "Couldn't connect on port $port."
    if ask_yes_no "Pair again? (Say yes if you never paired, or if you removed paired devices.)" n; then
      state_rm adb_paired
    fi
  done

  [[ -n $ADB_SERIAL && $(adb_state "$ADB_SERIAL") == device ]] ||
    die "ADB couldn't connect." \
      "Check that Wi-Fi and Wireless debugging are on, then run: bash scripts/termux-setup.sh adb" \
      "See docs/manual-steps.md, step 5."
  ok "Connected ($ADB_SERIAL)"
  tx_share_port_with_debian
}

# Tell the dev kit in Debian which port works right now. It reads this file when it
# needs to reconnect, because it can't always find the port on its own.
tx_share_port_with_debian() {
  local rootfs dir port="${ADB_SERIAL##*:}"
  [[ $ADB_SERIAL =~ ^(localhost|127\.0\.0\.1):[0-9]+$ ]] || return 0
  rootfs=$(find_debian_rootfs) || return 0
  dir="$rootfs/root/.local/state/droidforge"
  if mkdir -p "$dir" && printf '%s\n' "$port" >"$dir/adb_connect_port"; then
    info "Told the dev kit in Debian about port $port."
  fi
}

# The dev kit in Debian uses its own adb. Giving it the same key that Termux paired with
# means Debian is already trusted, with no second pairing. The key never leaves this device.
tx_share_adb_keys_with_debian() {
  local src="$HOME/.android" dst="${DEBIAN_ROOTFS:?}/root/.android" f
  if [[ ! -f $src/adbkey || ! -f $src/adbkey.pub ]]; then
    warn "Termux has no ADB key yet, so the dev kit can't use ADB. Pair ADB, then run setup.sh again."
    return 0
  fi
  mkdir -p "$dst"
  for f in adbkey adbkey.pub; do
    if [[ -f $dst/$f && $(sha256sum <"$src/$f") == $(sha256sum <"$dst/$f") ]]; then
      continue
    fi
    [[ -f $dst/$f ]] && mv "$dst/$f" "$dst/$f.droidforge-backup-$(date +%Y%m%d-%H%M%S)"
    cp "$src/$f" "$dst/$f"
  done
  chmod 600 "$dst/adbkey"
}

# adb_get CMD...  — run `adb shell CMD` and print the output without \r.
adb_get() { { adbs shell "$@" 2>/dev/null || true; } | tr -d '\r'; }

# ---------------------------------------------------------------------------
# 4. Phone settings we can check through ADB
# ---------------------------------------------------------------------------
tx_check_phantom_procs() {
  step "Stopping Android from killing long builds"
  local val sdk
  sdk=$(getprop ro.build.version.sdk 2>/dev/null || echo 0)
  [[ $sdk =~ ^[0-9]+$ ]] || sdk=0
  if ((sdk == 30)); then
    ok "Android 11 doesn't have this limit"
    return 0
  fi
  if ((sdk == 31)); then
    tx_phantom_android12
    return 0
  fi

  val=$(adb_get settings get global settings_enable_monitor_phantom_procs)
  if [[ $val == false ]]; then
    ok "Child process restrictions are off"
    return 0
  fi

  say "Android 12+ stops apps that start many background processes. Gradle builds do that,"
  say "so builds can die halfway. Fix (docs/manual-steps.md, step 3):"
  say "  Settings → Developer options → 'Disable child process restrictions' → ON."
  pause_for_user "Press Enter when done (or if you can't find that switch)."
  # TODO(verify-on-device): does the Developer options switch set this same value?
  val=$(adb_get settings get global settings_enable_monitor_phantom_procs)
  if [[ $val == false ]]; then
    ok "Child process restrictions are off"
    return 0
  fi

  if ask_yes_no "The setting isn't applied yet. Apply the same fix through ADB now?" y; then
    adbs shell settings put global settings_enable_monitor_phantom_procs false >/dev/null 2>&1 || true
    val=$(adb_get settings get global settings_enable_monitor_phantom_procs)
    if [[ $val == false ]]; then ok "Child process restrictions are off"; return 0; fi
  fi
  warn "Not fixed. Long builds may get killed. You can run setup.sh again later to retry."
}

# Android 12 (API 31) has no switch and no setting; the limit is a device_config value.
# TODO(verify-on-device): untested, no Android 12 device available yet.
tx_phantom_android12() {
  local val
  val=$(adb_get device_config get activity_manager max_phantom_processes)
  if [[ $val == 2147483647 ]]; then
    ok "The process limit is already raised"
    return 0
  fi
  say "Android 12 stops apps that start more than 32 background processes. Gradle builds do"
  say "that, so builds can die halfway. Android 12 has no switch for this, but ADB can raise the limit."
  if ask_yes_no "Raise the limit through ADB now?" y; then
    adbs shell device_config set_sync_disabled_for_tests persistent >/dev/null 2>&1 || true
    adbs shell device_config put activity_manager max_phantom_processes 2147483647 >/dev/null 2>&1 || true
    val=$(adb_get device_config get activity_manager max_phantom_processes)
    if [[ $val == 2147483647 ]]; then ok "Limit raised"; return 0; fi
  fi
  warn "Not fixed. Long builds may get killed. You can run setup.sh again later to retry."
}

# Is Termux on the battery-optimization allow list ("Unrestricted")?
# (Captured first: `grep -q` closing the pipe early would fail it under pipefail.)
termux_unrestricted() {
  local list
  list=$(adb_get dumpsys deviceidle whitelist)
  grep -q ',com\.termux,' <<<"$list"
}

tx_check_battery() {
  step "Letting Termux run in the background"
  # TODO(verify-on-device): "Unrestricted" battery shows up in the deviceidle whitelist.
  if termux_unrestricted; then
    ok "Termux has unrestricted battery use"
    return 0
  fi
  if state_has battery_confirmed; then
    ok "You set this earlier"
    return 0
  fi
  say "Otherwise Android pauses Termux (and your build) when the screen turns off."
  say "  Settings → Apps → Termux → Battery → Unrestricted."
  pause_for_user "Press Enter when done."
  if termux_unrestricted; then
    ok "Termux has unrestricted battery use"
  else
    info "Couldn't confirm it automatically. If builds stop when the screen is off, check this setting again."
  fi
  state_set battery_confirmed
}

# ---------------------------------------------------------------------------
# 5. Debian (proot-distro)
# ---------------------------------------------------------------------------
tx_install_debian() {
  step "Debian Linux (runs inside Termux)"
  if DEBIAN_ROOTFS=$(find_debian_rootfs); then
    ok "Already installed"
    return 0
  fi
  info "Downloading and unpacking Debian. This takes a few minutes."
  proot-distro install "$DEBIAN_DISTRO_ALIAS" ||
    die "Installing Debian failed." "Check your internet connection, then run setup.sh again."
  DEBIAN_ROOTFS=$(find_debian_rootfs) ||
    die "Debian was installed, but droidforge can't find its files." \
      "Please report this, with the output of: proot-distro list"
  ok "Installed"
}

# Run a command inside Debian.
in_debian() { proot-distro login "$DEBIAN_DISTRO_ALIAS" -- "$@"; }

# Copy the Debian-side scripts, templates and dev kit into Debian at /opt/droidforge,
# because Debian can't necessarily see Termux's home folder.
tx_copy_into_debian() {
  local dest="${DEBIAN_ROOTFS:?}/opt/droidforge"
  rm -rf "$dest"
  mkdir -p "$dest/scripts"
  cp "$DF_SCRIPTS/lib.sh" "$DF_SCRIPTS/versions.env" "$DF_SCRIPTS/debian-provision.sh" "$dest/scripts/"
  cp -r "$DF_ROOT/templates" "$dest/"
  tar -C "$DF_ROOT" --exclude=.venv --exclude=__pycache__ --exclude='*.egg-info' \
    --exclude=.pytest_cache -cf - devkit | tar -C "$dest" -xf -
  # So the dev kit can tell the user the exact command to reconnect ADB.
  printf '%s\n' "$DF_ROOT" >"$dest/termux-repo-path"
}

# A short report to share when something doesn't work: device, versions, end of the
# logs. IP addresses and device IDs are removed. Also saved to ~/droidforge-report.txt.
tx_report() {
  local out="$HOME/droidforge-report.txt" rootfs=""
  rootfs=$(find_debian_rootfs) || rootfs=""
  {
    echo "droidforge report, $(date '+%Y-%m-%d %H:%M')"
    echo "droidforge: $(git -C "$DF_ROOT" log -1 --format='%h (%cs)' 2>/dev/null || echo unknown)"
    echo "device:     $(getprop ro.product.manufacturer 2>/dev/null) $(getprop ro.product.model 2>/dev/null)"
    echo "android:    $(getprop ro.build.version.release 2>/dev/null) (API $(getprop ro.build.version.sdk 2>/dev/null))"
    echo "cpu:        $(uname -m), page size $(getconf PAGESIZE 2>/dev/null || echo '?')"
    echo "ram:        $(awk '/^MemTotal:/ { printf "%.1f GB", $2 / 1048576 }' /proc/meminfo 2>/dev/null)"
    echo "free space: $(df -Ph "$HOME" 2>/dev/null | awk 'NR == 2 { print $4 }')"
    echo "termux:     ${TERMUX_VERSION:-?} (${TERMUX_APK_RELEASE:-unknown source})"
    if [[ -n $rootfs ]]; then
      echo "debian:     $(cat "$rootfs/etc/debian_version")"
    else
      echo "debian:     not installed"
    fi
    echo "adb:        $({ adb version 2>/dev/null || echo missing; } | head -n1)"
    echo "adb now:    $({ adb devices 2>/dev/null || true; } | awk 'NR > 1 && NF { printf "%s(%s) ", $1, $2 }')"
    echo
    echo "--- Termux log (last 60 lines) ---"
    tail -n 60 "$DROIDFORGE_LOG" 2>/dev/null || echo "(no log yet)"
    if [[ -n $rootfs ]]; then
      echo
      echo "--- Debian log (last 40 lines) ---"
      tail -n 40 "$rootfs/root/.local/state/droidforge/setup.log" 2>/dev/null || echo "(no log yet)"
    fi
  } | redact >"$out"
  cat "$out"
  printf '\n'
  ok "Saved to $out"
  say "Copy it into a GitHub issue or a message. Local IP addresses and device IDs were removed."
}

tx_main() {
  set -euo pipefail
  case "${1:-help}" in
    adb) tx_setup_adb ;;
    report) tx_report ;;
    help | -h | --help)
      sed -n '2,9p' "${BASH_SOURCE[0]}" | sed 's/^# \{0,1\}//'
      ;;
    *)
      echo "Unknown option: $1  (try: bash scripts/termux-setup.sh help)" >&2
      exit 2
      ;;
  esac
}

if [[ ${BASH_SOURCE[0]} == "$0" ]]; then
  tx_main "$@"
fi
