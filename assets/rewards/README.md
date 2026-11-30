# Reward Recognition Evidence

Integration: `module.rewards.run_mail_rewards(device)` and
`module.rewards.run_daily_sign_in(device)` call `ensure_world` and return
JSON-safe `ok`, `completed`, `verified`, `human_takeover`, `reason`, `before`,
`after`, `final_page`, and `evidence` (lifecycle, states, actions). Task identifiers
are `mail_rewards` and `daily_sign_in`. Callers must stop on `ok=False`.
`detect_rewards(rgb)` is a pure offline detector. Tests use injected no-op sleep
and a replay clock; production uses real time. No scheduler files are modified.

Only small UI crops and a claimed-tick mask are exported. Full native originals
remain immutable in the private capture store. `anchors.json` records the source
capture, SHA-256 and exclusive-right/bottom crop coordinates. Rebuild offline:

```sh
PYTHONDONTWRITEBYTECODE=1 .venv/bin/python assets/rewards/build_assets.py ../state/script-assets
```

Mail captures `mail_1796056636902` and `mail_all_claimed_1796056659741` show the
same already-claimed state, not a successful claim transition: total 1/1000,
unread 0, selected first row, one reward with a green tick, and dark Claim All.
No-click completion is restricted to this positively recognized single-mail,
single-attachment layout. Other counts and missing/ambiguous controls fail closed.

Button detection follows upstream's separate positive state checks, not a
missing-button heuristic: see StarRailCopilot `tasks/freebies/mail.py`
(`CLAIM_ALL` versus `CLAIM_ALL_DONE`) and AzurLaneAutoScript
`module/freebies/mail_white.py` (`image_color_count`). Colour thresholds are
local Promilia measurements, not copied from those games: dark Claim All fill
is approximately RGB 50,52,55; enabled white command pills on the same captured
page are approximately 255,255,255 with dark lettering. Enabled Claim All has
not yet been captured; its style branch is tested by synthetic recolouring and
does not establish successful collection. Delete controls are never targets.

No reward-popup selector is authorized by these two captures. An unknown popup
after a claim stops the controller without a dismissal or a success result.

## Seven-Day Sign-In

`events_menu_1796056693944` / `event_return_1796056867341` show the events guide.
The verified route is menu (909,36), Seven-Day Sign-In's Go (1141,370), then
Gifts From the Stars. `signin_ready_1796056775015` and
`seven_signin_1796056895533` show days 01-04 grey with checkmarks and days 05-07
white. They supply UI artwork, not an execution date or required progress value.
Recognition requires the content name by visual crop and real OCR and all seven
numbered labels. A reusable white tick mask, built from shared strokes across
the four different captured rewards, is checked at EVERY tile. Grey plus tick
means claimed; white without tick means future. Any contiguous claimed prefix
from zero through seven is supported; gaps, missing numbers, and ambiguous
colours/checks are unknown. Original per-day tick crops remain reference assets,
not day-specific execution rules. Recomposition tests exercise every prefix.

Entry auto-grants eligible rewards. The controller only navigates, then waits a
bounded sampling window for prefix changes or a transient receipt; it never
clicks future tiles. Exact high-confidence eligible/today-claimed labels are
reported separately, never inferred from dialogue or a missing button. Receipt
recognition requires an exact reward heading, an explicit close prompt, and
visible text contrast. Receipt detection authorizes waiting only: no receipt
dismissal has been captured. A persistent popup stops without further input.

Return semantics:

- `status=auto_claimed`: increasing prefix, or receipt followed by claimed tiles.
- `status=today_claimed`: explicit current-day claimed label and claimed tiles.
- `status=all_claimed`: all seven numbered tiles positively claimed.
- `status=deferred_until_reset`: stable partial prefix, no recognized eligible
  claim; `ok=True`, `verified=True`, `completed=False`, `retryable=True`.

`claimed_prefix`, `all_claimed`, and `claimed_this_run` distinguish observed
progress from collection in this invocation. Partial runs also return
`deferred_until_reset=True` and `next_reset_at` for the next 04:00 China reset.
The caller schedules that next run; this module does not register automations or
change scheduler files. Clock/date only sets the next reset, never eligibility.
No date-specific allowlist or captured-prefix completion shortcut is used.

`signin_claim_1796056805801` is an item-detail dialog opened by day 05, NOT a
reward popup. It is a negative fixture and never authorizes a dismissal.
Closing sign-in (1237,36) must return to events; only a confirmed events page
can then be closed on the route back to the world HUD.
