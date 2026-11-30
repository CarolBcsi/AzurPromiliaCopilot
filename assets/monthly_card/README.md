# Monthly Login Bundle

The actual 04:00 Asia/Shanghai login reward was captured on 2026-12-01 at
04:02:23: `monthly_reset_popup_1796068941728`, SHA-256
`7e4427c730e2c285a7bbd6a0c51edb39010d32d72b80d5bf20b1d4a156fc5ef8`.
It is an AUTO-GRANTED generic receipt, with red gems 90, stamina item 1, and
bread 20. There is no monthly title or claim button in this capture.

Eight traced visual anchors check title/prompt glyphs, all three icon payloads,
and all three quantity glyphs. White glyph cores are matched against local
contrast guards, not absolute backdrop colors. Icon masks exclude pale card
fill and transparent/antialiased edges; only the eroded saturated/dark payload
is compared. One-pixel alignment tolerance is bounded. Decorative crest crops
are references only, not gates. Five exact OCR lines additionally require
confidence >= 0.95. `anchors.json` records every source hash and crop box; the
documented safe lower blank area centers on (640, 640). No full private original
is copied into this repository.

Independent detection returns `page="login_reward_bundle"`,
`requires_login_context=True`, no monthly identity and no authorized dismissal.
`run_monthly_card(device, login_context=True)` may attribute that exact bundle
to the observed monthly login, confirm it twice, dismiss once at (640, 640),
then verify the next page twice. World completes startup; a known sign-in page
returns `pending_startup_continuation=True`, retaining the verified login-bundle
receipt for main to continue startup. This module never claims sign-in tiles.
The caller must actually have observed launch/title
entry; invoking the routine alone is not login evidence. Without context the
same frame is inert. Result semantics are `reward_kind="login_bundle"`,
`attribution="monthly_login_context"`, `auto_granted=True`,
`claimed_this_run=False`. The handler does not pretend to have claimed a reward.
Controller mock claim decisions test contracts only, not captured claim layouts.

## Live Evidence Limits

`runs/live-monthly.txt` contains the first failed live handler attempt. Its
report is unknown/unrecognized with no actions; its actual RGB frame was not
retained, so the exact failing anchor cannot be reconstructed. Raw-RGB checks
were backdrop-sensitive and have been replaced by glyph/payload masks; synthetic
backdrop tests are robustness probes, NOT additional real positive captures.

Generic recovery later dismissed the receipt in
`runs/20261130T202017-186246Z-wiekkcxu.json`. The subsequent capture
`monthly_current_retry_1796070235875` (SHA-256
`3d20e2017a318a4abd6e363b5e6e89c32a797cb105ab91b4081d9dd71573c7dd`)
is day-5 sign-in, NOT another monthly receipt. It is a monthly negative and a
startup continuation fixture. The observed flow is receipt -> sign-in -> world,
not an immediate world return. Live verification of the revised monthly detector
remains outstanding; it cannot be claimed from this one historical positive.

The generic weekly reward shell in `receipt_current` is real, but is NOT a
monthly receipt. Its title, lower dismissal prompt, and central crest crops are
tracked in `anchors.json`. Detection additionally checks exact title/prompt OCR
at confidence >= 0.95. It returns `page="reward_receipt"` with no monthly identity,
no completion proof, and no authorized input. The title alone never suffices.
Rebuild with `python assets/monthly_card/build_assets.py`; originals are read-only.

The private immutable `orders_ready_1796057274664` capture (SHA-256
`44b71fd87070d2ac4198d41d2195e4279fe7dd3668622d713376fc50425a7a07`)
shows an active subscription banner with 28 days and 3 hours remaining.
It is a negative example: the order board is not a monthly reward popup.

Main owns reboot, all live device actions, and the complete private originals.
The module owner only builds crops and runs offline OCR/replays. New layouts
must be captured before adding any new claim or dismissal control.

## Hook Contract

`detect_monthly_card(rgb)` is device-free and returns JSON-native evidence.
`run_monthly_card(device)` is the routine entry point required by main.
`handle_monthly_card(device, observed_frame=None, login_context=False)` needs only `screenshot`
and guarded `tap`. It does not import the device, launch/restart the game,
navigate menus, purchase, or call lifecycle recursively.

Invoke the hook on a current frame before accepting world/unknown in lifecycle.
Check `ok` first and stop on false. When `handled` is true, discard the stale
frame and poll again; when false, continue the existing lifecycle logic.
For the fast lifecycle callback, no popup means
`handled=False, ok=True, completed=False, verified=False` without more I/O.
For the routine entry point, two consecutive world observations complete the
check: `handled=False, ok=True, completed=True, verified=True`,
`reason="no_monthly_popup", final_page="world", absence_verified=True`.
Neither means the monthly reward is exhausted or already claimed:
`receipt_verified=False, claimed_this_run=False`. Unknown, title, and other
menus do not prove absence and cannot complete the routine check.

For a recognized monthly popup, `completed` and `verified` require a positive
monthly receipt, recorded separately as `receipt_verified=True`. A claim made
and verified in this invocation also sets `claimed_this_run=True`.
`ok` additionally requires safe continuation, including clearing a popup. Thus a
verified receipt that cannot be cleared can report completed/verified true but
ok false. A positively identified sign-in continuation is not such a failure:
it sets `dismissal_verified=True, pending_startup_continuation=True` and keeps
`final_page="sign_in"`; the caller must consume the continuation before treating
startup as world-ready. `evidence` contains states and actions, never raw account text.
`nextreset` is a strictly future timezone-aware ISO 8601 timestamp at 04:00 in
Asia/Shanghai, independent of the host timezone.

Main integration: `_routine_startup` supplies a bounded composite callback to
`GotoMain(popup_handler=...)`: monthly detection/handling first, then the shared
`rewards.handle_login_signin` on a fresh sign-in frame. Sign-in is also handled
when monthly is absent/disabled. Both options are respected independently.
It checks the current frame before generic recovery and wraps lifecycle's device
with a screenshot callback. Every operation delegates to the original guarded device. The
callback itself receives the original device, so confirmation cannot recurse.
The adapter records successful launch or a tap from a confirmed title frame
before supplying `login_context=True`; a preexisting generic receipt alone
does not supply context. This context is preserved in timeout diagnostics.
Handled frames are discarded; at most three known popup stages are consumed
before handing remaining known pages to the existing recovery router. Monthly
and sign-in receipts stay separate. Completed results are checkpointed only after
world readiness, with the original post-popup page and continuation evidence
retained. A deferred sign-in is never falsely checkpointed as complete. Failures
preserve the verified monthly receipt and never enter a second monthly claim.
This works with the existing lifecycle signature, without waiting for a startup
deadline or a cross-module callback API. Separately, lifecycle's default startup
budget is now 180 seconds; bounded loading/unknown timeouts are retryable
observations, not irreversible-action failures.

Reference: `/root/game-script-refs/StarRailCopilot/tasks/base/popup.py`,
`handle_monthly_card_reward`. Its claim/receipt separation is useful; its
coordinates and game-specific visual assets do not apply to Promilia.
