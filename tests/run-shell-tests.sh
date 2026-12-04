#!/usr/bin/env bash
# Unit tests for the setup scripts. Runs on any Linux/macOS machine with bash —
# no Android device needed. Device-only commands (adb, pkg, proot-distro) are
# replaced by small fakes in tests/fakes/.
#
#   bash tests/run-shell-tests.sh
# Fakes and `bash -c` snippets are single-quoted on purpose; `got` is set by ask_value.
# shellcheck disable=SC2016,SC2154,SC2031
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
for f in setup.sh doctor.sh scripts/lib.sh scripts/versions.env scripts/termux-setup.sh scripts/debian-provision.sh; do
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
A="$T/app/build.gradle.kts"
check "template AGP version" grep -q "id(\"com.android.application\") version \"$ANDROID_GRADLE_PLUGIN_VERSION\"" "$T/build.gradle.kts"
check "template compileSdk" grep -qE "^\s*version = release\($COMPILE_SDK\) \{\$" "$A"
check "template compileSdk minor" grep -qE "^\s*minorApiLevel = $COMPILE_SDK_MINOR\$" "$A"
check "template targetSdk" grep -qE "^\s*targetSdk = $TARGET_SDK\$" "$A"
check "template minSdk" grep -qE "^\s*minSdk = $MIN_SDK\$" "$A"
# AGP picks its default build-tools (BUILD_TOOLS_VERSION); setup installs that one.
check "template leaves buildTools to AGP" not grep -q "buildToolsVersion" "$A"
check "no Groovy build files left" not test -e "$T/build.gradle" -o -e "$T/app/build.gradle" -o -e "$T/settings.gradle"
check "SDK_PACKAGES has build-tools" grep -q "build-tools;$BUILD_TOOLS_VERSION" <<<"$SDK_PACKAGES"
check "SDK_PACKAGES has platform" grep -q "platforms;android-$COMPILE_SDK.$COMPILE_SDK_MINOR" <<<"$SDK_PACKAGES"
check "Termux installs aapt2" grep -qw "aapt2" <<<"$TERMUX_PACKAGES"
check "aapt2 path is in Termux" grep -q "^/data/data/com.termux/files/usr/bin/" <<<"$AAPT2_PATH"
# The Compose template: same wrapper, SDK and AGP, plus the Kotlin/Compose pins.
C="$REPO/templates/compose-kotlin"
check "compose: same wrapper" cmp -s "$T/gradle/wrapper/gradle-wrapper.properties" "$C/gradle/wrapper/gradle-wrapper.properties"
check "compose: same wrapper jar" cmp -s "$T/gradle/wrapper/gradle-wrapper.jar" "$C/gradle/wrapper/gradle-wrapper.jar"
check "compose: same gradlew" cmp -s "$T/gradlew" "$C/gradlew"
check "compose: AGP" grep -q "id(\"com.android.application\") version \"$ANDROID_GRADLE_PLUGIN_VERSION\"" "$C/build.gradle.kts"
check "compose: Kotlin plugin" grep -q "id(\"org.jetbrains.kotlin.plugin.compose\") version \"$KOTLIN_VERSION\"" "$C/build.gradle.kts"
check "compose: no kotlin.android (AGP 9)" not grep -q "org.jetbrains.kotlin.android" "$C/build.gradle.kts" "$C/app/build.gradle.kts"
check "compose: compileSdk" grep -qE "^\s*version = release\($COMPILE_SDK\) \{\$" "$C/app/build.gradle.kts"
check "compose: compileSdk minor" grep -qE "^\s*minorApiLevel = $COMPILE_SDK_MINOR\$" "$C/app/build.gradle.kts"
check "compose: targetSdk" grep -qE "^\s*targetSdk = $TARGET_SDK\$" "$C/app/build.gradle.kts"
check "compose: minSdk" grep -qE "^\s*minSdk = $MIN_SDK\$" "$C/app/build.gradle.kts"
check "compose: BOM" grep -q "compose-bom:$COMPOSE_BOM_VERSION\"" "$C/app/build.gradle.kts"
check "compose: activity-compose" grep -q "activity-compose:$ACTIVITY_COMPOSE_VERSION\"" "$C/app/build.gradle.kts"
check "compose: Kotlin in-process" grep -q "^kotlin.compiler.execution.strategy=in-process" "$C/gradle.properties"
check "compose: test tags as ids" grep -q "testTagsAsResourceId = true" "$C/app/src/main/kotlin/com/example/hello/MainActivity.kt"
# The notes for the coding agent in new projects name the same versions.
NP="$REPO/devkit/droidforge_devkit/newproject.py"
check "agent notes: AGP" grep -q "Android Gradle Plugin $ANDROID_GRADLE_PLUGIN_VERSION" "$NP"
check "agent notes: Gradle" grep -q "Gradle wrapper ($GRADLE_VERSION)" "$NP"
check "agent notes: SDK" grep -q "platform $COMPILE_SDK.$COMPILE_SDK_MINOR .* build-tools $BUILD_TOOLS_VERSION" "$NP"
check "agent notes: targetSdk" grep -q "targetSdk = $TARGET_SDK" "$NP"
check "agent notes: Kotlin" grep -q "Kotlin $KOTLIN_VERSION" "$NP"
check "agent notes: Compose BOM" grep -q "BOM $COMPOSE_BOM_VERSION" "$NP"
check "agent notes: activity-compose" grep -q "activity-compose $ACTIVITY_COMPOSE_VERSION" "$NP"
check "agent notes: Compose BOM (compose notes)" grep -q "($COMPOSE_BOM_VERSION)" "$NP"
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
  check "summary points to the doctor" grep -qF "bash $REPO/doctor.sh" <<<"$summary"
fi

# --- 6. doctor ----------------------------------------------------------------
if [[ -f $REPO/doctor.sh ]]; then
  # The repo and setup's copy in Debian have the same fingerprint; a change shows.
  eq "install_hash: copy matches clone" "$(install_hash "$FAKE_CLONE")" "$(install_hash "$DEBIAN_ROOTFS/opt/droidforge")"
  # Installing the dev kit (pip) leaves build/ and *.egg-info in the copy. That's not a change.
  mkdir -p "$DEBIAN_ROOTFS/opt/droidforge/devkit/build/lib/droidforge_devkit" \
    "$DEBIAN_ROOTFS/opt/droidforge/devkit/droidforge_devkit.egg-info"
  echo x >"$DEBIAN_ROOTFS/opt/droidforge/devkit/build/lib/droidforge_devkit/kit.py"
  echo x >"$DEBIAN_ROOTFS/opt/droidforge/devkit/droidforge_devkit.egg-info/PKG-INFO"
  eq "install_hash: pip's build files ignored" "$(install_hash "$FAKE_CLONE")" "$(install_hash "$DEBIAN_ROOTFS/opt/droidforge")"
  echo "// changed" >>"$FAKE_CLONE/templates/hello-java/app/build.gradle.kts"
  check "install_hash: change detected" \
    not test "$(install_hash "$FAKE_CLONE")" == "$(install_hash "$DEBIAN_ROOTFS/opt/droidforge")"

  # Debian checks against a fake, fully set-up Debian.
  DH="$WORK/deb-home" DF="$WORK/deb-fakes"
  mkdir -p "$DF" "$DH/.local/bin" "$DH/.gradle"
  fake() { printf '#!/usr/bin/env bash\n%s\n' "$2" >"$DF/$1"; chmod +x "$DF/$1"; }
  fake dpkg-query 'printf "install ok installed"'
  fake java 'echo "openjdk version \"21.0.5\"" >&2'
  fake aapt2 'echo "Android Asset Packaging Tool (aapt) 2.20-android-16.0.0_r4"'
  fake aapt 'echo "Android Asset Packaging Tool, v0.2-debian"'
  fake devkit 'echo "droidforge dev kit"; [[ -f $HOME/devkit-broken ]] && { echo "  ✗ No device"; exit 1; }; echo "All good."'
  fake claude 'echo "claude must not be run by the doctor" >&2; exit 1'
  printf '{"mcpServers": {"droidforge": {"type": "stdio", "command": "/root/.local/bin/droidforge-devkit"}}}' >"$DH/.claude.json"
  mkdir -p "$DH/android-sdk/cmdline-tools/latest/bin" "$DH/android-sdk/licenses"
  for p in $SDK_PACKAGES; do
    mkdir -p "$DH/android-sdk/$(sdk_package_dir "$p")"
    touch "$DH/android-sdk/$(sdk_package_dir "$p")/package.xml"
  done
  printf '#!/usr/bin/env bash\necho 19.0\n' >"$DH/android-sdk/cmdline-tools/latest/bin/sdkmanager"
  chmod +x "$DH/android-sdk/cmdline-tools/latest/bin/sdkmanager"
  touch "$DH/android-sdk/licenses/android-sdk-license"
  # (aapt2 is the fake one here, so that's what Gradle must be told to use.)
  printf 'android.aapt2FromMavenOverride=%s/aapt2\norg.gradle.jvmargs=-Xmx2g\n' "$DF" >"$DH/.gradle/gradle.properties"
  printf '# >>> droidforge: android-sdk >>>\n# <<< droidforge: android-sdk <<<\n' >"$DH/.bashrc"
  ln -s "$DF/devkit" "$DH/.local/bin/droidforge-devkit"
  ln -s "$DF/claude" "$DH/.local/bin/claude"
  echo 13.2 >"$WORK/debian_version"
  run_deb_doctor() {
    HOME="$DH" PATH="$DF:$PATH" DROIDFORGE_STATE_DIR="$DH/.local/state/droidforge" \
      DF_INSTALLED="$DEBIAN_ROOTFS/opt/droidforge" bash -c '
      . "$1/scripts/debian-provision.sh"
      AAPT2_PATH="$2/aapt2" DEBIAN_VERSION_FILE="$3"
      state_has devkit_hash || state_set devkit_hash "$(devkit_hash "$DF_INSTALLED/devkit")"
      deb_doctor' _ "$REPO" "$DF" "$WORK/debian_version" 2>&1
  }
  out=$(run_deb_doctor)
  [[ $out == *"@@doctor 0 0" ]] || printf '%s\n' "$out"
  eq "doctor (Debian): all good" "@@doctor 0 0" "$(tail -n1 <<<"$out")"
  check "doctor (Debian): shows dev kit result" grep -q "reaches this device" <<<"$out"

  rm "$DH/android-sdk/licenses/android-sdk-license"
  printf 'android.aapt2FromMavenOverride=/x86/aapt2\n' >"$DH/.gradle/gradle.properties"
  touch "$DH/devkit-broken"
  printf '{"mcpServers": {}}' >"$DH/.claude.json"
  # pip's leftovers in the installed copy don't make the dev kit look outdated.
  mkdir -p "$DEBIAN_ROOTFS/opt/droidforge/devkit/build/lib"
  echo x >"$DEBIAN_ROOTFS/opt/droidforge/devkit/build/lib/extra.py"
  out=$(run_deb_doctor)
  eq "doctor (Debian): 4 problems, 1 caution" "@@doctor 4 1" "$(tail -n1 <<<"$out")"
  check "doctor: license fix" grep -q "license hasn't been accepted" <<<"$out"
  check "doctor: wrong aapt2 named" grep -q "/x86/aapt2" <<<"$out"
  check "doctor: dev kit output shown" grep -q "No device" <<<"$out"
  check "doctor: mcp add fix" grep -q "claude mcp add --scope user droidforge" <<<"$out"
  eq "doctor changes nothing" "android.aapt2FromMavenOverride=/x86/aapt2" "$(cat "$DH/.gradle/gradle.properties")"
  check "doctor: no license written" not test -e "$DH/android-sdk/licenses/android-sdk-license"

  # Setups from before M6 point Gradle at Debian's aapt2: the doctor says so...
  printf 'android.aapt2FromMavenOverride=%s\n' "$OLD_AAPT2_PATH" >"$DH/.gradle/gradle.properties"
  check "doctor: old Debian aapt2 named" grep -q "still uses Debian's older aapt2" <<<"$(run_deb_doctor)"
  # ...and setup switches it to Termux's without asking (stdin closed), keeping a backup.
  HOME="$DH" bash -c '. "$1/scripts/debian-provision.sh"; deb_gradle_properties' _ "$REPO" </dev/null >/dev/null 2>&1
  eq "setup: old aapt2 switched to Termux's" "$AAPT2_PATH" "$(prop_get "$DH/.gradle/gradle.properties" android.aapt2FromMavenOverride)"
  check "setup: backup kept" compgen -G "$DH/.gradle/gradle.properties.droidforge-backup-*" >/dev/null
  # An outdated sample app is set aside (not deleted) before the new template is copied.
  mkdir -p "$DH/droidforge-hello/app"
  echo "old" >"$DH/droidforge-hello/app/build.gradle"
  HOME="$DH" bash -c '. "$1/scripts/debian-provision.sh"; deb_prepare_sample' _ "$REPO" >/dev/null 2>&1
  check "sample: old one set aside" compgen -G "$DH/droidforge-hello.old-*/app/build.gradle" >/dev/null
  check "sample: new template copied" cmp -s "$REPO/templates/hello-java/app/build.gradle.kts" "$DH/droidforge-hello/app/build.gradle.kts"
  HOME="$DH" bash -c '. "$1/scripts/debian-provision.sh"; deb_prepare_sample' _ "$REPO" >/dev/null 2>&1
  eq "sample: an up-to-date one is kept" "1" "$(compgen -G "$DH/droidforge-hello.old-*" | wc -l)"
  # A path the user set themselves is only changed after asking ("n" keeps it).
  printf 'android.aapt2FromMavenOverride=/my/aapt2\n' >"$DH/.gradle/gradle.properties"
  HOME="$DH" bash -c '. "$1/scripts/debian-provision.sh"; deb_gradle_properties' _ "$REPO" <<<"n" >/dev/null 2>&1
  eq "setup: user's own aapt2 kept when declined" "/my/aapt2" "$(prop_get "$DH/.gradle/gradle.properties" android.aapt2FromMavenOverride)"

  # doctor.sh adds the Debian counts to its own and hides the marker line.
  (
    . "$REPO/doctor.sh"
    DOCTOR_PROBLEMS=1 DOCTOR_CAUTIONS=0
    dr_debian_checks printf 'one\n@@doctor 2 3\n' >"$WORK/dr.out"
    echo "$DOCTOR_PROBLEMS $DOCTOR_CAUTIONS" >>"$WORK/dr.out"
  )
  eq "doctor.sh adds Debian counts" $'one\n3 3' "$(cat "$WORK/dr.out")"
  ( . "$REPO/doctor.sh"; dr_debian_checks false >/dev/null; echo "$DOCTOR_PROBLEMS" >"$WORK/dr.out" )
  eq "doctor.sh: Debian checks that stop count as a problem" "1" "$(cat "$WORK/dr.out")"
fi

# doctor.sh in a fake Termux: no ADB device, Debian not installed.
if [[ -f $REPO/doctor.sh ]]; then
  FT="$WORK/fake-termux" && mkdir -p "$FT/bin" "$FT/usr" "$FT/adb"
  printf '#!/usr/bin/env bash\n[[ $1 == ro.build.version.sdk ]] && echo 37 || echo 17\n' >"$FT/bin/getprop"
  printf '#!/usr/bin/env bash\nprintf "install ok installed"\n' >"$FT/bin/dpkg-query"
  chmod +x "$FT/bin/"*
  out=$(PREFIX="$WORK/com.termux/files/usr" PATH="$FT/bin:$PATH" FAKE_ADB_DIR="$FT/adb" \
    DROIDFORGE_STATE_DIR="$FT/state" TERMUX_APK_RELEASE=GITHUB bash "$REPO/doctor.sh" 2>&1)
  eq "doctor.sh exit code with problems" "1" "$?"
  check "doctor.sh: ADB fix" grep -qF "Then run: bash $REPO/scripts/termux-setup.sh adb" <<<"$out"
  check "doctor.sh: Debian missing" grep -q "Debian isn't installed" <<<"$out"
  check "doctor.sh: summary" grep -q "problem(s) (marked ✗)" <<<"$out"
  out=$(PREFIX=/usr bash "$REPO/doctor.sh" 2>&1)
  if [[ -f /etc/debian_version ]]; then  # e.g. Ubuntu in CI: it checks Debian's half only
    check "doctor.sh on Debian checks Debian's half" grep -q "only Debian's half is checked" <<<"$out"
  else
    check "doctor.sh outside Termux says where to run it" grep -q "Run this in the Termux app" <<<"$out"
  fi
fi

# --- 7. Shell and dev kit agree ------------------------------------------------
check "dev kit default adb port matches versions.env" \
  grep -q "adb_server_port: str = \"$DEVKIT_ADB_SERVER_PORT\"" "$REPO/devkit/droidforge_devkit/config.py"
check "dev kit venv path matches" grep -q "DEVKIT_VENV=\"\$HOME/\$DEVKIT_VENV_DIR\"" "$REPO/scripts/debian-provision.sh"

printf '\n%d passed, %d failed\n' "$pass" "$fail"
((fail == 0))
