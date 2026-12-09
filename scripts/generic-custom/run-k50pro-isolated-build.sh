#!/usr/bin/env bash
# K50 Pro only: protect the hosted Runner from FULL LTO memory pressure.
# The actual build runs as the original uid/gid, with unchanged compiler flags.
set -euo pipefail

plan() {
  local mem_kib="$1" swap_kib="$2" gib=1048576 max high swap
  [[ "$mem_kib" =~ ^[0-9]+$ && "$swap_kib" =~ ^[0-9]+$ ]] || return 2
  # Reserve >= 2.5 GiB physical RAM and >= 4 GiB available swap for the host.
  max=$(( (mem_kib - 2621440) / gib ))
  high=$((max - 1))
  swap=$(( (swap_kib - 4194304) / gib ))
  (( swap <= 28 )) || swap=28
  (( max >= 10 && high >= 9 && swap >= 20 )) || {
    echo "::error::K50PRO_SCOPE_INSUFFICIENT_RESOURCES" >&2; return 1;
  }
  printf '%s %s %s\n' "$((high * 1073741824))" "$((max * 1073741824))" "$((swap * 1073741824))"
}

if [[ "${1:-}" == --plan ]]; then
  [[ $# == 3 ]] || exit 2
  plan "$2" "$3"
  exit
fi

if [[ "${1:-}" == --inside ]]; then
  shift
  [[ $# -ge 9 ]] || exit 2
  uid="$1"; gid="$2"; cwd="$3"; high="$4"; max="$5"; swap="$6"; unit="$7"; logs="$8"
  shift 8
  [[ "$(id -u)" == "$uid" && "$(id -g)" == "$gid" && "$(pwd -P)" == "$cwd" ]] || {
    echo "::error::K50PRO_SCOPE_EXECUTION_IDENTITY_MISMATCH"; exit 1;
  }
  cg="$(awk -F: '$1=="0" {print $3}' /proc/self/cgroup)"
  [[ "$cg" == "/system.slice/$unit.scope" ]] || {
    echo "::error::K50PRO_SCOPE_MEMBERSHIP_MISMATCH"; exit 1;
  }
  cgdir="/sys/fs/cgroup$cg"
  for pair in "memory.high:$high" "memory.max:$max" "memory.swap.max:$swap"; do
    key="${pair%%:*}"; expected="${pair#*:}"
    [[ "$(cat "$cgdir/$key")" == "$expected" ]] || {
      echo "::error::K50PRO_SCOPE_LIMIT_MISMATCH $key"; exit 1;
    }
  done
  printf '%s\n' "$cg" > "$logs/k50pro-scope.path"
  echo "K50PRO_SCOPE_LIMITS=PASS high_bytes=$high max_bytes=$max swap_max_bytes=$swap"
  # Inner command deadline, independent from the retry action and Job deadline.
  rc=0
  timeout --signal=TERM --kill-after=30s 48m "$@" || rc=$?
  for key in memory.current memory.peak memory.events memory.swap.current memory.swap.peak memory.swap.events; do
    if [[ -r "$cgdir/$key" ]]; then
      echo "K50PRO_SCOPE_FINAL $key=$(tr '\n' ' ' < "$cgdir/$key")"
    fi
  done
  echo "K50PRO_ISOLATED_BUILD_EXIT=$rc"
  exit "$rc"
fi

[[ $# -ge 2 ]] || exit 2
logs="$(realpath "$1")"; shift
[[ -d "$logs" && "$(id -u)" != 0 ]] || exit 2
case "${K50PRO_PROFILE:-}" in baseline-layout-probe|joint-probe) ;; *) exit 2 ;; esac
[[ "${GITHUB_RUN_ID:-}" =~ ^[1-9][0-9]*$ && "${GITHUB_RUN_ATTEMPT:-}" =~ ^[1-9][0-9]*$ ]] || exit 2
[[ "$(stat -fc %T /sys/fs/cgroup)" == cgroup2fs ]] || {
  echo "::error::K50PRO_SCOPE_CGROUP_V2_REQUIRED"; exit 1;
}
command -v systemd-run >/dev/null
mem="$(awk '$1=="MemTotal:" {print $2}' /proc/meminfo)"
swap_free="$(awk '$1=="SwapFree:" {print $2}' /proc/meminfo)"
limits="$(plan "$mem" "$swap_free")"
read -r high max swap <<<"$limits"
uid="$(id -u)"; gid="$(id -g)"; cwd="$(pwd -P)"
unit="k50pro-build-$GITHUB_RUN_ID-$GITHUB_RUN_ATTEMPT-$K50PRO_PROFILE"
script="$(realpath "$0")"
rm -f "$logs/k50pro-scope.path"
# Scope name is unique to this run/attempt/profile. Never stop an existing unit.
if systemctl is-active --quiet "$unit.scope"; then
  echo "::error::K50PRO_SCOPE_ALREADY_ACTIVE"; exit 1
fi
cleanup() {
  local rc=$?
  trap - EXIT
  timeout --kill-after=5s 20s sudo -n systemctl stop "$unit.scope" >/dev/null 2>&1 || true
  exit "$rc"
}
trap cleanup EXIT
# Preserve the original build user, environment, cwd and PATH; only systemd
# scope creation uses root. No kernel compilation executes as root.
sudo -n -E systemd-run --scope --quiet --unit="$unit" \
  -p MemoryAccounting=yes -p "MemoryHigh=$high" -p "MemoryMax=$max" -p "MemorySwapMax=$swap" \
  -- sudo -n -E -u "#$uid" -g "#$gid" -- env "PATH=$PATH" "HOME=$HOME" \
     bash "$script" --inside "$uid" "$gid" "$cwd" "$high" "$max" "$swap" "$unit" "$logs" "$@"
