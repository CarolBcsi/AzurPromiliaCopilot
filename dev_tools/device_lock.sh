#!/usr/bin/env bash
# One game account, one device: whoever drives the device holds this lock.
#   dev_tools/device_lock.sh run <owner> [wait_minutes] -- <command...>
#                                        wait for the device, keep the lock alive while the command runs, release after
#   dev_tools/device_lock.sh acquire <owner> [wait_minutes]   wait until the device is free, then take it
#   dev_tools/device_lock.sh keep <owner> &                   keep a manual session alive until the lock is released
#   dev_tools/device_lock.sh touch <owner>
#   dev_tools/device_lock.sh release <owner>
#   dev_tools/device_lock.sh status
# A lock that was not touched for 30 minutes is considered abandoned. Prefer `run`, or start `keep` right after
# `acquire`: a session that forgets to touch loses the device to the next one in line while still driving it.
set -uo pipefail
LOCK=/tmp/apc-device.lock.d
STALE=1800
cmd=${1:-status}; owner=${2:-}
holder() { cat "$LOCK/owner" 2>/dev/null; }
age() { echo $(( $(date +%s) - $(stat -c %Y "$LOCK/owner" 2>/dev/null || echo 0) )); }
acquire() {
  local deadline=$(( $(date +%s) + ${1:-60} * 60 ))
  while true; do
    if mkdir "$LOCK" 2>/dev/null; then echo "$owner" > "$LOCK/owner"; echo "acquired by $owner"; return 0; fi
    if [[ $(holder) == "$owner" ]]; then touch "$LOCK/owner"; echo "already held by $owner"; return 0; fi
    if (( $(age) > STALE )); then echo "stale lock of $(holder), taking over"; rm -rf "$LOCK"; continue; fi
    (( $(date +%s) < deadline )) || { echo "timeout, device held by $(holder)" >&2; return 1; }
    sleep 15
  done
}
keep() { while [[ $(holder) == "$owner" ]]; do touch "$LOCK/owner"; sleep 60; done; }
release() {
  if [[ $(holder) == "$owner" ]]; then rm -rf "$LOCK"; echo released; else echo "not held by $owner" >&2; return 1; fi
}
case "$cmd" in
  acquire) [[ -n $owner ]] || { echo "owner required" >&2; exit 2; }; acquire "${3:-60}" ;;
  keep) [[ $(holder) == "$owner" ]] || { echo "not held by $owner" >&2; exit 1; }; keep ;;
  touch) [[ $(holder) == "$owner" ]] && touch "$LOCK/owner" && echo ok || { echo "not held by $owner" >&2; exit 1; } ;;
  release) release ;;
  run)
    [[ -n $owner ]] || { echo "owner required" >&2; exit 2; }
    shift 2; wait_minutes=60
    if [[ ${1:-} != "--" ]]; then wait_minutes=$1; shift; fi
    [[ ${1:-} == "--" ]] && shift
    acquire "$wait_minutes" || exit 1
    keep & keeper=$!
    "$@"; code=$?
    kill "$keeper" 2>/dev/null
    release
    exit $code ;;
  status)
    if [[ -d $LOCK ]]; then echo "held by $(holder), idle $(age)s"; else echo free; fi ;;
  *) sed -n 2,9p "$0"; exit 2 ;;
esac
