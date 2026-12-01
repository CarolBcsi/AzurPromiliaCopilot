# Home Task Integration

The implementation is `module.home_tasks`. It has no ADB, subprocess, lifecycle,
core/config or scheduler dependencies. It only calls the supplied device's
`screenshot`, `tap`, and (for trade coverage) `swipe` methods. All coordinates
and page templates are native 1280x720. Tiny receipt counters may be magnified
for OCR only; inputs and click coordinates are never portrait-scaled.

## API

```python
from module.home_tasks import run_home_maintenance, run_home_trade

report = run_home_trade(
    device,
    progress=saved_progress,       # None for a genuinely new run
    checkpoint=persist_progress,  # synchronous, durable save; errors stop input
    max_orders=1,                 # default 4, maximum 8
    return_world=False,           # default True
)
```

Maintenance accepts the same arguments except `max_orders`, `max_scrolls`, and
`scroll`, and adds `collect_interval` (seconds, default 1800).
Both support injectable `sleep` and timezone-aware `now` for offline replay.
Trade optionally takes `scroll(direction)` and `max_scrolls` (default 12).
Otherwise it uses `device.swipe` with the observed board gesture.
`detect_home(rgb)` is read-only and uses `module.ocr.recognize`.
`food_state(counter)` returns stock, capacity, deficit, and no-refill policy.

Both reports contain `ok`, `status`, `completed`, `verified`, `pending`,
`locked`, `deferred`, `next_run` (timezone-aware ISO timestamp), `reason`,
`progress`, `evidence`, and `final_page`. `ok=True` means the bounded pass ran
and verified its actions, NOT that all home work is complete. Pending materials
and unverified production/refill workflows keep `completed=False`. Never mark
these reports complete merely because the Python function returned normally.
`retryable=True` with pending work requests another pass at `next_run`, not the
next daily reset. Keep these timers when integrating with a daily task ledger.

`coverage == ["bottom", "top"]` remains compatible with the routine adapter.
It now means both physical paper margins were observed during bounded scanning,
not that controls matched two hardcoded y coordinates. `coverage_detail` records
the basis and number of observed views. The header order count is diagnostic;
its OCR, delayed updates, or mismatch never veto a verified individual order.

The caller must persist progress per device/account and pass it back on every
run, including after a process restart. The checkpoint callback is invoked
BEFORE a collect/submit tap and after receipt/reconciliation. Without a durable
callback, the returned progress still supports repeated calls, but a process
crash cannot preserve intent. Do not discard an uncertain `in_flight` entry to
retry a failed action. Resetting it requires operator reconciliation.
The checkpoint schema is version 2. Version-1 idle/collection state migrates
automatically; uncertain version-1 fulfillment stops for reconciliation instead
of discarding its old fixed-slot intent. New fulfillment checkpoints preserve
the selected card and neighboring paper bounds so restart recovery can find
the right viewport without repeating submission.

## Verified Actions

- World menu `(60,46)` -> home entry `(373,648)` -> independently titled hub.
- Left basket `(320,431)` is a STATIC collect-all entry for production,
  cooking, and farming. It remains visible after collection. One due click is
  verified by the harvest receipt AND positive OCR output quantities, not icon
  disappearance or the receipt title alone. A persisted cooldown is saved before
  input and prevents repeated collection, including after interrupted receipt
  handling. Skipping a not-yet-due collection does not push its deadline forward.
  No speculative ranch-basket click.
- Harvest receipt closes at `(1231,130)`. The observed automatic level-up modal
  dismisses at `(1130,646)`. Neither action purchases an upgrade.
- Order entry `(961,625)`. Board scrolling `(980,536)` -> `(980,250)` reveals
  lower cards. Card bounds come from the paper pixels, and titles, counters and
  controls are associated inside each detected card. Clipped cards are deferred
  until fully visible. Only one complete material counter, agreeing on two fresh
  frames, sufficient owned stock, exact submit text, and a gold button authorize
  fulfillment. An unrelated unreadable card does not block a verified order.
  No refresh, purchase, refill, or acquisition links are reachable.
- A submitted order must remove its physical paper card and raise the coin
  balance, while all neighboring paper bounds remain in the SAME viewport.
  This proof is checked on two frames. A count decrement alone, coin growth
  alone, OCR disappearance, or scrolling to hide the card is insufficient.
  The captured honey submission is verified despite its still-lagging count.
- Low food (captured 25/11800 after level-up) is reported without refilling.
  The receipt readout distinguishes production, cooking, and farming quantities
  and records a timestamp; it is visible-output evidence, not a complete queue
  inventory. Collecting cooked output does not imply it was fed to the table.
  Production queue starts, recipe selection/costs, feeding, and ranch collection
  remain explicitly deferred because their panels/transitions are not captured.
  Locked order labels are distinct from insufficient materials.

Collection checks use their preserved deadline; trade rechecks within 30 minutes
or the OCR refresh countdown, whichever is earlier. Missing countdowns use a
bounded same-day recheck, never an assumed daily reset. Shortages return pending
data and allow verified exit to the hub and world.

The caller owns lifecycle entry/restart. A recognized hub, receipt, upgrade,
or order panel can be resumed directly without blind BACK or restart input.
Unrecognized dialogs, changed layout, invalid checkpoints, transport errors,
unreadable required action evidence, or uncertain fulfillment stop without
retrying a mutation. Individual unreadable cards are reported as deferred.

## Assets And Verification

`anchors.json` records each source capture name, SHA-256, and exact crop box.
`build.py STORE` verifies immutable native originals and regenerates only the
small account-free UI assets here. Full originals stay in the private capture
store, never in this directory. Tests verify hashes and replay actual captures
when that store and the optional pinned OCR installation are available.
Tests include the unchanged source captures, shifted paper rows, delayed/missing
header counts, two-counter ambiguity, checkpoint failures, deadline preservation,
restart reconciliation, static baskets, harvest quantities, and verified exits.

Harvest section bands and counter footers are located from native pixels, then
read with focused line OCR. Header identity must match a supported category;
every detected footer in each visible section must have a positive integer.
The result records `header_box` and `counter_boxes` alongside live quantities.
The coverage remains `visible_items_only`: clipped rows and content below the
scroll viewport are not inferred. No whole-panel numeric OCR or fixed reward
value authorizes dismissal. Receipt checkpoint rejection, asynchronous callbacks,
and save failures prevent closing and preserve the original pending intent.

The dynamic-layout regression source is the private immutable capture
`home_harvest_full_goal_1796123500000`, SHA-256
`b95af35f4017f67cec0f6b453031a1e34e0dbc32fd16cc0ab972671e52e10294`.
Its gold section bands span `(250,237,1030,255)` and `(250,372,1030,391)`;
focused header boxes are `(596,235,685,259)` and `(596,370,685,395)`.
The farming footers lie at y=337..353; gathering footers at y=472..488 and
y=569..585. The bottom gathering row is clipped. These coordinates document
the source, not a hardcoded section order or counter value. Earlier animated
production/cooking/farming captures remain covered by the same geometry reader.

```sh
.venv/bin/python assets/home/build.py ../state/script-assets
.venv/bin/python -m pytest -q tests/test_home_tasks.py
```
