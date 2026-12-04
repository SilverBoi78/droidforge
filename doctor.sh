#!/usr/bin/env bash
# droidforge doctor: checks your setup and says how to fix what's wrong. Run it in Termux:
#
#   bash doctor.sh
#
# It changes nothing, except reconnecting ADB if Wireless debugging got a new port.
# To share the result when asking for help: bash scripts/termux-setup.sh report

DF_ROOT_DOCTOR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=scripts/termux-setup.sh
. "$DF_ROOT_DOCTOR/scripts/termux-setup.sh"

FIX_SETUP="Run bash setup.sh (it only redoes what's missing)."
FIX_ADB="bash $DF_ROOT/scripts/termux-setup.sh adb"
# Inside Debian, the doctor's copy of the Debian checks (always the version in this clone).
DOCTOR_DIR_IN_DEBIAN="root/.cache/droidforge-doctor"

dr_device() {
  step "This device"
  local arch sdk release
  arch=$(uname -m)
  if [[ $arch == "$REQUIRED_ARCH" ]]; then
    ok "64-bit ARM processor"
  else
    bad "This device reports '$arch'. droidforge only works on $REQUIRED_ARCH (64-bit ARM)."
  fi

  sdk=$(getprop ro.build.version.sdk 2>/dev/null || true)
  release=$(getprop ro.build.version.release 2>/dev/null || true)
  if [[ $sdk =~ ^[0-9]+$ ]] && ((sdk < MIN_ANDROID_SDK_INT)); then
    bad "Android $release has no Wireless debugging (it came in Android 11)." \
      "droidforge can build apps here, but can't install or test them without a computer."
  else
    ok "Android ${release:-?} (API ${sdk:-?})"
  fi

  case "${TERMUX_APK_RELEASE:-}" in
    GITHUB) ok "Termux ${TERMUX_VERSION:-} from GitHub" ;;
    F_DROID) ok "Termux ${TERMUX_VERSION:-} from F-Droid" ;;
    GOOGLE_PLAY_STORE)
      caution "Termux from the Play Store. droidforge is tested with the GitHub version." \
        "Get it here: $TERMUX_APK_URL"
      ;;
    *) info "Couldn't tell where Termux came from (GitHub is recommended)." ;;
  esac

  local mem_kb free_kb
  mem_kb=$(awk '/^MemTotal:/ { print $2 }' /proc/meminfo 2>/dev/null || true)
  if [[ $mem_kb =~ ^[0-9]+$ ]]; then
    if ((mem_kb < 5 * 1024 * 1024)); then
      caution "About $(((mem_kb + 524288) / 1048576)) GB of RAM. Builds may be slow or fail." \
        "Close other apps while building."
    else
      ok "About $(((mem_kb + 524288) / 1048576)) GB of RAM"
    fi
  fi
  free_kb=$(df -Pk "$HOME" 2>/dev/null | awk 'NR == 2 { print $4 }')
  if [[ $free_kb =~ ^[0-9]+$ ]]; then
    local free_gb="$((free_kb / 1024 / 1024))"
    if ((free_kb < 1024 * 1024)); then
      bad "Less than 1 GB of free storage. Builds will fail." \
        "Free up space: delete files or apps you don't need."
    elif ((free_kb < 3 * 1024 * 1024)); then
      caution "Only $free_gb GB of free storage. Builds and new libraries need room." \
        "Free up space if builds start failing."
    else
      ok "$free_gb GB of free storage"
    fi
  fi

  local -a want missing=()
  local p
  read -r -a want <<<"$TERMUX_PACKAGES"
  for p in "${want[@]}"; do pkg_installed "$p" || missing+=("$p"); done
  if ((${#missing[@]} == 0)); then
    ok "Termux packages: $TERMUX_PACKAGES"
  else
    bad "Missing Termux packages: ${missing[*]}" "$FIX_SETUP"
  fi
}

dr_adb() {
  step "ADB (Wireless debugging)"
  if ! have adb; then
    bad "adb isn't installed." "$FIX_SETUP"
    return 1
  fi
  if ! adb_auto_connect; then
    bad "ADB isn't connected to this device." \
      "Connect to a Wi-Fi you trust (no internet needed)." \
      "Settings → Developer options → Wireless debugging → ON." \
      "Then run: $FIX_ADB"
    return 1
  fi
  ok "Connected ($ADB_SERIAL)"
  # Keep the dev kit in Debian pointed at the current port (it may have changed).
  tx_share_port_with_debian >/dev/null

  local sdk val
  sdk=$(getprop ro.build.version.sdk 2>/dev/null || echo 0)
  [[ $sdk =~ ^[0-9]+$ ]] || sdk=0
  if ((sdk == 31)); then
    val=$(adb_get device_config get activity_manager max_phantom_processes)
    if [[ $val == 2147483647 ]]; then
      ok "Android 12's process limit is raised"
    else
      bad "Android 12 may kill long builds (limit of 32 background processes)." "$FIX_SETUP It can raise the limit."
    fi
  elif ((sdk > 31)); then
    val=$(adb_get settings get global settings_enable_monitor_phantom_procs)
    if [[ $val == false ]]; then
      ok "Child process restrictions are off"
    else
      bad "Android may kill long builds halfway." \
        "Settings → Developer options → 'Disable child process restrictions' → ON." \
        "Or run bash setup.sh, which can apply it through ADB."
    fi
  fi

  if termux_unrestricted; then
    ok "Termux has unrestricted battery use"
  else
    caution "Couldn't confirm that Termux has unrestricted battery use." \
      "If builds stop when the screen is off: Settings → Apps → Termux → Battery → Unrestricted."
  fi
}

dr_debian() {
  step "Debian and droidforge's files in it"
  if ! DEBIAN_ROOTFS=$(find_debian_rootfs); then
    bad "Debian isn't installed." "$FIX_SETUP"
    return 0
  fi
  ok "Installed"

  local copy="$DEBIAN_ROOTFS/opt/droidforge"
  if [[ ! -f $copy/scripts/debian-provision.sh ]]; then
    bad "droidforge's files aren't in Debian yet." "$FIX_SETUP"
  elif [[ $(install_hash "$DF_ROOT") != "$(install_hash "$copy")" ]]; then
    caution "This droidforge folder has changes that aren't installed yet (after git pull?)." "$FIX_SETUP"
  else
    ok "Up to date with this droidforge folder"
  fi

  # Run the Debian checks from this clone, so they're always the current version.
  local dir="$DEBIAN_ROOTFS/$DOCTOR_DIR_IN_DEBIAN"
  if ! { rm -rf "$dir" && mkdir -p "$dir/scripts" &&
    cp "$DF_SCRIPTS/lib.sh" "$DF_SCRIPTS/versions.env" "$DF_SCRIPTS/debian-provision.sh" "$dir/scripts/"; }; then
    bad "Couldn't copy the checks into Debian." "Check free storage."
    return 0
  fi
  dr_debian_checks in_debian env _STEP_OFFSET="$_step_n" bash "/$DOCTOR_DIR_IN_DEBIAN/scripts/debian-provision.sh" --doctor
  rm -rf "$dir"
}

# dr_debian_checks CMD...  — run debian-provision.sh --doctor, show its output and add its
# counts (its last line, "@@doctor PROBLEMS CAUTIONS") to ours.
dr_debian_checks() {
  local line done=0
  while IFS= read -r line; do
    if [[ $line =~ ^@@doctor\ ([0-9]+)\ ([0-9]+)$ ]]; then
      DOCTOR_PROBLEMS=$((DOCTOR_PROBLEMS + BASH_REMATCH[1]))
      DOCTOR_CAUTIONS=$((DOCTOR_CAUTIONS + BASH_REMATCH[2]))
      done=1
    else
      printf '%s\n' "$line"
    fi
  done < <("$@" 2>&1)
  ((done)) || bad "The checks inside Debian stopped before the end (see above)." \
    "Check that Debian starts: proot-distro login debian"
}

dr_summary() {
  part "Result"
  if ((DOCTOR_PROBLEMS == 0 && DOCTOR_CAUTIONS == 0)); then
    ok "Everything looks good."
  elif ((DOCTOR_PROBLEMS == 0)); then
    ok "No problems. $DOCTOR_CAUTIONS thing(s) to keep an eye on (marked !)."
  else
    say "${_R}$DOCTOR_PROBLEMS problem(s)${_N} (marked ✗), $DOCTOR_CAUTIONS thing(s) to keep an eye on (marked !)."
    say "Fix them from the top: later problems often go away once earlier ones are fixed."
  fi
  say "More help: docs/troubleshooting.md. To ask for help, share: bash scripts/termux-setup.sh report"
}

dr_main() {
  case "${1:-}" in
    "") ;;
    -h | --help)
      sed -n '2,7p' "${BASH_SOURCE[0]}" | sed 's/^# \{0,1\}//'
      return 0
      ;;
    *)
      echo "Unknown option: $1  (try: bash doctor.sh --help)" >&2
      return 2
      ;;
  esac

  printf '%sdroidforge doctor%s: checking your setup. This changes nothing.\n' "$_B" "$_N"

  # Run inside Debian by mistake? Do the Debian half and say how to get the rest.
  if [[ ${PREFIX:-} != */com.termux/* && -f /etc/debian_version ]]; then
    say "This is Debian, so only Debian's half is checked. For everything, run it in Termux"
    say "(type 'exit' to get back to Termux)."
    dr_debian_checks bash "$DF_SCRIPTS/debian-provision.sh" --doctor
    dr_summary
    ((DOCTOR_PROBLEMS == 0))
    return
  fi
  if [[ ${PREFIX:-} != */com.termux/* ]]; then
    echo "Run this in the Termux app: bash doctor.sh" >&2
    return 1
  fi

  part "Termux"
  dr_device
  dr_adb || true
  part "Debian"
  dr_debian
  dr_summary
  ((DOCTOR_PROBLEMS == 0))
}

if [[ ${BASH_SOURCE[0]} == "$0" ]]; then
  set -uo pipefail
  dr_main "$@"
fi
