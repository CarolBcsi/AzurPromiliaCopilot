# Routine integration

`module/routine.py` defines `Routine(config, device).run()`, decorated with both
`@alasio_task('DailyRoutine')` and `@alasio_task('WeeklyRoutine')`.
Select the period using `config.task`. By default the scheduler enters the world
before calling the routine. For actor-aware resume, set the class attribute
`Routine.manages_lifecycle = True`: the routine can reconcile a recognized actor panel directly, and call
`config.routine_startup()` when normal world entry is needed. Unknown UI still
requires guarded recognition, never generic back/confirm input. No map
diagnostic counts toward daily or weekly completion.

Cold/reset startup is always completed by main before handing off, even when
`manages_lifecycle` is true. Same-period in-flight actor panels remain available
for actor-aware reconciliation without forced world recovery.

## Reset startup

Before daily work, main records a reset-startup intent keyed by serial and China
daily period. A running client receives at most one force-stop request for that
period. A stopped client is cold-started without an unnecessary force-stop.
The intent is committed before the device call, so lost acknowledgement or a
worker crash cannot cause repeated restarts. An unconfirmed stop is a bounded
retry/cooldown, never a successful restart. No emulator restart is involved.
Weekly work does not independently restart the game; Monday still uses 04:00.

`config.routine_reset_restart` carries this state; `startup_complete` means
world entry was verified, NOT that any reward was claimed. A failed reset launch
resumes startup without repeating the reset force-stop. Crash recovery observes
the stopped process and relaunches on the next bounded attempt.

`module.monthly_card.run_monthly_card(device)` must return an observed
`ok/completed/verified/evidence` receipt. When a monthly popup prevents normal
startup, main calls that handler and re-verifies world entry. Verified receipts
are immediately checkpointed and supplied in `config.routine_startup_results`.
Routine should consume these receipts (or same-period verified monthly progress)
rather than re-claiming an already closed popup. Missing/unobserved monthly
rewards are never proved by the reset flag. The routine owns the required
manifest and must honor MonthlyCard/BattlePass enable switches.

## Shared settings

Both routines bind `config.RoutineSettings` to the same DailyRoutine config row.

Opt-in `HomeFood`, `HomeFarm`, and `HomeProduction` groups also share the daily
backing row. Their public CLI/routine policy mapping and durable deadline cache
are specified in [HOME_ACTORS.md](HOME_ACTORS.md). Enabled recurring upkeep keeps
daily pending at its next deadline, even when daily activity is already 100.

| Setting | Default | Allowed |
| --- | --- | --- |
| MailRewards | true | boolean |
| SignIn | true | boolean |
| MonthlyCard | true | boolean |
| BattlePass | true | boolean |
| HomeMaintenance | true | boolean |
| HomeTrade | true | boolean |
| CrisisEnabled | true | boolean |
| CrisisDifficulty | 2 | integer 2 only |
| CrisisMaxRuns | 1 | integer 0..5 |
| ActivityTarget | 100 | integer 100 only |
| MaxOrders | 8 | integer 0..15 |
| NativeAutoBattle | true | boolean |

The routine consumes these settings, not the scheduler. Zero run/order limits
must not authorize any submission. The current home actor accepts only
`max_orders=1..8`; skip submission at zero and respect that actor limit until its
owner expands support. Never pass unsupported values or claim that skipped work
was performed. Crisis difficulty 2 is the tested setting; resource shortages,
unsupported battle profiles and exhausted limits are pending, not victories.

## Completion scope

Daily `required` includes the daily activity goal and enabled upkeep results.
Weekly `required` includes the weekly activity goal; upkeep/order prerequisite
observations may appear in `results` without being required weekly goals.
An optional pending upkeep result does not invalidate a verified weekly goal,
and successful upkeep never substitutes for an unfinished weekly goal.

The routine may normalize verified "no payable orders" into completion of
today's upkeep scope only after complete readable coverage and explicit material
statuses prove that no payable order remains. Preserve the original actor's
pending/locked/deferred observations in its evidence. A shortage in one row, missing
coverage, a run cap or an unreadable board are not that proof. Required pending
work is retried without a permanent failure or completion mark. Raw actor
results and the activity-goal result remain separate.

Return a JSON-safe dictionary:

```json
{
  "ok": true,
  "completed": true,
  "reason": "verified",
  "required": ["actual_action_id"],
  "results": [
    {"task": "actual_action_id", "completed": true, "verified": true,
     "evidence": {"observed_state": "claimed"}}
  ]
}
```

The example action ID is illustrative, not a task implementation. `required`
must enumerate the actual required work before execution. Extra actor results
are allowed and must still be well-formed with verified evidence for any claimed
completion. Empty work, missing required results, unverified completion,
malformed data and unknown UI never count as
completion. Observing that something is already claimed is valid evidence;
merely tapping a claim button is not. The routine owns the concrete manifest and
must not omit unfinished or unsupported requirements to report success.

For a known, safe, incomplete state return `ok: true`, `completed: false`, a
reason, and all observed results. This is `status: pending`, not actor completion
and not a recovery failure. Set top-level `next_run` to a timezone-aware ISO
datetime when resources/orders cannot progress until a known refresh or reset.
The scheduler honors that time, capped at the routine's own reset. Without a
future `next_run`, it falls back to `RetryMinutes` (or reset, whichever comes
first); stale times never create a busy loop. Routine must propagate the relevant
actor's `next_run` after considering outstanding goal prerequisites; the scheduler
does not infer dependencies from optional upkeep observations. Pending
requirements remain in the manifest, with failure count zero.

For a safe transient failure return `ok: false`, `completed: false`,
`retryable: true`, a reason and observations, or raise a transport/timeout
exception. Structured `RequestHumanTakeover` reports carrying observed
transport exception types are also retryable. Each retry starts from a fresh
snapshot; it never blindly repeats the last input. `MaxAttempts` consecutive
failures trigger `RetryCooldownMinutes`, then another bounded retry burst.
Known pending work and successful runs clear the failure count. Ordinary game
claims/resources are not classified as irreversible merely because input
acknowledgement was lost. Unknown UI and invalid results still stop the current
run for human review; they do not create an indefinite cross-reset latch.

The scheduler supplies these temporary attributes during `run()`:

- `config.routine_period`: reset-period key (ISO date in China time).
- `config.routine_progress`: mapping of action IDs to verified completed results.
- `config.routine_checkpoint(result)`: synchronously persist one verified result.
- `config.routine_state`: mapping of actor IDs to raw resumable controller state.
- `config.routine_save_state(actor, state)`: synchronously persist a JSON object,
  independently of completion, retaining the actor's own checkpoint schema.
- `config.routine_startup()`: guarded normal world-entry lifecycle hook.
- `config.routine_startup_results`: verified startup actor receipts.
- `config.routine_reset_restart`: current daily reset-startup state, or None.
- `config.routine_stop_event`: scheduler cancellation event for optional waits.

Use stable actor IDs (`home_maintenance`, `home_trade`) for the raw state. Wire
the home API's `progress` and `checkpoint` separately from completion evidence:

```python
from functools import partial

report = run_home_trade(
    device,
    progress=config.routine_state.get('home_trade'),
    checkpoint=partial(config.routine_save_state, 'home_trade'),
    max_orders=supported_nonzero_limit,
)
```

Raw state is scoped by config, serial and actor, shared between daily/weekly and
retained across reset so a receipt/in-flight action can be reconciled. It never
marks an actor or period complete. Completion evidence remains period-scoped.

Checkpoint immediately after verification. Progress is a hint, not authority:
take a current account-state snapshot and reconcile it before acting or reusing
cached results. Include revalidated completed results in the returned `results`
list. Never checkpoint an attempted but unverified action.

Sign-in availability is the narrow exception to reopening the page: a verified
`available_signin_rewards` checkpoint from the current routine period may be
reused only with matching serial, valid seven-day tile evidence, two matching
post-claim reads, and a current daily reset boundary. Weekly checkpoints expire
at the daily boundary; malformed or stale receipts trigger a fresh sign-in read.
This never claims future days or upgrades the original native receipt.
Do not call `task_delay`, change `NextRun`, or restart the client from the routine.
The scheduler owns scheduling and the reset ledger in
`config/<config_name>.routine.sqlite3`, keyed by serial, task and reset period.
Daily periods start at 04:00 Asia/Shanghai; weekly periods start Monday at 04:00.
An attempt crossing reset cannot complete the new period.

Interrupted and abandoned `running` attempts resume automatically. Old blanket
`takeover` ledger rows also no longer prevent fresh observation. Neither an
interruption nor retry exhaustion marks the period complete.

Only a specific, evidenced uncertain financial/irreversible action latches:

```json
{"uncertain": {"action": "identified_action", "effect": "irreversible",
               "evidence": {"request_sent": true, "confirmation": "unavailable"}}}
```

`effect` must be `financial` or `irreversible`; the action and nonempty evidence
are required. Normal claim/resource modules should not emit this field.
After resolving such an action explicitly call
`Scheduler(config_name).acknowledge_takeover(task)`. No acknowledgement is needed
for ordinary interrupted rounds, timeouts or reset transitions.

CLI integration: call `Scheduler(config_name).run_routines()` for one round of
both enabled routines, without waiting for future work. Its report distinguishes
`completed` (all enabled routines verified), `completed_tasks`, `pending` routine
names, and per-routine `results`. `ok` means operational validity, not completion.
The continuous `run_schedule()` reports a verified completion count separately
from pending results. Alasio's internal dispatch bool is not an actor result.

Both daily/weekly have independently persisted `Scheduler.Enable` fields. The
shared actor booleans are independent controls, not aliases of routine enable.
`run_once('DailyRoutine'/'WeeklyRoutine')` explicitly runs the named routine and
now persists its NextRun decision too; hook/map diagnostic calls keep their
prior on-demand behavior. `run_routines()` respects enabled tasks.
`run_schedule(max_runs=None)` is the unattended worker used by
`apc.py schedule --forever` and the dashboard's bounded 24-hour supervisor.
Daily completion never stops an unlimited worker while weekly work is pending.

`run_routines()` and `run_schedule()` return a `next_runs` map of ISO timestamps.
`schedule_status()` returns enabled flags, period, status, completion, NextRun,
reset time and reset-startup state without constructing or contacting a device.
The existing routine SQLite columns and Alasio queue schema stay compatible
with the dashboard's readers.

CLI SIGINT/SIGTERM set the cancellation event. Device calls check it on both
sides, using a BaseException control signal that actor `except Exception`
handlers cannot swallow. A 3-second signal grace timer also interrupts actor
sleep/OCR on the main Python thread; interrupted state and checkpoints are saved
and signal handlers/timers restored. OS/native calls which do not return control
to Python still rely on the dashboard supervisor's bounded kill escalation.
