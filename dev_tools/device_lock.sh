#!/usr/bin/env bash
# One game account, one device: whoever drives the device holds this lock.
#   dev_tools/device_lock.sh acquire <owner> [wait_minutes]   wait until the device is free, then take it
#   dev_tools/device_lock.sh touch <owner>                    keep a long session alive
#   dev_tools/device_lock.sh release <owner>
#   dev_tools/device_lock.sh status
# A lock that was not touched for 20 minutes is considered abandoned.
set -euo pipefail
LOCK=/tmp/apc-device.lock.d
STALE=1200
cmd=${1:-status}; owner=${2:-}
age() { echo $(( $(date +%s) - $(stat -c %Y "$LOCK/owner" 2>/dev/null || echo 0) )); }
case "$cmd" in
  acquire)
    [[ -n $owner ]] || { echo "owner required" >&2; exit 2; }
    deadline=$(( $(date +%s) + ${3:-60} * 60 ))
    while true; do
      if mkdir "$LOCK" 2>/dev/null; then echo "$owner" > "$LOCK/owner"; echo "acquired by $owner"; exit 0; fi
      if [[ $(cat "$LOCK/owner" 2>/dev/null) == "$owner" ]]; then touch "$LOCK/owner"; echo "already held by $owner"; exit 0; fi
      if (( $(age) > STALE )); then echo "stale lock of $(cat "$LOCK/owner" 2>/dev/null), taking over"; rm -rf "$LOCK"; continue; fi
      (( $(date +%s) < deadline )) || { echo "timeout, device held by $(cat "$LOCK/owner" 2>/dev/null)" >&2; exit 1; }
      sleep 15
    done ;;
  touch)
    [[ $(cat "$LOCK/owner" 2>/dev/null) == "$owner" ]] && touch "$LOCK/owner" && echo ok || { echo "not held by $owner" >&2; exit 1; } ;;
  release)
    if [[ $(cat "$LOCK/owner" 2>/dev/null) == "$owner" ]]; then rm -rf "$LOCK"; echo released; else echo "not held by $owner" >&2; exit 1; fi ;;
  status)
    if [[ -d $LOCK ]]; then echo "held by $(cat "$LOCK/owner" 2>/dev/null), idle $(age)s"; else echo free; fi ;;
  *) sed -n 2,7p "$0"; exit 2 ;;
esac
