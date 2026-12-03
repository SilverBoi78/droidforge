#!/usr/bin/env bash
# Unit tests for the setup scripts. Runs on any Linux/macOS machine with bash —
# no Android device needed. Device-only commands (adb, pkg, proot-distro) are
# replaced by small fakes in tests/fakes/.
#
#   bash tests/run-shell-tests.sh
set -uo pipefail

REPO="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
WORK="$(mktemp -d)"
trap 'rm -rf "$WORK"' EXIT

pass=0 fail=0
check() { # check "name" command...
  local name=$1; shift
  if "$@"; then pass=$((pass + 1)); else fail=$((fail + 1)); printf 'FAIL: %s\n' "$name"; fi
}
not() { ! "$@"; }
eq() { # eq "name" expected actual
  if [[ $2 == "$3" ]]; then pass=$((pass + 1)); else
    fail=$((fail + 1)); printf 'FAIL: %s\n  expected: %q\n  actual:   %q\n' "$1" "$2" "$3"; fi
}

# Keep test state and logs out of the real home directory.
export HOME="$WORK/home" NO_COLOR=1 DF_SLEEP=0
export DROIDFORGE_STATE_DIR="$WORK/state" DROIDFORGE_LOG="$WORK/test.log"
mkdir -p "$HOME"

# --- 1. Syntax ----------------------------------------------------------------
for f in setup.sh scripts/lib.sh scripts/versions.env scripts/termux-setup.sh scripts/debian-provision.sh; do
  check "bash -n $f" bash -n "$REPO/$f"
done

# --- 2. lib.sh ----------------------------------------------------------------
# shellcheck source=scripts/versions.env
. "$REPO/scripts/versions.env"
# shellcheck source=scripts/lib.sh
. "$REPO/scripts/lib.sh"

# mdns parsing
mdns_out=$'List of discovered mdns services\nadb-R52W-AbC\t_adb-tls-connect._tcp\t192.168.1.20:37865\nadb-R52W-AbC\t_adb-tls-pairing._tcp\t192.168.1.20:41234\nadb-OTHER-Xy\t_adb-tls-connect._tcp\t192.168.1.31:40001'
eq "mdns connect ports" $'37865\n40001' "$(mdns_ports _adb-tls-connect._tcp <<<"$mdns_out")"
eq "mdns pairing port" "41234" "$(mdns_ports _adb-tls-pairing._tcp <<<"$mdns_out")"
eq "mdns nothing found" "" "$(mdns_ports _adb-tls-pairing._tcp <<<"List of discovered mdns services")"

# properties
gp="$WORK/gradle/gradle.properties"
eq "prop_get missing file" "" "$(prop_get "$gp" a.b)"
prop_set "$gp" org.gradle.jvmargs -Xmx2g
eq "prop_set creates file" "org.gradle.jvmargs=-Xmx2g" "$(cat "$gp")"
printf '# comment\nandroid.aapt2FromMavenOverride = /old/aapt2\nfoo=bar\nandroid.aapt2FromMavenOverride=/dup\n' >>"$gp"
eq "prop_get last wins, trims" "/dup" "$(prop_get "$gp" android.aapt2FromMavenOverride)"
prop_set "$gp" android.aapt2FromMavenOverride /usr/bin/aapt2
eq "prop_set replaces all copies" $'org.gradle.jvmargs=-Xmx2g\n# comment\nandroid.aapt2FromMavenOverride=/usr/bin/aapt2\nfoo=bar' "$(cat "$gp")"
eq "prop_get value with =" "" "$(prop_get "$gp" android)"
prop_set "$gp" weird 'a\tb=c'
eq "prop_set keeps backslashes and =" 'a\tb=c' "$(prop_get "$gp" weird)"

# marked blocks
rc="$WORK/bashrc"
printf 'alias ll="ls -l"' >"$rc" # no trailing newline
check "has_block false before" not has_block "$rc" sdk
add_block "$rc" sdk 'export A=1'
check "has_block true after" has_block "$rc" sdk
eq "add_block content" $'alias ll="ls -l"\n# >>> droidforge: sdk >>>\nexport A=1\n# <<< droidforge: sdk <<<' "$(cat "$rc")"

# state
check "state_has false" not state_has thing
eq "state_get missing" "" "$(state_get thing)"
state_set thing 42
eq "state_get" "42" "$(state_get thing)"
state_rm thing
check "state_rm" bash -c '! [[ -e $1 ]]' _ "$DROIDFORGE_STATE_DIR/thing"

# checksums
printf 'hello\n' >"$WORK/h.txt"
check "sha1 ok" check_sha1 "$WORK/h.txt" f572d396fae9206628714fb2ce00f72e94f2258f
check "sha1 bad" not check_sha1 "$WORK/h.txt" 0000000000000000000000000000000000000000
check "sha256 ok" check_sha256 "$WORK/h.txt" 5891b5b522d5df086d0ff0b110fbd9d21bb4fc7163af34d08286a2e846f6be03

# rootfs detection (both proot-distro layouts)
for layout in "$DEBIAN_ROOTFS_NEW" "$DEBIAN_ROOTFS_OLD"; do
  fake_prefix="$WORK/prefix-$RANDOM"
  mkdir -p "$fake_prefix/$layout/etc" && echo 13.0 >"$fake_prefix/$layout/etc/debian_version"
  eq "find_debian_rootfs $layout" "$fake_prefix/$layout" "$(PREFIX=$fake_prefix find_debian_rootfs)"
done
PREFIX="$WORK/empty-prefix" find_debian_rootfs >/dev/null
eq "find_debian_rootfs none" "1" "$?"

eq "redact IPs and ADB IDs" \
  "connected to x.x.x.x:37865 [guid=adb-XXXX] adb-XXXX	_adb-tls-connect._tcp" \
  "$(redact <<<"connected to 192.168.1.20:37865 [guid=adb-R52W123ABC-AbCdEf] adb-R52W123ABC-xY12z	_adb-tls-connect._tcp")"
eq "sdk_package_dir" "build-tools/34.0.0" "$(sdk_package_dir 'build-tools;34.0.0')"

# questions (answers come from stdin)
check "ask_yes_no default y" ask_yes_no "Q?" y <<<""
check "ask_yes_no default n" not ask_yes_no "Q?" n <<<"" 2>/dev/null
ask_yes_no "Q?" n <<<$'maybe\nYES' >/dev/null 2>&1
eq "ask_yes_no retries then yes" "0" "$?"
ask_value got "Port?" '^[0-9]{2,5}$' <<<$'abc\n 41 234 ' >/dev/null 2>&1
eq "ask_value strips spaces, retries" "41234" "$got"
(ask_yes_no "Q?" y </dev/null) >/dev/null 2>&1
eq "closed input exits 1" "1" "$?"

# --- 3. versions.env agrees with the template ----------------------------------
T="$REPO/templates/hello-java"
eq "template Gradle version" "https\\://services.gradle.org/distributions/gradle-$GRADLE_VERSION-bin.zip" \
  "$(prop_get "$T/gradle/wrapper/gradle-wrapper.properties" distributionUrl)"
eq "template Gradle sha256" "$GRADLE_DIST_SHA256" "$(prop_get "$T/gradle/wrapper/gradle-wrapper.properties" distributionSha256Sum)"
check "template wrapper jar sha256" check_sha256 "$T/gradle/wrapper/gradle-wrapper.jar" "$GRADLE_WRAPPER_JAR_SHA256"
check "template AGP version" grep -q "id 'com.android.application' version '$ANDROID_GRADLE_PLUGIN_VERSION'" "$T/build.gradle"
check "template compileSdk" grep -qE "^\s*compileSdk $COMPILE_SDK\$" "$T/app/build.gradle"
check "template targetSdk" grep -qE "^\s*targetSdk $TARGET_SDK\$" "$T/app/build.gradle"
check "template minSdk" grep -qE "^\s*minSdk $MIN_SDK\$" "$T/app/build.gradle"
check "template buildTools" grep -q "buildToolsVersion \"$BUILD_TOOLS_VERSION\"" "$T/app/build.gradle"
check "SDK_PACKAGES has build-tools" grep -q "build-tools;$BUILD_TOOLS_VERSION" <<<"$SDK_PACKAGES"
check "SDK_PACKAGES has platform" grep -q "platforms;android-$COMPILE_SDK" <<<"$SDK_PACKAGES"
check "cmdline-tools URL has build" grep -q "commandlinetools-linux-${CMDLINE_TOOLS_BUILD}_latest.zip" <<<"$CMDLINE_TOOLS_URL"

# --- 4. ADB connection logic with a fake adb ------------------------------------
if [[ -f $REPO/scripts/termux-setup.sh ]]; then
  export PATH="$REPO/tests/fakes:$PATH" FAKE_ADB_DIR="$WORK/fake-adb"
  # shellcheck source=scripts/termux-setup.sh
  . "$REPO/scripts/termux-setup.sh"

  reset_fake() { rm -rf "$FAKE_ADB_DIR" "$DROIDFORGE_STATE_DIR"; mkdir -p "$FAKE_ADB_DIR"; ADB_SERIAL=""; }

  # a) already connected
  reset_fake
  printf 'localhost:5555\tdevice\n' >"$FAKE_ADB_DIR/devices"
  adb_auto_connect >/dev/null 2>&1
  eq "already connected" "localhost:5555" "$ADB_SERIAL"

  # b) not connected; mDNS shows two connect ports, only the second one is ours
  reset_fake
  printf 'adb-OTHER\t_adb-tls-connect._tcp\t192.168.1.31:40001\nadb-ME\t_adb-tls-connect._tcp\t192.168.1.20:37865\n' >"$FAKE_ADB_DIR/mdns"
  echo 37865 >"$FAKE_ADB_DIR/connectable"
  adb_auto_connect >/dev/null 2>&1
  eq "connect via mDNS" "localhost:37865" "$ADB_SERIAL"
  eq "remembers port" "37865" "$(state_get adb_connect_port)"

  # c) port changed after reboot: saved port fails, mDNS finds the new one; stale entry removed
  reset_fake
  state_set adb_connect_port 37865
  printf 'localhost:37865\toffline\n' >"$FAKE_ADB_DIR/devices"
  printf 'adb-ME\t_adb-tls-connect._tcp\t192.168.1.20:39999\n' >"$FAKE_ADB_DIR/mdns"
  echo 39999 >"$FAKE_ADB_DIR/connectable"
  adb_auto_connect >/dev/null 2>&1
  eq "reconnect on new port" "localhost:39999" "$ADB_SERIAL"
  check "stale offline entry removed" bash -c '! grep -q 37865 "$1"' _ "$FAKE_ADB_DIR/devices"

  # d) nothing to find
  reset_fake
  check "no device → fails" not adb_auto_connect >/dev/null 2>&1

  # e) pairing: port found by mDNS, user types the code
  reset_fake
  printf 'adb-ME\t_adb-tls-pairing._tcp\t192.168.1.20:41234\n' >"$FAKE_ADB_DIR/mdns"
  echo 123456 >"$FAKE_ADB_DIR/pair_code"
  (adb_pair <<<$'\n123456') >/dev/null 2>&1
  eq "pairing succeeds" "0" "$?"
  check "pairing remembered" state_has adb_paired
  eq "paired on the mDNS port" "localhost:41234" "$(cat "$FAKE_ADB_DIR/paired_with")"

  # f) pairing with a wrong code fails
  reset_fake
  echo 123456 >"$FAKE_ADB_DIR/pair_code"
  (adb_pair <<<$'\n41234\n999999') >/dev/null 2>&1
  eq "wrong code fails" "1" "$?"
fi

# --- 5. Sharing ADB with Debian, copying into Debian, the final summary ---------
if [[ -f $REPO/setup.sh ]]; then
  # shellcheck source=setup.sh
  . "$REPO/setup.sh"
  export PREFIX="$WORK/termux-usr"
  DEBIAN_ROOTFS="$PREFIX/$DEBIAN_ROOTFS_NEW"
  mkdir -p "$DEBIAN_ROOTFS/etc" "$DEBIAN_ROOTFS/opt" && echo 13.1 >"$DEBIAN_ROOTFS/etc/debian_version"

  ADB_SERIAL="localhost:37865"
  tx_share_port_with_debian >/dev/null
  eq "port shared with Debian" "37865" "$(cat "$DEBIAN_ROOTFS/root/.local/state/droidforge/adb_connect_port")"
  ADB_SERIAL="adb-ME._adb-tls-connect._tcp"
  tx_share_port_with_debian >/dev/null
  eq "only localhost ports are shared" "37865" "$(cat "$DEBIAN_ROOTFS/root/.local/state/droidforge/adb_connect_port")"

  mkdir -p "$HOME/.android" && echo private >"$HOME/.android/adbkey" && echo public >"$HOME/.android/adbkey.pub"
  tx_share_adb_keys_with_debian
  eq "adb key copied" "private" "$(cat "$DEBIAN_ROOTFS/root/.android/adbkey")"
  eq "adb key private" "600" "$(stat -c %a "$DEBIAN_ROOTFS/root/.android/adbkey")"
  tx_share_adb_keys_with_debian
  eq "no backups when unchanged" "2" "$(find "$DEBIAN_ROOTFS/root/.android" -type f | wc -l | tr -d ' ')"
  echo new-private >"$HOME/.android/adbkey"
  tx_share_adb_keys_with_debian
  eq "changed key replaced, old one kept" "new-private 1" \
    "$(cat "$DEBIAN_ROOTFS/root/.android/adbkey") $(find "$DEBIAN_ROOTFS/root/.android" -name 'adbkey.droidforge-backup-*' | wc -l | tr -d ' ')"

  # Copy from a throwaway clone that has the junk a developer's clone has.
  FAKE_CLONE="$WORK/clone"
  mkdir -p "$FAKE_CLONE"
  tar -C "$REPO" --exclude=.venv --exclude=__pycache__ --exclude='*.egg-info' --exclude=.pytest_cache \
    -cf - scripts templates devkit | tar -C "$FAKE_CLONE" -xf -
  mkdir -p "$FAKE_CLONE/devkit/.venv/bin" "$FAKE_CLONE/devkit/droidforge_devkit/__pycache__" \
    "$FAKE_CLONE/devkit/x.egg-info" "$FAKE_CLONE/devkit/.pytest_cache"
  DF_ROOT="$FAKE_CLONE" DF_SCRIPTS="$FAKE_CLONE/scripts" tx_copy_into_debian
  check "devkit copied" test -f "$DEBIAN_ROOTFS/opt/droidforge/devkit/pyproject.toml"
  check "no venv copied" not test -e "$DEBIAN_ROOTFS/opt/droidforge/devkit/.venv"
  eq "no caches copied" "" "$(find "$DEBIAN_ROOTFS/opt/droidforge/devkit" -name __pycache__ -o -name '*.egg-info' -o -name .pytest_cache)"
  check "scripts copied" test -f "$DEBIAN_ROOTFS/opt/droidforge/scripts/debian-provision.sh"
  eq "repo path recorded" "$FAKE_CLONE" "$(cat "$DEBIAN_ROOTFS/opt/droidforge/termux-repo-path")"

  mkdir -p "$DEBIAN_ROOTFS/root/.local/bin" && ln -sf /root/.local/share/claude/versions/1/claude "$DEBIAN_ROOTFS/root/.local/bin/claude"
  eq "finds claude (dangling symlink)" "/root/.local/bin/claude" "$(claude_in_debian)"
  summary=$(ADB_SERIAL=localhost:37865 print_summary 2>&1)
  check "summary has no port" not grep -q '37865' <<<"$summary"
  check "summary has reconnect command" grep -qF "bash $REPO/scripts/termux-setup.sh adb" <<<"$summary"
  check "summary mentions claude" grep -q 'Start the agent' <<<"$summary"
  check "summary has a check command for Termux" \
    grep -qF 'proot-distro login debian -- /root/.local/bin/droidforge-devkit check' <<<"$summary"
fi

# --- 6. Shell and dev kit agree ------------------------------------------------
check "dev kit default adb port matches versions.env" \
  grep -q "adb_server_port: str = \"$DEVKIT_ADB_SERVER_PORT\"" "$REPO/devkit/droidforge_devkit/config.py"
check "dev kit venv path matches" grep -q "DEVKIT_VENV=\"\$HOME/\$DEVKIT_VENV_DIR\"" "$REPO/scripts/debian-provision.sh"

printf '\n%d passed, %d failed\n' "$pass" "$fail"
((fail == 0))
