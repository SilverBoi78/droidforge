# shellcheck shell=bash
# droidforge shared helpers.
#
# This file is SOURCED (not run) by setup.sh, scripts/termux-setup.sh and
# scripts/debian-provision.sh. It must work in both Termux's bash and Debian's
# bash, and only uses coreutils, grep, sed and awk.

[[ -n "${_DROIDFORGE_LIB:-}" ]] && return 0
_DROIDFORGE_LIB=1

# ---------------------------------------------------------------------------
# Output
# ---------------------------------------------------------------------------
if [[ -t 1 && -z "${NO_COLOR:-}" ]]; then
  _B=$'\033[1m' _D=$'\033[2m' _R=$'\033[31m' _G=$'\033[32m' _Y=$'\033[33m' _C=$'\033[36m' _N=$'\033[0m'
else
  _B='' _D='' _R='' _G='' _Y='' _C='' _N=''
fi

DROIDFORGE_STATE_DIR="${DROIDFORGE_STATE_DIR:-${XDG_STATE_HOME:-$HOME/.local/state}/droidforge}"
DROIDFORGE_LOG="${DROIDFORGE_LOG:-$DROIDFORGE_STATE_DIR/setup.log}"

# Append a timestamped line to the log file. Never fails.
_log() {
  mkdir -p "$(dirname "$DROIDFORGE_LOG")" 2>/dev/null || return 0
  printf '%s %s\n' "$(date '+%Y-%m-%d %H:%M:%S')" "$*" >>"$DROIDFORGE_LOG" 2>/dev/null || true
}

_step_n=${_STEP_OFFSET:-0}  # doctor.sh continues its numbering inside Debian
part() { _step_n=0; printf '\n%s=== %s ===%s\n' "$_B" "$*" "$_N"; _log "PART $*"; }
step() { _step_n=$((_step_n + 1)); printf '\n%s%d. %s%s\n' "$_B" "$_step_n" "$*" "$_N"; _log "STEP $_step_n $*"; }
say()  { printf '   %s\n' "$*"; }
info() { printf '   %s%s%s\n' "$_D" "$*" "$_N"; _log "INFO $*"; }
ok()   { printf '   %s✓%s %s\n' "$_G" "$_N" "$*"; _log "OK $*"; }
warn() { printf '   %s!%s %s\n' "$_Y" "$_N" "$*" >&2; _log "WARN $*"; }

# die "what went wrong" ["what to do next" ...]  — print a friendly error and exit.
die() {
  printf '\n   %s✗ %s%s\n' "$_R" "$1" "$_N" >&2
  _log "FAIL $1"
  shift
  local line
  for line in "$@"; do printf '     → %s\n' "$line" >&2; done
  printf '     (Details are logged in %s)\n' "$DROIDFORGE_LOG" >&2
  exit 1
}

# doctor.sh: checks that report a problem and go on (they never exit).
DOCTOR_PROBLEMS=0 DOCTOR_CAUTIONS=0
# bad "what's wrong" ["how to fix it" ...]
bad() {
  DOCTOR_PROBLEMS=$((DOCTOR_PROBLEMS + 1))
  printf '   %s✗%s %s\n' "$_R" "$_N" "$1"
  _log "BAD $1"
  shift
  local line
  for line in "$@"; do printf '     → %s\n' "$line"; done
}
# caution "something that may cause trouble" ["what to do" ...]
caution() {
  DOCTOR_CAUTIONS=$((DOCTOR_CAUTIONS + 1))
  printf '   %s!%s %s\n' "$_Y" "$_N" "$1"
  _log "CAUTION $1"
  shift
  local line
  for line in "$@"; do printf '     → %s\n' "$line"; done
}

# ---------------------------------------------------------------------------
# Questions (all read from stdin; the prompt goes to stderr)
# ---------------------------------------------------------------------------

# _read_line VAR "prompt"
_read_line() {
  local __line
  if ! IFS= read -r -p "$2" __line; then
    printf '\n' >&2
    die "No answer received (input was closed)." "Run the script directly in Termux, not through a pipe."
  fi
  printf -v "$1" '%s' "$__line"
}

# ask_yes_no "Question?" [y|n]  — returns 0 for yes, 1 for no. Enter = the default.
ask_yes_no() {
  local def="${2:-n}" hint ans
  if [[ $def == y ]]; then hint='[Y/n]'; else hint='[y/N]'; fi
  while true; do
    _read_line ans "   ${_C}?${_N} $1 $hint "
    ans="$(printf '%s' "$ans" | tr '[:upper:]' '[:lower:]' | tr -d '[:space:]')"
    [[ -z $ans ]] && ans=$def
    case $ans in
      y | yes) _log "ASK $1 → yes"; return 0 ;;
      n | no) _log "ASK $1 → no"; return 1 ;;
    esac
    say "Please type y or n."
  done
}

# pause_for_user ["message"]  — wait for Enter.
pause_for_user() {
  # shellcheck disable=SC2034  # the answer itself isn't used
  local dummy
  _read_line dummy "   ${_C}→${_N} ${1:-Press Enter to continue.} "
}

# ask_value VAR "prompt" REGEX ["hint shown on bad input"]  — spaces are removed.
ask_value() {
  local __ans
  while true; do
    _read_line __ans "   ${_C}?${_N} $2 "
    __ans="${__ans//[[:space:]]/}"
    if [[ $__ans =~ $3 ]]; then
      printf -v "$1" '%s' "$__ans"
      return 0
    fi
    say "${4:-That does not look right. Please try again.}"
  done
}

# ---------------------------------------------------------------------------
# Small utilities
# ---------------------------------------------------------------------------
have() { command -v "$1" >/dev/null 2>&1; }

# pkg_installed NAME  — is this dpkg package installed? (works in Termux and Debian)
pkg_installed() { dpkg-query -W -f='${Status}' "$1" 2>/dev/null | grep -q 'ok installed'; }

# Remembered answers/progress, one small file per key, so re-runs can skip steps.
_state_file() { printf '%s/%s' "$DROIDFORGE_STATE_DIR" "$1"; }
state_set() { mkdir -p "$DROIDFORGE_STATE_DIR" && printf '%s\n' "${2:-done}" >"$(_state_file "$1")"; }
state_get() { local f; f=$(_state_file "$1"); if [[ -f $f ]]; then head -n1 "$f"; fi; }
state_has() { [[ -f $(_state_file "$1") ]]; }
state_rm() { rm -f "$(_state_file "$1")"; }

# backup_file FILE  — copy FILE next to itself with a timestamp. Prints the backup path.
backup_file() {
  [[ -f $1 ]] || return 0
  local bak
  bak="$1.droidforge-backup-$(date +%Y%m%d-%H%M%S)"
  cp -p "$1" "$bak" && printf '%s\n' "$bak"
}

# download URL DEST  — download with retries; DEST only appears when complete.
download() {
  local tmp="$2.part"
  if ! curl -fL --retry 3 --retry-delay 2 --progress-bar -o "$tmp" "$1"; then
    rm -f "$tmp"
    return 1
  fi
  mv "$tmp" "$2"
}

# check_sha1 FILE EXPECTED / check_sha256 FILE EXPECTED
check_sha1() { printf '%s  %s\n' "$2" "$1" | sha1sum -c --status 2>/dev/null; }
check_sha256() { printf '%s  %s\n' "$2" "$1" | sha256sum -c --status 2>/dev/null; }

# ---------------------------------------------------------------------------
# Config files
# ---------------------------------------------------------------------------

# prop_get FILE KEY  — value of a KEY=VALUE line (Java .properties style), or nothing.
prop_get() {
  [[ -f $1 ]] || return 0
  awk -v k="$2" '
    { i = index($0, "="); if (i == 0) next
      key = substr($0, 1, i - 1); gsub(/^[ \t]+|[ \t]+$/, "", key)
      if (key == k) { val = substr($0, i + 1); gsub(/^[ \t]+|[ \t]+$/, "", val); found = 1 } }
    END { if (found) print val }' "$1"
}

# prop_set FILE KEY VALUE  — replace KEY's line (all copies) with one KEY=VALUE, or append it.
prop_set() {
  local file=$1 key=$2 val=$3 tmp
  mkdir -p "$(dirname "$file")"
  [[ -f $file ]] || : >"$file"
  tmp=$(mktemp "$file.XXXXXX")
  KEY="$key" VAL="$val" awk '
    BEGIN { k = ENVIRON["KEY"]; v = ENVIRON["VAL"] }
    { i = index($0, "=")
      if (i > 0) { key = substr($0, 1, i - 1); gsub(/^[ \t]+|[ \t]+$/, "", key)
        if (key == k) { if (!done) { print k "=" v; done = 1 }; next } }
      print }
    END { if (!done) print k "=" v }' "$file" >"$tmp"
  mv "$tmp" "$file"
}

# Marked blocks, so we can find (and later remove) what droidforge added to a file.
_block_begin() { printf '# >>> droidforge: %s >>>' "$1"; }
_block_end() { printf '# <<< droidforge: %s <<<' "$1"; }

# has_block FILE NAME
has_block() { [[ -f $1 ]] && grep -qxF "$(_block_begin "$2")" "$1"; }

# add_block FILE NAME CONTENT  — append a marked block (caller checks has_block first).
add_block() {
  local file=$1 sep=''
  mkdir -p "$(dirname "$file")"
  # Start on a new line if the file doesn't end with one.
  if [[ -s $file && -n $(tail -c1 "$file") ]]; then sep=$'\n'; fi
  printf '%s%s\n%s\n%s\n' "$sep" "$(_block_begin "$2")" "$3" "$(_block_end "$2")" >>"$file"
}

# ---------------------------------------------------------------------------
# droidforge-specific helpers (need scripts/versions.env loaded)
# ---------------------------------------------------------------------------

# find_debian_rootfs  — print the Debian rootfs path as seen from Termux, or return 1.
# proot-distro has used two layouts over time, so check both.
find_debian_rootfs() {
  local base="${PREFIX:-/data/data/com.termux/files/usr}" d
  for d in "$base/$DEBIAN_ROOTFS_NEW" "$base/$DEBIAN_ROOTFS_OLD"; do
    if [[ -f $d/etc/debian_version ]]; then
      printf '%s\n' "$d"
      return 0
    fi
  done
  return 1
}

# mdns_ports SERVICE  — read `adb mdns services` output on stdin and print the
# port of every entry for SERVICE (e.g. _adb-tls-connect._tcp), one per line.
# Example input line:  adb-R52W123-AbCdEf	_adb-tls-connect._tcp	192.168.1.20:37865
mdns_ports() {
  awk -v s="$1" '
    index($0, s) { for (i = 1; i <= NF; i++) if ($i ~ /:[0-9]+$/) {
      n = split($i, a, ":"); if (!seen[a[n]]++) print a[n]; break } }'
}

# redact  — filter for text people share: hides local IP addresses and the device's
# ADB ID (adb-<serial>-<random>), keeps ports and everything else.
redact() {
  sed -E \
    -e 's/([0-9]{1,3}\.){3}[0-9]{1,3}/x.x.x.x/g' \
    -e 's/adb-[A-Za-z]*[0-9][A-Za-z0-9]*-[A-Za-z0-9]+/adb-XXXX/g'
}

# install_hash DIR  — fingerprint of what setup.sh copies into Debian (/opt/droidforge), so
# doctor.sh can tell whether the clone was updated (git pull) without running setup.sh again.
# DIR is the repo or the copy; both have the same layout. Local junk (venvs, caches, and the
# build/ folder pip leaves in the dev kit's source when setup installs it) is ignored.
install_hash() {
  (
    cd "$1" 2>/dev/null || exit 0
    {
      printf '%s\0' scripts/lib.sh scripts/versions.env scripts/debian-provision.sh
      find templates devkit \( -name .venv -o -name __pycache__ -o -name '*.egg-info' \
        -o -name .pytest_cache -o -name build \) -prune -o -type f -print0 2>/dev/null
    } | LC_ALL=C sort -z | xargs -0 sha256sum 2>&1 | sha256sum | cut -c1-16
  )
}

# sdk_package_dir "platforms;android-34"  → platforms/android-34
sdk_package_dir() { printf '%s\n' "${1//;//}"; }
