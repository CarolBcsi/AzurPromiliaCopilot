# Activity Evidence

`anchors.json` records the exact original capture and crop coordinates (xyxy).
`build.py STORE` verifies each original's SHA-256 before extracting tiny UI crops.
Full 1280x720 originals remain immutable in the private script-assets store;
neither full captures nor account identifiers belong in these assets.

The live operator confirmed the five blue daily boxes are open/claimed and the
first two gold weekly boxes are open/claimed. The remaining three weekly boxes
are closed/locked. Weekly chest 40 additionally has a reward-preview capture
with three green item checks. These samples authorize recognizing those states,
not inferring an unseen claimable chest state or dismissing an unknown dialog.
`reward_notice` comes from `activity_verify_current_1796064750879` (weekly
60/100). Its red exclamation marker at reward 60 authorizes the known box
center only when the current points meet that threshold. Marker contour and
red pixels must both match; other boxes may still be unknown. A claim requires
an open box or the checked reward preview afterward, not just disappearance
of the marker or a sent tap.
After a claim only, a reward title plus the explicit blank-area close prompt
in the known title/footer regions permits one footer tap. The receipt is not
claim proof: the box or row must still be read back. Unknown popups receive no
input; the actual claim-popup capture remains a live verification follow-up.

Daily and weekly guards require the selected tab and the bright close control,
matching local contours rather than translucent backgrounds. List content,
counters, row statuses and reward
state are read separately. Missing OCR or incomplete list coverage is not a
successful completion.

## Caller Contract

`run_activity(device, "daily" | "weekly", claim=True, return_world=True)` takes
one serial-bound adapter after lifecycle has ensured world, or an existing
activity page. It uses `screenshot()`, `tap(x, y)`, and
`swipe(x1, y1, x2, y2, duration_ms)`; swipes stay within the list and retain
overlapping rows. An optional `scroll(direction)` callback supports replay.
`claim=False` inventories only, without tapping any claim buttons. Passing
`return_world=False` leaves the activity page open after a successful read.

The JSON-native result has independent `read_ok`, `done`, and `ok` flags.
`read_ok` means a complete verified inventory, including incomplete tasks;
`done` and `ok` additionally require 100/100, all five rewards verified claimed,
and no unclaimed task reward. A failed return to world clears `done` and `ok`.
`pending` retains all incomplete or unclaimed tasks even when daily reaches
100. `requirements` records missing points, rewards, and verification work.
`tasks`, `states`, and `actions` retain the field evidence and verified changes.
An unchanged list is not an end-of-list signal: top and bottom scrollbar
observations and overlapping rows must agree. No reference task count or
thumb-derived row count is imposed; tasks can change. Partial or unreadable
interior rows still prevent complete coverage.

Transitions poll raw screenshots for up to 12 seconds and tolerate the source
page while it is leaving. OCR runs after page confirmation, without requiring
identical evidence, confidence, coordinates or animated reward states on two
frames. Reports retain elapsed times for each observation and action. Claims
that sort a task to the bottom remain pending until that actual claimed row is
read later in the bounded sweep. Points alone never verify the row claim.
Verified claimed boxes survive visual flicker within the same run; points or
task regressions stop the run for reset/re-observation. An eligible unknown
box can be inspected once at its known center, never retried blindly.

The decorated `ActivityTask.daily()` and `.weekly()` entrypoints raise Alasio's
`RequestHumanTakeover` with this JSON for every `ok=False` outcome. The caller
owns lifecycle, persistence, reset windows, and scheduling; this module does
not change configuration or treat a pending weekly read as completed work.
