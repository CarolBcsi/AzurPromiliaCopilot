#!/usr/bin/env bash
# One game account, one device: whoever drives the device holds this lock.
#   dev_tools/device_lock.sh run <owner> [wait_minutes] -- <command...>
#                                        wait for the device, keep the lock alive while the command runs, release after
#   dev_tools/device_lock.sh acquire <owner> [wait_minutes]   wait until the device is free, then take it
#   dev_tools/device_lock.sh keep <owner> &                   keep a manual session alive until the lock is released
#   dev_tools/device_lock.sh touch <owner>
#   dev_tools/device_lock.sh release <owner>
#   dev_tools/device_lock.sh cancel <owner>                   leave the queue (the device is not needed any more)
#   dev_tools/device_lock.sh status
# A lock that was not touched for 30 minutes is considered abandoned. Prefer `run`, or start `keep` right after
# `acquire`: a session that forgets to touch loses the device to the next one in line while still driving it.
#
# Waiting costs nothing: start `acquire <owner> 115` as ONE background command (Bash run_in_background, timeout
# 7200000) and end your turn; you are woken when it returns. Never poll the lock, never use a Monitor for it.
# Waiters queue first come, first served. A waiter that stops (e.g. its background command hit the 2 h limit) keeps
# its place for 30 minutes: start `acquire` again and it continues from the same place. Only waiters that are
# actually waiting are served, so a stopped one never blocks the device.
set -uo pipefail
LOCK=${APC_DEVICE_LOCK:-/tmp/apc-device.lock.d}
QUEUE=${APC_DEVICE_QUEUE:-/tmp/apc-device.queue.d}
STALE=1800
TICKET_LIVE=${APC_TICKET_LIVE:-30}
TICKET_KEEP=1800
POLL=${APC_POLL:-5}
cmd=${1:-status}; owner=${2:-}
holder() { cat "$LOCK/owner" 2>/dev/null; }
age() { echo $(( $(date +%s) - $(stat -c %Y "$LOCK/owner" 2>/dev/null || echo 0) )); }
stale() {
  # Abandoned: owner not touched for STALE seconds. A lock without its owner file is a release (or an old-style
  # acquire) in progress: only stale once it stays like that for a minute
  [[ -d $LOCK ]] || return 1
  local now m
  now=$(date +%s)
  if [[ -e $LOCK/owner ]]; then
    m=$(stat -c %Y "$LOCK/owner" 2>/dev/null || echo "$now"); (( now - m > STALE )); return
  fi
  m=$(stat -c %Y "$LOCK" 2>/dev/null || echo "$now"); (( now - m > 60 ))
}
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
ticket_of() {
  # The oldest ticket of an owner, empty if none
  local f
  for f in "$QUEUE"/*; do [[ -e $f && ${f##*.} == "$1" ]] && { echo "$f"; return; }; done
}
first_in_line() {
  # Forget tickets kept for too long, then check whether $ticket is the oldest ticket of a waiter that is waiting now
  local now f a first=""
  now=$(date +%s)
  for f in "$QUEUE"/*; do
    [[ -e $f ]] || continue
    a=$(( now - $(stat -c %Y "$f" 2>/dev/null || echo 0) ))
    if (( a > TICKET_KEEP )); then rm -f "$f"; continue; fi
    (( a > TICKET_LIVE )) && continue
    [[ -z $first ]] && first=$f
  done
  [[ -z $first || $first == "$ticket" ]]
}
queue_list() {
  local now f a names=()
  now=$(date +%s)
  for f in "$QUEUE"/*; do
    [[ -e $f ]] || continue
    a=$(( now - $(stat -c %Y "$f" 2>/dev/null || echo 0) ))
    if (( a > TICKET_LIVE )); then names+=("${f##*.}(away $((a / 60))m)"); else names+=("${f##*.}"); fi
  done
  echo "${names[*]:-}"
}
acquire() {
  local deadline=$(( $(date +%s) + ${1:-60} * 60 ))
  mkdir -p "$QUEUE"
  ticket=$(ticket_of "$owner")
  [[ -n $ticket ]] || ticket="$QUEUE/$(date +%s%N).$owner"
  touch "$ticket"
  while true; do
    if [[ $(holder) == "$owner" ]]; then
      touch "$LOCK/owner"; rm -f "$ticket"; echo "already held by $owner"; return 0
    fi
    touch "$ticket"
    if first_in_line; then
      if take; then rm -f "$ticket"; echo "acquired by $owner"; return 0; fi
      if stale; then
        echo "stale lock of $(holder), taking over"; rm -rf "$LOCK"; continue
      fi
    fi
    if (( $(date +%s) >= deadline )); then
      echo "timeout, device held by $(holder); your place in the queue is kept for 30 min, run acquire again" >&2
      return 1
    fi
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
  cancel)
    [[ -n $owner ]] || { echo "owner required" >&2; exit 2; }
    mkdir -p "$QUEUE"; t=$(ticket_of "$owner"); [[ -n $t ]] && rm -f "$t"; echo "left the queue" ;;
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
    mkdir -p "$QUEUE"; ticket=""; first_in_line >/dev/null
    if [[ -d $LOCK ]]; then echo "held by $(holder), idle $(age)s; waiting: $(queue_list)"; else echo "free; waiting: $(queue_list)"; fi ;;
  *) sed -n 2,18p "$0"; exit 2 ;;
esac
