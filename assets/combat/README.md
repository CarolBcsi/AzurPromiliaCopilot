# Combat Integration

`module.combat` runs registered native-auto stages with explicit configuration.
It can select observed stage/difficulty controls but never changes teams,
presses attack, swipes, buys resources,
revives, blindly retries an input, or treats an existing A rank as a new victory.
No device access occurs during import, capability checks or image recognition.

## Current Evidence

- `crisis_ready_1796057704106`: selected first stage, difficulty III / LV.50,
  blue tickets 2/5, separate yellow counter 8/10, one blue ticket reward cost.
  Solo challenge is (1065, 647); the top-right back control is only an anchor.
- `crisis_solo_1796057788478`: same stage/difficulty, blue tickets 2/5,
  one-ticket reward cost, Start Commission at (1060, 671).
- `crisis_arena_1796057945368` and `crisis_approach_1796057991115`: front beacon
  centered at x640, distances 15m and 13m, investigation objective 0/1.
- Earlier movement/companion-damage probes are historical only. They are NOT
  proof of native auto. All live profiles use `entry_mode="native_auto"`:
  enable the primary toggle at (1233,44) once if observed OFF, then require
  the explicit automatic-battle label in two frames. Native auto approaches
  the beacon itself; no joystick or swipe is requested by this entry path.
- `crisis_progress_1796058275080` is CHALLENGE FAILED, not victory. Exit is
  (450,577), then loading/world. Never press the adjacent re-challenge button.
  The observed level-50 attempt with team levels 30/48/50 failed. It did not
  consume the blue reward ticket: the later ready screen still has 2/5.
- III has no observed win. `combat_capabilities("crisis_wind_iii")` continues
  to report missing victory; no repeat loop is enabled for that failed stage.
- `crisis_tier2_1796058529464` is a DIFFERENT stage, difficulty II / LV.30,
  with a yellow ticket cost. It must never inherit the III/blue configuration.
- `crisis_herbs_1796058572769` and `crisis_herbs_solo_1796058617071` identify
  `crisis_herbs_ii`: the second named stage, difficulty II / LV.30, gold tickets
  8/10, cost 1 at reward. Existing S rank is historical only. The tier selector
  (59,192) and row (337,232) have guarded selectors in the stage registry.
  This profile does not inherit the III arena or beacon path.
- `herbs_battle_1796059278146`: current-enemy objective (no wave counter),
  damage 8045, idle label at 08:03. A stage transition alone is not victory.
- `native_auto_panel_1796059360857`: boss introduction cutscene with AUTO/SKIP.
  Both are passive recognition anchors, never battle toggles or tappable controls.
- `crisis_skip_confirm_1796059402589`: auto-collection settings popup, OFF
  selected, with 1x/2x/3x choices. It is not an auto-battle toggle. The underlying
  battle shows the automatic-battle label and a level-30 boss. The damage number
  is partly covered, so the reader does not report a guessed background value.
  The gear at (1180,44) opens collection settings; (1029,263) closes them.
  These are NOT the primary auto toggle at (1233,44). The gear and popup close
  are not exposed for input. Popup detection always stops and leaves the
  current collection setting untouched. Reward claims remain explicit controls,
  not native auto-collection settings.
- `herbs_boss_1796059668892`: actual postbattle chest is positive victory and
  receipt-eligible evidence, without requiring a CHALLENGE SUCCESS banner.
  Cost is one gold ticket, current count 8/10, multiplier explicitly 1. Only
  the confirmed `claim_reward` control (995,535) is authorized, once.
- `crisis_claimed_1796059708926`: four-second settlement countdown and reward
  objective. Then `crisis_final_1796059803151` is MVP. The observed blank tap
  (640,664) advances MVP to `crisis_result_1796059945755` (score), and another
  verified blank tap advances to `crisis_reward_exit_1796059990102` (receipt).
  Receipt requires the actual stage/difficulty, completion gold star, rewards
  label, 600 coins, 24 leaves and Back (1124,647). The 10:22 result is valid;
  neither optional time target nor the animated grade/score gates success.
- `crisis_after_return_1796060304750`: same II herb stage, gold 7/10 and blue
  still 2/5. The shifted selected-II badge has its own captured anchor variant.
- Commission-hub navigation includes daily resources and weekly remnants. Their
  stage definitions are populated from main's incoming captures, not invented.
- Silver II is verified: catalog `daily_resource_catalog_ready_1796066830060`,
  setup `daily_silver_setup_1796066846449`, arena `daily_silver_arena_1796066888018`,
  OFF companion-damage probe `daily_silver_swipe_probe_1796067021275`, explicit
  ON `daily_silver_auto_enabled_1796067137044`, reward chest
  `daily_silver_retry_progress_1796067270112`, direct result
  `daily_silver_settlement_1796067396258`, and returned catalog
  `daily_silver_return_verified_1796067450336`. Cost 30 stamina, 15500 coins,
  native-auto time 00:28. Claim (995,535), wait for result, Back (800,668).
  No MVP advances and never the adjacent retry control. The late-auto failure
  remains a regression, not a reason to retry automatically.

`anchors.json` records original capture names, SHA-256 digests and crop boxes.
The builder verifies the private full 1280x720 originals before producing small
UI-only crops. No UID/account region, full screenshot or fabricated battle asset
is included. Rebuild with:

```sh
.venv/bin/python assets/combat/build.py ../state/script-assets
```

## API

```python
from module.combat import CombatConfig, stage_registry, run_combat

config = CombatConfig(
    stage_id="crisis_herbs",  # or exact registry ID crisis_herbs_ii
    difficulty=2,
    progress_key=weekly_row_key,
    max_runs=2,
    resource_cap=2,
    reserve=0,
    multiplier=1,
    navigate=True,
    fight_timeout=1200,
    state_timeout=900,
    cutscene_timeout=120,
    stall_timeout=30,
)
report = run_combat(device, config, recheck_progress=recheck_weekly)
```

`max_fights` remains a compatibility alias for `max_runs`; conflicting values
are rejected. There is no artificial stage/run-count/resource-cap ceiling.
`progress_key=None` means completion by verified run count and resource readback,
without an activity callback. Otherwise the supplied row determines completion.
`navigate=True` uses `navigate_from_world(device, config)` before ready checks;
it calls recovery's `route_to(..., "menu")` then the registry's guarded controls.
An already selected stage avoids navigation. `navigate=False` preserves the old
caller-owned selection behavior. The navigation helper never starts combat.

`stage_registry()` is the config-generation contract. Current exact IDs include
`daily_silver_ii` / `NativeAutoDailySilverII` and `crisis_herbs_ii` /
`NativeAutoCrisisHerbsII` (supported), `crisis_wind_iii` /
`NativeAutoCrisisWindIII` (missing victory), and the independent weekly fragment
`weekly_remnant_darkflame_ii` / `NativeAutoWeeklyRemnantDarkflameII` (native auto
not observed, unsupported). Each entry provides `stage_key`,
`stage`, `mode`, `difficulty`, `supported_difficulties`, `supported_multipliers`,
`resource`, `cost`, `config_group`, `supported`, `reason`, `missing`,
`default_enabled=False`, `default_schedule`, `schedule_choices`, and
`unavailable_reason`. All currently advertise multiplier `[1]`. The config type
accepts 1/2/3 for future registered choices; a mismatch with the actual reward
selection never claims at the wrong multiplier. An unobserved selector reports
`multiplier_selection_not_observed`, not permission to use auto-collection.

Device needs `screenshot() -> uint8 RGB (720,1280,3)` and `tap(x,y)`.
The existing `PromiliaDevice` meets this contract. The default hold adapter uses
the existing `module.touch.hold_joystick(device, dx, dy, seconds)` lazily; tests
can inject `hold_joystick(device, *, dx, dy, seconds)`. This implements the verified
direct touch hold and release in `finally`, even if transport fails. The calibrated
forward request is `(dx=0, dy=-80, seconds=2)` from center `(200,533)`; existing
joystick swipes are NOT a substitute. No core/scheduler edits are made here.
OCR uses `module.ocr.recognize`; optional test clocks are `sleep` and `monotonic`.

`prepare_combat(device, config)` deliberately performs ONLY the observed entry
and native-auto enable/verify sequence, returning a pending handoff. It requires
ready/setup and reserves at most one attempt. Native auto owns marker approach.
The handoff is not a verified run and must not be adopted as a victory later.

`recheck_weekly(device)` must freshly observe the exact configured activity row,
without starting combat or claiming. With `navigate=False`, restore the same
ready/setup screen; with `navigate=True`, the engine restores it after the read.
It is called before the first fight and after every verified victory/exit:

```python
return {
    "key": weekly_row_key,
    "period": weekly_reset_period,
    "current": observed_current,
    "total": observed_total,
    "verified": True,
    "evidence": {"row": observed_row_evidence},
}
```

Do not pass cached progress or a callback that declares completion from taps.
Period changes, missing/unchanged/regressing progress and mismatched resources
stop repetition. This callback owns navigation; combat independently checks
fresh stage/resource frames again after the callback. Starting on an old result
or mid-fight screen is rejected rather than adopted.

`resource_cap` counts pessimistic reservations per attempted fight, not guessed
actual spending. Tickets are charged on reward collection, not battle entry.
Non-regenerating tickets require an exact one-cost decrease before another
fight. Stamina uses the actual pre-claim balance, explicit cost and reward
receipt, plus a bounded regeneration allowance: at most two points and no more
than ceil(elapsed seconds / 120). This is a conservative audit bound, not a
claimed game regeneration rate. The actual Silver readback 251 -> 222 after a
30-cost claim is accepted with one regenerated point. `attempts`, `victories`, `resource_reserved` and
`resource_spent_verified` remain separate. Victory
needs two current matching result frames after two explicit automatic-battle
status frames were observed. Neither idle nor companion damage proves auto.
Every control needs two consistent frames; launch/hold/finish are sent once.
Without explicit auto-active evidence, stalled damage/waves stops after
`stall_timeout` (default 30s, configurable up to 900s). With current confirmed
automatic battle active, static damage is tolerated up to `state_timeout`
(default 900s), still bounded by the absolute fight deadline. A recognized
cutscene pauses the stall clock only for its bounded
`cutscene_timeout` (default 120s, configurable up to 900s). The absolute
`fight_timeout` (default 1200s, configurable up to 3600s) includes approach,
loading, cutscenes and OCR, and is never extended by a pause. The displayed
210/300-second optional objectives are not fight deadlines. No random
attacks or camera/path exploration are permitted. Known defeat allows only its
verified exit to world and then stops. Revive/purchase, unknown screens and
transport errors produce no recovery, retry or dismiss input.

`ok=True, completed=False, verified=False` means known pending work (missing
calibration, fight cap or resource cap), not completion. Only a fresh completed
weekly row can complete a progress-key job; count-based jobs require all requested
victories, receipts, and resource readbacks. `evidence.states/actions/progress` retains
verification history without raw screenshots or unrelated OCR text.

Live autonomous acceptance on 2026-12-01: Silver II completed a whole run without
operator input, including a 30-stamina claim and return to the catalog. Report
`20261130T211004-781469Z-jsext8fc.json` records `runs_verified`, one victory, and
the actual pre-claim/readback balance `177 -> 147`. Wall time was 229.753 seconds.
This verifies this stage, not every registered or future dungeon.

## Remaining Calibration

II victory, one-ticket claim, countdown, MVP, score, receipt, exit and resource
readback are calibrated from the actual success and II is enabled for replay.
The caller must still supply fresh weekly rechecks when configured;
neither victory nor spent tickets alone certify weekly completion. New stages
need their own selected difficulty, resource, approach and result calibration.

## Registry Schema

`profiles.json` is the stage registry, not a hardcoded two-stage engine. Entries
can `extends` another entry; dictionaries merge recursively, arrays replace,
and `null` removes an inherited field. Stage/resource identity, scene anchors,
OCR boxes, objectives, cost parsing, navigation and result transitions are data.
An inherited state must be overridden when its stage text/layout differs.

Fragments in `assets/combat/*/*.json` may be keyed `profiles*.json` or
`anchors*.json`, or envelopes with top-level `profiles` / `anchors`. Duplicate
IDs are errors. Anchor `file` paths resolve relative to the fragment directory.
Weekly fragments have separate ownership and are loaded without modifying them.
Secondary `limits.<name>` declares total, cost, charge_at and semantics
(`remaining` or `used`); state-level limits add the OCR box. Entry/claim/readback
check each limit independently. Missing setup/claim evidence is not copied from
an older screen, and cannot authorize a limit-consuming input.

- Identity: `stage_key`, `stage`, `mode`, `difficulty`, `config_group`, `schedule`,
  `resource`, `cost`, `supported_multipliers`, `native_auto_verified`.
- States: at least `ready`, `setup`, `battle`, `victory`, plus the profile's
  `completion_states`. Each has independent `anchors`, optional
  `anchor_alternatives`, `absent_anchors`, literal `lines`, and named `controls`.
- Resource: `box`, `format` (`progress` or `integer`), optional expected `total`,
  `allow_overflow`, `cost_box`, optional full-match `cost_pattern` with one number
  group, `multiplied_cost`. `charge_at` is `reward` or `entry`.
- Battle: `objective_text` or `objective_pattern` (wave count in group 1), and
  optional `damage_box`. No damage counter is required when the explicit native
  auto-active status is available. Single-enemy objectives use `waves=None`.
- Navigation: a route from `navigation.json` plus stage `selectors`. Controls
  need a page/anchor guard and one unique literal OCR target; duplicates stop.
- Approach: optional bounded marker hold. Modes that start battle immediately
  omit it. No path finding or camera exploration is performed.
- Settlement: `settlement_flow` declares claim, observed automatic states,
  ordered one-time advances, receipt, exit and destinations. Optional
  `multiplier_selection` declares open/menu/choice controls only after observed.

Known UI failures return `reason`, `debug.last_page`, last action and evidence
indices. Adapter failures also report `error_type`, without leaking exception
messages. Source frames older than `max_frame_age` (default 10s) cannot authorize
input. Tests label synthetic mode/transition fixtures explicitly; they are not
live success evidence.

Offline replay tests use explicitly synthetic observations to verify safety and
sequencing only. They are not evidence that a live fight or native auto worked.
