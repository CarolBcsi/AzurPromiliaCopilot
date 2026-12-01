# Home Food

`module.home_food` feeds verified owned whole stacks. Cooking, recipe selection,
queue starts and cooked-output collection belong to `home_production`; this
actor does not describe that separate implementation as unavailable. No ADB,
lifecycle, scheduler or shared configuration ownership lives here.

## API

```python
from module.home_food import FoodConfig, run_home_food

report = run_home_food(
    device,
    progress=saved_progress,
    checkpoint=persist_progress,
    config=FoodConfig(
        automatic_refill=True,
        max_units=1,
        max_actions=1,
        target_ratio=0.05,
    ),
)
```

The actor also accepts injectable `sleep`, timezone-aware `now`, and
`return_world` (default True). It navigates verified world/menu/hub/table pages
and returns to world after a bounded successful pass. Unknown pages stop input.

Reports use the home envelope: `task`, `ok`, `status`, `completed`, `verified`,
`human_takeover`, `reason`, `pending`, `locked`, `deferred`, `next_run`, `serial`,
`final_page`, `progress`, and `evidence`. `fed` contains verified transfer
receipts; `cooked` stays empty because cooking is owned elsewhere.

An incomplete refill is `pending`, not complete just because one feed succeeded.
When enabled but short of eligible food, `pending` contains a feeding entry with
`reason=insufficient_eligible_food` and `dependency=home_production`.
`food.production_dependency` identifies that owner without claiming a queue state
or automatically invoking production. Disabled refill and unreadable food remain
separate reasons. The caller owns scheduling at `next_run`.

## Policy And Input Safety

`FoodConfig` defaults are unchanged:

- `automatic_refill=False`, `target_ratio=0.8`, `target_satiety=None`. An explicit
  nonnegative integer `target_satiety` overrides the ratio and is capped at capacity.
- `allowed_items=("bread",)`; other captured identities are `red_mushroom`,
  `blueberry`, `green_fruit`, and `apple`. Fruit is not selected by default.
- `food_reserve_per_item=0`. Any positive reserve disallows a whole-stack feed.
- `max_stack=100`, `max_units=20` total units per pass, `max_actions=1`.
- `max_batch=1` is retained for the pure cooking arithmetic helper; it does not
  imply a partial-feed control or grant this actor ownership of cooking.

The final `HomeFood` integration maps `Enabled`, `TargetSatiety` (500),
`FoodReserve` (0), and `MaxUnits` (100) to `automatic_refill`, `target_satiety`,
`food_reserve_per_item`, and `max_units`. Set `max_stack=MaxUnits`, keep
`allowed_items=("bread",)` and `max_actions=1`. A zero unit or stack budget
returns `status=disabled` without screenshots, navigation or consumption; it
does not claim verified completion. An unresolved intent instead remains blocked
and intact, also without input.

A single item-card tap transfers the ENTIRE owned stack immediately. There is
no quantity dialog. The actor never uses one-click add, table-minus, purchases,
or inferred partial quantities. A stack must fit the remaining unit budget,
stack limit and storage capacity. A target ratio is not permission to exceed
those limits. Reconciliation charges an unresolved transfer against the resumed
pass's unit/action limits before any new transfer can be considered.

Page identity requires independent exact OCR and stable control-glyph evidence.
Owned item identity uses masked item artwork, with independently read counts and
satiety values. Inventory positions are re-read after transfers because cards
shift left. World/background pixels are not authorization templates.

Each consumptive input requires two fresh agreeing pre-input observations.
Frames older than ten seconds, including after a slow checkpoint save, stop
input. A transfer succeeds only when two subsequent agreeing observations show
the exact satiety increase, selected stack removal and unchanged remaining
item identities/counts. Passive food consumption that obscures the exact delta
leaves the transfer uncertain; it never triggers another feed.

## Durable Progress

The mandatory checkpoint callback receives a detached JSON progress dictionary
and must persist it synchronously before returning. Missing, asynchronous,
rejected or failed persistence prevents consumption. Progress is version 1,
scoped by `task=home_food` and device serial, with `in_flight` and, after success,
`last_receipt`. Keep it under the `home_food` actor in the caller's ledger.

Intent is saved BEFORE input. Lost tap acknowledgements and uncertain save
results retain intent. Restart can reconcile independently verified AFTER
evidence but cannot repeat an unresolved transfer. Receipt-save failures also
retain the intent. Do not clear it merely to retry a failed run.

## Evidence And Tests

Main owns ADB and all live captures. Complete original 1280x720 screenshots
remain immutable in the private capture store. `anchors.json` records source
capture IDs, SHA-256 digests and crop coordinates; `build.py` verifies originals
and generates only masked control/item assets, zeroing unused pixels.

Captured replay fixtures include the empty opening frame (not ready), ready
table at `25/12400`, a manual 21-bread whole-stack transfer to `550/12400`, shifted
remaining inventory, and the settled hub return. Main subsequently reported a
successful live actor pass from `150` to `175`: one bread removed, remaining
counts `81/428/2/454` unchanged, world return verified, and `last_receipt`
persisted in the routine SQL ledger. Offline replay tests cover that one-unit
policy separately; they do not themselves operate a device.

Focused tests also cover ownership reporting, unit/action budgets, restart
reconciliation without repeat, checkpoint failures before/after input, stale
frames, wrong titles, moving backgrounds, dimmed/mirrored/wrong-size frames,
and unknown overlays. Run:

```sh
.venv/bin/python -m pytest -q tests/test_home_food.py
.venv/bin/ruff check module/home_food.py tests/test_home_food.py assets/home_food/build.py
```
