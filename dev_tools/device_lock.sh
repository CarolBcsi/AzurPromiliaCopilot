#!/usr/bin/env bash
# One game account, one device: whoever drives the device holds this lock.
#   dev_tools/device_lock.sh run <owner> [wait_minutes] -- <command...>
#                                        wait for the device, keep the lock alive while the command runs, release after
#   dev_tools/device_lock.sh acquire <owner> [wait_minutes]   wait until the device is free, then take it
#   dev_tools/device_lock.sh keep <owner> &                   keep a manual session alive until the lock is released
#   dev_tools/device_lock.sh touch <owner>
#   dev_tools/device_lock.sh release <owner>
#   dev_tools/device_lock.sh cancel <owner>                   leave the queue (the device is not needed any more)
#   dev_tools/device_lock.sh request <owner>                  ask for the device and return at once (no waiting process)
#   dev_tools/device_lock.sh dispatch [max_minutes]           the coordinator: wait until the device is free, take it for
#                                                             the first request, print "dispatched to <owner>"
#   dev_tools/device_lock.sh status
# A lock that was not touched for 30 minutes is considered abandoned. Prefer `run`, or start `keep` right after
# `acquire`: a session that forgets to touch loses the device to the next one in line while still driving it.
#
# Waiting: start `acquire <owner> 55` as ONE background command (Bash run_in_background, timeout 3600000) and end
# your turn; you are woken when it returns: with the lock, or on its 55 min limit, then start it again at once (the
# wake-up stays inside the 1 h prompt cache, cheaper than a cold wake after hours). Never poll, never use a Monitor.
# (`request` + the coordinator's `dispatch` also exist, but a dispatched agent wakes with a cold cache after a long
# wait and every dispatch costs a coordinator turn: use acquire.)
# Waiters queue first come, first served. A waiter that stops (e.g. its background command hit the 2 h limit) keeps
# its place for 30 minutes: start `acquire` again and it continues from the same place. Only waiters that are
# actually waiting are served, so a stopped one never blocks the device.
# Priorities: /tmp/apc-device.priority holds "owner tier" lines (lower tier first, default 5); an owner served in
# the last two hours waits a round (tier + 2), so the priority owners alternate with the others instead of starving them;
# every two hours of waiting take one tier off (aging), so a low tier is served within a few hours. A tier with a
# trailing "!" ("stroll 0!") is pinned: never the served penalty (what the owner said goes first, every time).
set -uo pipefail
LOCK=${APC_DEVICE_LOCK:-/tmp/apc-device.lock.d}
QUEUE=${APC_DEVICE_QUEUE:-/tmp/apc-device.queue.d}
STALE=1800
TICKET_LIVE=${APC_TICKET_LIVE:-120}
TICKET_KEEP=1800
PRIORITY=${APC_DEVICE_PRIORITY:-/tmp/apc-device.priority}
SERVED=${APC_DEVICE_SERVED:-/tmp/apc-device.served.d}
SERVED_PENALTY=${APC_SERVED_PENALTY:-7200}
AGING=${APC_AGING:-7200}
REQ=${APC_DEVICE_REQUESTS:-/tmp/apc-device.requests.d}
REQ_KEEP=${APC_REQ_KEEP:-43200}
DISPATCHER=${APC_DEVICE_DISPATCHER:-/tmp/apc-device.dispatcher}
DISPATCHER_LIVE=${APC_DISPATCHER_LIVE:-600}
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
request_of() {
  # The request of an owner, empty if none
  local f
  for f in "$REQ"/*; do [[ -e $f && ${f##*.} == "$1" ]] && { echo "$f"; return; }; done
}
dispatcher_alive() {
  # Requests only count while a dispatcher runs (touched in the last DISPATCHER_LIVE s)
  [[ -e $DISPATCHER ]] && (( $(date +%s) - $(stat -c %Y "$DISPATCHER" 2>/dev/null || echo 0) < DISPATCHER_LIVE ))
}
best_waiter() {
  # The ticket or request served next: lowest effective tier, then oldest; live acquire tickets and, while a
  # dispatcher runs, requests (they need no waiting process). Forgets old ones.
  local now f a best="" best_key="" key
  now=$(date +%s)
  for f in "$QUEUE"/*; do
    [[ -e $f ]] || continue
    a=$(( now - $(stat -c %Y "$f" 2>/dev/null || echo 0) ))
    if (( a > TICKET_KEEP )); then rm -f "$f"; continue; fi
    (( a > TICKET_LIVE )) && continue
    key=$(ticket_key "$f")
    if [[ -z $best_key || $key < $best_key ]]; then best_key=$key; best=$f; fi
  done
  if dispatcher_alive; then
    for f in "$REQ"/*; do
      [[ -e $f ]] || continue
      a=$(( now - $(stat -c %Y "$f" 2>/dev/null || echo 0) ))
      if (( a > REQ_KEEP )); then rm -f "$f"; continue; fi
      key=$(ticket_key "$f")
      if [[ -z $best_key || $key < $best_key ]]; then best_key=$key; best=$f; fi
    done
  fi
  echo "$best"
}
tier_of() {
  # Effective tier of an owner: its line in $PRIORITY (default 5), + 2 when it was served within $SERVED_PENALTY s;
  # a tier written with a trailing "!" (e.g. "stroll 0!") is pinned: no served penalty, the owner's top priority
  local o=$1 t=5 name value pin=
  if [[ -f $PRIORITY ]]; then
    while read -r name value _; do
      if [[ $name == "$o" && $value =~ ^([0-9]+)(!?)$ ]]; then t=${BASH_REMATCH[1]}; pin=${BASH_REMATCH[2]}; fi
    done < "$PRIORITY"
  fi
  if [[ -z $pin && -e $SERVED/$o ]] && (( $(date +%s) - $(stat -c %Y "$SERVED/$o" 2>/dev/null || echo 0) < SERVED_PENALTY )); then
    t=$(( t + 2 ))
  fi
  echo "$t"
}
effective_tier() {
  # tier_of, minus one for every $AGING s the ticket has waited, so nobody waits forever behind the priority owners
  local f=$1 name=${1##*/} t created
  t=$(tier_of "${f##*.}")
  created=$(( ${name%%.*} / 1000000000 ))
  t=$(( t - ($(date +%s) - created) / AGING ))
  (( t < 0 )) && t=0
  echo "$t"
}
ticket_key() {
  # Sort key of a ticket file: zero-padded effective tier, then the time it was taken
  local f=$1 name=${1##*/}
  printf '%03d.%s' "$(effective_tier "$f")" "${name%%.*}"
}
first_in_line() {
  # Whether $ticket comes first among the waiters (acquire tickets, and requests while a dispatcher runs)
  local best
  mkdir -p "$QUEUE" "$REQ"
  best=$(best_waiter)
  [[ -z $best || $best == "$ticket" ]]
}
queue_list() {
  # Waiters in the order they will be served (tier shown), away ones last
  local now f a lines=() away=()
  now=$(date +%s)
  for f in "$QUEUE"/*; do
    [[ -e $f ]] || continue
    a=$(( now - $(stat -c %Y "$f" 2>/dev/null || echo 0) ))
    if (( a > TICKET_LIVE )); then away+=("${f##*.}(away $((a / 60))m)"); continue; fi
    lines+=("$(ticket_key "$f") ${f##*.}[t$(effective_tier "$f")]")
  done
  local sorted=()
  if (( ${#lines[@]} )); then mapfile -t sorted < <(printf '%s\n' "${lines[@]}" | sort | cut -d' ' -f2); fi
  local reqs=()
  for f in "$REQ"/*; do [[ -e $f ]] && reqs+=("$(ticket_key "$f") ${f##*.}[t$(effective_tier "$f")]"); done
  local rsorted=()
  if (( ${#reqs[@]} )); then mapfile -t rsorted < <(printf '%s\n' "${reqs[@]}" | sort | cut -d' ' -f2); fi
  local line="${sorted[*]:-} ${away[*]:-}"
  (( ${#rsorted[@]} )) && line="$line; requests: ${rsorted[*]}$(dispatcher_alive || echo ' (no dispatcher)')"
  echo "$line" | sed 's/^ *//; s/^; //; s/ *$//'
}
dispatch() {
  # Take the free device for the first waiter if it is a request, print its owner. A live acquire waiter that comes
  # first takes it itself.
  local deadline=$(( $(date +%s) + ${1:-115} * 60 )) best
  mkdir -p "$QUEUE" "$REQ"
  while true; do
    touch "$DISPATCHER"
    if [[ -d $LOCK ]] && stale; then echo "stale lock of $(holder), taking over"; rm -rf "$LOCK"; fi
    if [[ ! -d $LOCK ]]; then
      best=$(best_waiter)
      if [[ -n $best && $best == "$REQ"/* ]]; then
        owner=${best##*.}
        if take; then rm -f "$best"; echo "dispatched to $owner"; return 0; fi
      fi
    fi
    if (( $(date +%s) >= deadline )); then echo "nothing dispatched"; return 3; fi
    sleep "$POLL"
  done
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
  if [[ $(holder) == "$owner" ]]; then
    mkdir -p "$SERVED"; touch "$SERVED/$owner"
    rm -rf "$LOCK"; echo released
  else
    echo "not held by $owner" >&2; return 1
  fi
}
case "$cmd" in
  acquire) [[ -n $owner ]] || { echo "owner required" >&2; exit 2; }; acquire "${3:-60}" ;;
  request)
    [[ -n $owner ]] || { echo "owner required" >&2; exit 2; }
    mkdir -p "$REQ"
    if [[ $(holder) == "$owner" ]]; then touch "$LOCK/owner"; echo "already held by $owner"; exit 0; fi
    t=$(request_of "$owner"); [[ -n $t ]] || t="$REQ/$(date +%s%N).$owner"; touch "$t"
    echo "requested; the coordinator dispatches the device to $owner and wakes you (queue: $(queue_list))" ;;
  dispatch) dispatch "${2:-115}" ;;
  keep) [[ $(holder) == "$owner" ]] || { echo "not held by $owner" >&2; exit 1; }; keep ;;
  touch) [[ $(holder) == "$owner" ]] && touch "$LOCK/owner" && echo ok || { echo "not held by $owner" >&2; exit 1; } ;;
  release) release ;;
  cancel)
    [[ -n $owner ]] || { echo "owner required" >&2; exit 2; }
    mkdir -p "$QUEUE" "$REQ"; t=$(ticket_of "$owner"); [[ -n $t ]] && rm -f "$t"
    t=$(request_of "$owner"); [[ -n $t ]] && rm -f "$t"; echo "left the queue" ;;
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
    mkdir -p "$QUEUE" "$REQ"; ticket=""; first_in_line >/dev/null
    if [[ -d $LOCK ]]; then echo "held by $(holder), idle $(age)s; waiting: $(queue_list)"; else echo "free; waiting: $(queue_list)"; fi ;;
  *) sed -n 2,18p "$0"; exit 2 ;;
esac
