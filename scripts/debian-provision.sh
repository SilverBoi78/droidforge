#!/usr/bin/env bash
# droidforge: the Debian side of setup. Runs INSIDE Debian (proot-distro), as root.
#
# setup.sh copies this folder to /opt/droidforge in Debian and runs:
#   proot-distro login debian -- bash /opt/droidforge/scripts/debian-provision.sh
#
# Options:
#   (none)           install Java, aapt2, the Android SDK and Gradle settings
#   --build-sample   build templates/hello-java in ~/droidforge-hello
#   --doctor         check the Debian side without changing anything (doctor.sh uses this)
#   --help
#
# Safe to run again: every step checks first and skips what's already done.

DF_SCRIPTS="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
DF_ROOT="$(dirname "$DF_SCRIPTS")"
# shellcheck source=scripts/versions.env
. "$DF_SCRIPTS/versions.env"
# shellcheck source=scripts/lib.sh
. "$DF_SCRIPTS/lib.sh"

export ANDROID_HOME="$HOME/$ANDROID_SDK_DIR_NAME"
CMDLINE_TOOLS_DIR="$ANDROID_HOME/cmdline-tools/latest"
SDKMANAGER="$CMDLINE_TOOLS_DIR/bin/sdkmanager"
export PATH="$CMDLINE_TOOLS_DIR/bin:$PATH"
SAMPLE_DIR="$HOME/droidforge-hello"
DEVKIT_VENV="$HOME/$DEVKIT_VENV_DIR"
DEVKIT_BIN="$HOME/.local/bin/droidforge-devkit"
DEBIAN_VERSION_FILE="/etc/debian_version"

deb_check_environment() {
  step "Checking Debian"
  [[ -f /etc/debian_version ]] ||
    die "This script must run inside Debian." "From Termux, run: bash setup.sh"
  ((EUID == 0)) ||
    die "This script must run as root." "From Termux, run: proot-distro login debian (you'll be root there)."
  ok "Debian $(cat /etc/debian_version) on $(uname -m)"
}

deb_install_packages() {
  step "Debian packages ($DEBIAN_PACKAGES)"
  local -a want missing=()
  local p
  read -r -a want <<<"$DEBIAN_PACKAGES"
  for p in "${want[@]}"; do pkg_installed "$p" || missing+=("$p"); done
  if ((${#missing[@]} == 0)); then
    ok "Already installed"
    return 0
  fi

  info "Installing: ${missing[*]}. This can take 5–10 minutes the first time."
  export DEBIAN_FRONTEND=noninteractive
  local -a opts=(-y -o Dpkg::Options::=--force-confdef -o Dpkg::Options::=--force-confold)
  apt-get update ||
    die "Couldn't reach the Debian package servers." "Check your internet connection, then run setup.sh again."
  apt-get "${opts[@]}" upgrade ||
    die "Updating Debian packages failed." "Run setup.sh again. If it keeps failing, run 'apt-get upgrade' inside Debian to see why."
  apt-get "${opts[@]}" install "${missing[@]}" ||
    die "Installing ${missing[*]} failed." "Run setup.sh again. If it keeps failing, run 'apt-get install ${missing[*]}' inside Debian to see why."
  ok "Installed ${missing[*]}"
}

deb_check_tools() {
  step "Java and aapt2"
  have java || die "Java is missing." "Run inside Debian: apt-get install default-jdk-headless"
  ok "$(java -version 2>&1 | head -n1)"
  # Builds use Termux's aapt2 (installed by setup.sh's Termux packages step).
  [[ -x $AAPT2_PATH ]] ||
    die "Termux's aapt2 isn't visible from Debian at $AAPT2_PATH." \
      "In Termux, run: pkg install aapt2 && pkg upgrade proot-distro" "Then run bash setup.sh again."
  "$AAPT2_PATH" version >/dev/null 2>&1 ||
    die "Termux's aapt2 is installed but doesn't run from Debian." \
      "In Termux, run: pkg upgrade aapt2 proot-distro" "Then run bash setup.sh again."
  ok "aapt2 (ARM, from Termux): $("$AAPT2_PATH" version 2>&1 | head -n1)"
}

# Prints what `sdkmanager --version` reports, e.g. 19.0 (empty if it doesn't run).
sdkmanager_version() {
  { "$SDKMANAGER" --version 2>/dev/null || true; } | tr -d '\r' | grep -Eo '^[0-9]+(\.[0-9]+)+' | tail -n1
}

deb_install_cmdline_tools() {
  step "Android SDK command-line tools $CMDLINE_TOOLS_VERSION"
  local ver
  if [[ -x $SDKMANAGER ]]; then
    ver=$(sdkmanager_version)
    if [[ $ver == "$CMDLINE_TOOLS_VERSION" ]]; then
      ok "Already installed (sdkmanager $ver)"
      return 0
    fi
    warn "Found a different version in $CMDLINE_TOOLS_DIR (sdkmanager says: ${ver:-nothing, it did not run})."
    say "Newer versions call Google's 'android' program, which only runs on x86 computers,"
    say "so on ARM they fail with '.../bin/android: not found'."
    ask_yes_no "Replace it with the tested version $CMDLINE_TOOLS_VERSION? (The old one is kept as a backup.)" y ||
      die "Can't continue with an untested sdkmanager." "Run setup.sh again when you're ready to replace it."
    local bak
    bak="$CMDLINE_TOOLS_DIR.old-$(date +%Y%m%d-%H%M%S)"
    mv "$CMDLINE_TOOLS_DIR" "$bak"
    info "Moved the old version to $bak"
  fi

  mkdir -p "$ANDROID_HOME/cmdline-tools"
  local tmp
  tmp=$(mktemp -d "$ANDROID_HOME/.download.XXXXXX")
  info "Downloading from dl.google.com (about $((CMDLINE_TOOLS_SIZE / 1000000)) MB)..."
  download "$CMDLINE_TOOLS_URL" "$tmp/tools.zip" || {
    rm -rf "$tmp"
    die "Download failed." "Check your internet connection, then run setup.sh again."
  }
  check_sha1 "$tmp/tools.zip" "$CMDLINE_TOOLS_SHA1" || {
    rm -rf "$tmp"
    die "The download doesn't match Google's published checksum, so it wasn't used." \
      "Run setup.sh again. If this keeps happening, please report it."
  }
  ok "Checksum matches Google's published SHA-1"
  unzip -q "$tmp/tools.zip" -d "$tmp" || { rm -rf "$tmp"; die "Unzipping the SDK tools failed." "Check free storage, then run setup.sh again."; }
  mv "$tmp/cmdline-tools" "$CMDLINE_TOOLS_DIR"
  rm -rf "$tmp"

  ver=$(sdkmanager_version)
  [[ $ver == "$CMDLINE_TOOLS_VERSION" ]] ||
    die "sdkmanager reports '${ver:-nothing}', expected $CMDLINE_TOOLS_VERSION." \
      "Run this inside Debian to see the error: $SDKMANAGER --version"
  ok "Installed (sdkmanager $ver)"
}

deb_shell_config() {
  step "Shell settings (~/.bashrc)"
  local rc="$HOME/.bashrc"
  if has_block "$rc" android-sdk; then
    ok "Already set"
    return 0
  fi
  if [[ -f $rc ]] && grep -q 'ANDROID_HOME=' "$rc"; then
    ok "ANDROID_HOME is already set in ~/.bashrc (left as it is)"
    return 0
  fi
  # shellcheck disable=SC2016  # $HOME and $PATH must stay literal in .bashrc
  add_block "$rc" android-sdk "export ANDROID_HOME=\"\$HOME/$ANDROID_SDK_DIR_NAME\"
export PATH=\"\$HOME/.local/bin:\$ANDROID_HOME/cmdline-tools/latest/bin:\$PATH\""
  ok "Added ANDROID_HOME and PATH (takes effect next time you open Debian)"
}

deb_accept_licenses() {
  step "Android SDK license"
  if [[ -f $ANDROID_HOME/licenses/android-sdk-license ]]; then
    ok "Already accepted"
    return 0
  fi
  say "Google requires you to read and accept the Android SDK license before downloading the SDK."
  say "The license will be shown next. Read it (scroll up if needed), then type y and press Enter"
  say "for each license you accept. droidforge never accepts it for you."
  pause_for_user "Press Enter to show the license."
  "$SDKMANAGER" --licenses || true
  [[ -f $ANDROID_HOME/licenses/android-sdk-license ]] ||
    die "The Android SDK license wasn't accepted, so the SDK can't be installed." \
      "Run setup.sh again when you're ready to accept it."
  ok "Accepted"
}

deb_install_sdk_packages() {
  step "Android SDK packages ($SDK_PACKAGES)"
  local -a want missing=()
  local p
  read -r -a want <<<"$SDK_PACKAGES"
  for p in "${want[@]}"; do
    [[ -f $ANDROID_HOME/$(sdk_package_dir "$p")/package.xml ]] || missing+=("$p")
  done
  if ((${#missing[@]} == 0)); then
    ok "Already installed"
    return 0
  fi
  info "Installing ${missing[*]} (a few hundred MB)..."
  "$SDKMANAGER" --install "${missing[@]}" ||
    die "Installing ${missing[*]} failed." "Check your internet connection, then run setup.sh again."
  for p in "${missing[@]}"; do
    [[ -f $ANDROID_HOME/$(sdk_package_dir "$p")/package.xml ]] ||
      die "$p didn't install." "Run setup.sh again. If it keeps failing, run inside Debian: sdkmanager --install \"$p\""
  done
  ok "Installed ${missing[*]}"
}

deb_gradle_properties() {
  step "Gradle settings (~/.gradle/gradle.properties)"
  local gp="$HOME/.gradle/gradle.properties" cur bak

  # Gradle normally downloads Google's aapt2, which is x86-only. Use Termux's ARM build instead.
  cur=$(prop_get "$gp" android.aapt2FromMavenOverride)
  if [[ $cur == "$AAPT2_PATH" ]]; then
    ok "Gradle already uses Termux's ARM aapt2"
  elif [[ -z $cur ]]; then
    prop_set "$gp" android.aapt2FromMavenOverride "$AAPT2_PATH"
    ok "Told Gradle to use Termux's ARM aapt2 ($AAPT2_PATH)"
  elif [[ $cur == "$OLD_AAPT2_PATH" ]]; then
    # Set by an older droidforge. Debian's aapt2 (Android 14) can't build for Android 36+.
    bak=$(backup_file "$gp")
    prop_set "$gp" android.aapt2FromMavenOverride "$AAPT2_PATH"
    ok "Switched Gradle from Debian's older aapt2 to Termux's (backup: $bak)"
    info "Termux's aapt2 builds apps for the newest Android, and your existing apps too."
  else
    warn "android.aapt2FromMavenOverride is set to '$cur'."
    if ask_yes_no "Change it to $AAPT2_PATH? (A backup of the file is kept.)" y; then
      bak=$(backup_file "$gp")
      prop_set "$gp" android.aapt2FromMavenOverride "$AAPT2_PATH"
      ok "Changed (backup: $bak)"
    else
      warn "Left as it is. Builds fail if that aapt2 doesn't run on ARM."
    fi
  fi

  cur=$(prop_get "$gp" org.gradle.jvmargs)
  if [[ -z $cur ]]; then
    prop_set "$gp" org.gradle.jvmargs "$GRADLE_JVM_ARGS"
    ok "Set Gradle's memory limit ($GRADLE_JVM_ARGS)"
  else
    ok "Gradle memory setting already present ($cur), left as it is"
  fi
  info "Gradle prints a warning about an 'experimental option' for aapt2. That's expected."
}

# devkit_hash DIR  — fingerprint of the dev kit's source files (tests excluded).
devkit_hash() {
  # pip leaves build/ and *.egg-info in the source folder when it installs; they aren't sources.
  (cd "$1" && find . -type f -not -path './tests/*' -not -path './build/*' -not -path './*.egg-info/*' \
    -not -name '*.pyc' | LC_ALL=C sort | xargs sha256sum | sha256sum | cut -c1-16)
}

# The dev kit is the MCP server that gives the coding agent its build/test tools.
deb_install_devkit() {
  step "droidforge dev kit (the agent's build and test tools)"
  local src="$DF_ROOT/devkit" hash
  [[ -f $src/pyproject.toml ]] ||
    die "The dev kit files are missing from $src." "Run bash setup.sh again in Termux."
  # Reinstall only when the dev kit's files changed since the last install.
  hash=$(devkit_hash "$src")
  if [[ -x $DEVKIT_VENV/bin/droidforge-devkit && $(state_get devkit_hash) == "$hash" ]]; then
    ok "Already installed and up to date"
  else
    if [[ ! -x $DEVKIT_VENV/bin/python ]]; then
      python3 -m venv "$DEVKIT_VENV" ||
        die "Couldn't create a Python environment for the dev kit." "Run inside Debian: apt-get install python3-venv"
    fi
    info "Installing the dev kit and the official MCP Python SDK from PyPI. This can take a few minutes."
    "$DEVKIT_VENV/bin/pip" install --quiet --disable-pip-version-check --upgrade "$src" ||
      die "Installing the dev kit failed." "Check your internet connection, then run bash setup.sh again."
    state_set devkit_hash "$hash"
    ok "Installed"
  fi
  mkdir -p "$(dirname "$DEVKIT_BIN")"
  ln -sf "$DEVKIT_VENV/bin/droidforge-devkit" "$DEVKIT_BIN"
}

# Can the dev kit reach the device from inside Debian? Not fatal: builds still work without it.
# Debian's adb (own server on port $DEVKIT_ADB_SERVER_PORT, keys copied from Termux) connecting
# next to Termux's adb: verified on the Tab S9 (Android 17), 2026-12-03.
deb_check_devkit() {
  step "Checking that the dev kit can reach this device"
  local out
  if out=$(cd "$HOME" && "$DEVKIT_BIN" check 2>&1); then
    ok "Yes: the agent can install, open and screenshot apps"
  else
    warn "Not fully working yet. Details:"
    printf '%s\n' "$out" | sed 's/^/     /'
    say "Builds still work. Please share this with: bash scripts/termux-setup.sh report (in Termux)."
  fi
  _log "devkit check: $out"
}

# Copies the template to ~/droidforge-hello. A sample from an older droidforge (other
# versions) is set aside first, so that the current template is what gets tested.
deb_prepare_sample() {
  local t="$DF_ROOT/templates/hello-java" bak
  if [[ -d $SAMPLE_DIR ]] && ! cmp -s "$t/app/build.gradle.kts" "$SAMPLE_DIR/app/build.gradle.kts"; then
    bak="$SAMPLE_DIR.old-$(date +%Y%m%d-%H%M%S)"
    mv "$SAMPLE_DIR" "$bak"
    info "The sample app was from an older droidforge; moved it to $bak"
  fi
  if [[ ! -d $SAMPLE_DIR ]]; then
    cp -r "$t" "$SAMPLE_DIR"
    info "Copied the template to $SAMPLE_DIR"
  fi
}

deb_build_sample() {
  step "Building the sample app"
  [[ -x $SDKMANAGER ]] || die "The Android SDK isn't set up yet." "Run: bash setup.sh"
  deb_prepare_sample
  info "The first build downloads Gradle and the Android build plugin. Later builds take seconds."
  (cd "$SAMPLE_DIR" && ./gradlew assembleDebug) ||
    die "The sample app didn't build." \
      "Scroll up for the error (look for lines starting with 'e:' or 'error:' or 'What went wrong')." \
      "Run setup.sh again to retry; it keeps what's already downloaded."
  [[ -f $SAMPLE_DIR/app/build/outputs/apk/debug/app-debug.apk ]] ||
    die "The build said it worked, but there's no APK." "Please report this."
  ok "Built $SAMPLE_DIR/app/build/outputs/apk/debug/app-debug.apk"
}

# ---------------------------------------------------------------------------
# --doctor: check everything above without changing anything (doctor.sh runs this).
# ---------------------------------------------------------------------------
DF_INSTALLED="${DF_INSTALLED:-/opt/droidforge}"   # where setup.sh put the copy
DOCTOR_TIMEOUT="${DOCTOR_TIMEOUT:-180}"
FIX_SETUP="Run bash setup.sh in Termux (it only redoes what's missing)."

# with_timeout CMD...  — run with a time limit if `timeout` exists.
with_timeout() { if have timeout; then timeout "$DOCTOR_TIMEOUT" "$@"; else "$@"; fi; }

claude_path() {
  local p
  for p in "$HOME/.local/bin/claude" /usr/local/bin/claude /usr/bin/claude; do
    [[ -x $p ]] && { printf '%s\n' "$p"; return 0; }
  done
  return 1
}

# Is the dev kit in Claude Code's user-level MCP servers (`claude mcp add --scope user`)?
claude_has_devkit() {
  python3 - "$HOME/.claude.json" 2>/dev/null <<'PY'
import json, sys
try:
    servers = json.load(open(sys.argv[1])).get("mcpServers") or {}
except (OSError, ValueError):
    sys.exit(1)
sys.exit(0 if "droidforge" in servers else 1)
PY
}

deb_doctor() {
  step "Debian packages"
  if [[ ! -f $DEBIAN_VERSION_FILE ]]; then
    bad "This isn't Debian." "$FIX_SETUP"
    printf '@@doctor %d %d\n' "$DOCTOR_PROBLEMS" "$DOCTOR_CAUTIONS"
    return 0
  fi
  ok "Debian $(cat "$DEBIAN_VERSION_FILE") on $(uname -m)"

  local -a want missing=()
  local p out ver
  read -r -a want <<<"$DEBIAN_PACKAGES"
  for p in "${want[@]}"; do pkg_installed "$p" || missing+=("$p"); done
  if ((${#missing[@]} == 0)); then
    ok "Debian packages installed"
  else
    bad "Missing Debian packages: ${missing[*]}" "$FIX_SETUP"
  fi

  step "Java and aapt2"
  if have java && out=$(java -version 2>&1); then
    ok "$(head -n1 <<<"$out")"
  else
    bad "Java doesn't run." "Inside Debian: apt-get install default-jdk-headless"
  fi
  if out=$("$AAPT2_PATH" version 2>&1); then
    ok "aapt2 (ARM, from Termux): $(head -n1 <<<"$out")"
  else
    bad "Termux's aapt2 is missing or doesn't run from Debian ($AAPT2_PATH)." \
      "In Termux: pkg install aapt2 && pkg upgrade proot-distro"
  fi
  if have aapt; then
    ok "aapt (Debian's, the dev kit reads app ids with it)"
  else
    caution "Debian's aapt is missing. The dev kit then reads app ids from build.gradle instead." \
      "Inside Debian: apt-get install aapt"
  fi

  step "Android SDK ($ANDROID_HOME)"
  if [[ -x $SDKMANAGER ]]; then
    ver=$(sdkmanager_version) || true
    if [[ $ver == "$CMDLINE_TOOLS_VERSION" ]]; then
      ok "SDK command-line tools $ver (the tested version)"
    else
      bad "sdkmanager reports '${ver:-nothing}', expected $CMDLINE_TOOLS_VERSION." \
        "Newer versions call an x86-only program and fail on ARM. $FIX_SETUP It offers to replace them."
    fi
  else
    bad "The SDK command-line tools aren't installed." "$FIX_SETUP"
  fi
  if [[ -f $ANDROID_HOME/licenses/android-sdk-license ]]; then
    ok "SDK license accepted"
  else
    bad "The Android SDK license hasn't been accepted." "$FIX_SETUP It shows the license and asks you."
  fi
  missing=()
  read -r -a want <<<"$SDK_PACKAGES"
  for p in "${want[@]}"; do
    [[ -f $ANDROID_HOME/$(sdk_package_dir "$p")/package.xml ]] || missing+=("$p")
  done
  if ((${#missing[@]} == 0)); then
    ok "SDK packages: $SDK_PACKAGES"
  else
    bad "Missing SDK packages: ${missing[*]}" "$FIX_SETUP"
  fi

  step "Gradle settings"
  local gp="$HOME/.gradle/gradle.properties" cur
  cur=$(prop_get "$gp" android.aapt2FromMavenOverride)
  if [[ $cur == "$AAPT2_PATH" ]]; then
    ok "Gradle uses Termux's ARM aapt2"
  elif [[ -z $cur ]]; then
    bad "Gradle isn't told to use the ARM aapt2, so builds fail with an aapt2 error." "$FIX_SETUP"
  elif [[ $cur == "$OLD_AAPT2_PATH" ]]; then
    bad "Gradle still uses Debian's older aapt2, which can't build for Android $TARGET_SDK." \
      "$FIX_SETUP It switches Gradle to Termux's aapt2."
  else
    bad "Gradle uses aapt2 from '$cur'." "Set android.aapt2FromMavenOverride=$AAPT2_PATH in $gp, or run bash setup.sh in Termux."
  fi
  cur=$(prop_get "$gp" org.gradle.jvmargs)
  if [[ -n $cur ]]; then ok "Gradle memory setting: $cur"; else caution "No Gradle memory setting (org.gradle.jvmargs)." "$FIX_SETUP"; fi
  if has_block "$HOME/.bashrc" android-sdk || grep -q 'ANDROID_HOME=' "$HOME/.bashrc" 2>/dev/null; then
    ok "ANDROID_HOME and PATH are set in ~/.bashrc"
  else
    caution "ANDROID_HOME isn't set in ~/.bashrc, so 'droidforge-devkit' may not be found." "$FIX_SETUP"
  fi

  step "Dev kit (the agent's build and test tools)"
  if [[ ! -x $DEVKIT_BIN ]]; then
    bad "The dev kit isn't installed." "$FIX_SETUP"
  else
    if [[ -f $DF_INSTALLED/devkit/pyproject.toml && $(state_get devkit_hash) != "$(devkit_hash "$DF_INSTALLED/devkit")" ]]; then
      caution "The installed dev kit is older than droidforge's files." "$FIX_SETUP"
    else
      ok "Installed: $DEVKIT_BIN"
    fi
    if out=$(cd "$HOME" && with_timeout "$DEVKIT_BIN" check </dev/null 2>&1); then
      ok "It reaches this device over ADB"
    else
      bad "The dev kit's own check found problems:"
      printf '%s\n' "$out" | sed 's/^/       /'
    fi
  fi

  step "Claude Code"
  # Read Claude Code's settings file instead of running `claude`: it's instant, and `claude`
  # can stop and wait for the terminal when it runs under `timeout`.
  if ! claude_path >/dev/null; then
    info "Not installed (optional). To install: curl -fsSL $CLAUDE_INSTALL_URL | bash"
  elif claude_has_devkit; then
    ok "Installed, and droidforge's tools are connected"
  else
    bad "Claude Code doesn't know about droidforge's tools." \
      "Inside Debian: claude mcp add --scope user droidforge -- $DEVKIT_BIN"
  fi
  # For doctor.sh, which adds these to its own counts.
  printf '@@doctor %d %d\n' "$DOCTOR_PROBLEMS" "$DOCTOR_CAUTIONS"
}

deb_main() {
  set -euo pipefail
  case "${1:-}" in
    "")
      deb_check_environment
      deb_install_packages
      deb_check_tools
      deb_install_cmdline_tools
      deb_shell_config
      deb_accept_licenses
      deb_install_sdk_packages
      deb_gradle_properties
      deb_install_devkit
      deb_check_devkit
      ;;
    --build-sample)
      deb_check_environment
      deb_build_sample
      ;;
    --doctor) deb_doctor ;;
    -h | --help) sed -n '2,13p' "${BASH_SOURCE[0]}" | sed 's/^# \{0,1\}//' ;;
    *)
      echo "Unknown option: $1  (try --help)" >&2
      exit 2
      ;;
  esac
}

if [[ ${BASH_SOURCE[0]} == "$0" ]]; then
  deb_main "$@"
fi
