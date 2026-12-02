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
# Waiters queue: first come, first served. Each waiting `acquire` holds a ticket it refreshes on every poll; a ticket
# not refreshed for 2 minutes belongs to a waiter that gave up and is dropped.
set -uo pipefail
LOCK=${APC_DEVICE_LOCK:-/tmp/apc-device.lock.d}
QUEUE=${APC_DEVICE_QUEUE:-/tmp/apc-device.queue.d}
STALE=1800
TICKET_STALE=120
POLL=5
cmd=${1:-status}; owner=${2:-}
holder() { cat "$LOCK/owner" 2>/dev/null; }
age() { echo $(( $(date +%s) - $(stat -c %Y "$LOCK/owner" 2>/dev/null || echo 0) )); }
take() {
  # Atomic: rename a prepared lock dir into place, it fails while the lock exists
  local tmp
  tmp=$(mktemp -d "$LOCK.new.XXXXXX") || return 1
  echo "$owner" > "$tmp/owner"
  if mv -T "$tmp" "$LOCK" 2>/dev/null; then
    # mv replaces an empty dir: lost the race against an old-style mkdir that has not written its owner yet
    [[ $(holder) == "$owner" ]] && return 0
  fi
  rm -rf "$tmp"; return 1
}
first_in_line() {
  # Drop tickets of waiters that stopped polling, then check whether $ticket is the oldest
  local now f first=""
  now=$(date +%s)
  for f in "$QUEUE"/*; do
    [[ -e $f ]] || continue
    if (( now - $(stat -c %Y "$f" 2>/dev/null || echo 0) > TICKET_STALE )); then rm -f "$f"; continue; fi
    [[ -z $first ]] && first=$f
  done
  [[ -z $first || $first == "$ticket" ]]
}
queue_list() {
  local f names=()
  for f in "$QUEUE"/*; do [[ -e $f ]] && names+=("${f##*.}"); done
  echo "${names[*]:-}"
}
acquire() {
  local deadline=$(( $(date +%s) + ${1:-60} * 60 ))
  mkdir -p "$QUEUE"
  ticket="$QUEUE/$(date +%s%N).$owner"
  touch "$ticket"
  trap 'rm -f "$ticket"' EXIT
  while true; do
    if [[ $(holder) == "$owner" ]]; then
      touch "$LOCK/owner"; rm -f "$ticket"; echo "already held by $owner"; return 0
    fi
    touch "$ticket"
    if first_in_line; then
      if take; then rm -f "$ticket"; echo "acquired by $owner"; return 0; fi
      if [[ -d $LOCK ]] && (( $(age) > STALE )); then
        echo "stale lock of $(holder), taking over"; rm -rf "$LOCK"; continue
      fi
    fi
    (( $(date +%s) < deadline )) || { rm -f "$ticket"; echo "timeout, device held by $(holder)" >&2; return 1; }
    sleep "$POLL"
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
    trap - EXIT
    keep & keeper=$!
    "$@"; code=$?
    kill "$keeper" 2>/dev/null
    release
    exit $code ;;
  status)
    mkdir -p "$QUEUE"; ticket=""; first_in_line >/dev/null
    if [[ -d $LOCK ]]; then echo "held by $(holder), idle $(age)s; waiting: $(queue_list)"; else echo "free; waiting: $(queue_list)"; fi ;;
  *) sed -n 2,13p "$0"; exit 2 ;;
esac
