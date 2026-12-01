"""AzurPromiliaCopilot command line. Use one explicit device per worker."""
import argparse
import fcntl
import json
import os
from pathlib import Path
import re
import sys
import tempfile
import time
from datetime import datetime, timezone


ROOT = Path(__file__).resolve().parent
HOME_ACTORS = {"home-food": "home_food", "home-production": "home_production", "home-farm": "home_farm"}


def cli():
    p = argparse.ArgumentParser(prog="AzurPromiliaCopilot")
    p.add_argument("--serial", default=os.environ.get("APC_SERIAL", "127.0.0.1:15562"))
    cmd = p.add_subparsers(dest="command")
    from tools.import_metadata import add_arguments
    add_arguments(cmd.add_parser("metadata", help="inspect a versioned offline metadata export; no device access"))
    catalog = cmd.add_parser("catalog", help="inspect captured content names and existing profile bindings; no device access")
    catalog.add_argument("--name")
    catalog.add_argument("--kind")
    catalog.add_argument("--difficulty")
    catalog.add_argument("--include-historical", action="store_true")
    cmd.add_parser("status", help="read the current game page without input")
    cmd.add_parser("track", help="measure relative minimap motion from two fresh frames without input")
    cmd.add_parser("walk-probe", help="verify one short out-and-back movement against the minimap")
    cmd.add_parser("start", help="launch if necessary and return to the game world")
    cmd.add_parser("stop-game", help="stop only the game process on the selected instance")
    cmd.add_parser("restart-game", help="cold-start the game and return to the world")
    cmd.add_parser("daily", help="execute and verify today's routine")
    cmd.add_parser("weekly", help="execute and verify the current weekly routine")
    cmd.add_parser("all", help="execute daily and weekly routines")
    cmd.add_parser("activity", help="read and claim daily/weekly activity")
    cmd.add_parser("mail", help="claim available mail attachments")
    cmd.add_parser("home", help="collect production and fulfill available orders")
    cmd.add_parser("home-food", help="run home feeding with the saved DailyRoutine policy")
    cmd.add_parser("home-production", help="run home production with the saved DailyRoutine policy")
    cmd.add_parser("home-farm", help="run home farming with the saved DailyRoutine policy")
    cmd.add_parser("battle-pass", help="claim shared pass task XP and available rewards")
    combat = cmd.add_parser("combat", help="run a registered native-auto stage with an explicit budget")
    combat.add_argument("stage")
    combat.add_argument("--runs", type=int, default=1)
    combat.add_argument("--resource-cap", type=int, required=True)
    combat.add_argument("--reserve", type=int, default=0)
    combat.add_argument("--multiplier", type=int, choices=(1, 2, 3), default=1)
    schedule = cmd.add_parser("schedule", help="run Alasio's task queue, starting now")
    schedule.add_argument("--interval", type=int, metavar="MINUTES", help="5..1440; persisted per instance")
    limit = schedule.add_mutually_exclusive_group()
    limit.add_argument("--count", type=int, default=1, help="stop after this many successful tasks")
    limit.add_argument("--forever", action="store_true", help="run until interrupted or human takeover")
    trip = cmd.add_parser("map-round-trip", help="open the adventure map and return to the game world")
    trip.add_argument("--repeat", type=int, default=1, metavar="1..20")
    args = p.parse_args()
    if args.command is None:
        args.command = "all"
    if not re.fullmatch(r"127\.0\.0\.1:[1-9][0-9]{0,4}", args.serial) or int(args.serial.rpartition(":")[2]) > 65535:
        p.error("--serial expects an explicit loopback ADB port")
    if not 1 <= getattr(args, "repeat", 1) <= 20:
        p.error("--repeat must be 1..20")
    if args.command == "schedule" and (args.count < 1 or
            args.interval is not None and not 5 <= args.interval <= 1440):
        p.error("--count must be positive and --interval must be 5..1440 minutes")
    if args.command == "combat" and (not 1 <= args.runs <= 100 or args.resource_cap < 0 or args.reserve < 0):
        p.error("--runs must be 1..100 and resource budgets must be nonnegative")
    return args


def execute_home_actor(args):
    from module.config.config import Config
    from module.main import RoutineLedger
    from module.metrics import observed_values, record_metrics
    from module.routine import home_actor_policy

    actor = HOME_ACTORS[args.command]
    config_name = "apc_" + args.serial.rsplit(":", 1)[1]
    ledger = RoutineLedger(config_name)
    with ledger.lock():
        config = Config(config_name, "DailyRoutine")
        policy = home_actor_policy(config, actor)
        if policy["Enabled"] is not True:
            report = {"task": actor, "ok": True, "completed": False, "verified": False,
                      "status": "disabled", "reason": "home_actor_disabled"}
        else:
            from module.device import PromiliaDevice
            from module.routine import invoke_home_actor

            progress = ledger.actor_states(args.serial).get(actor)

            def checkpoint(state):
                ledger.save_actor_state(args.serial, actor, state)

            # The actor must reconcile its persisted intent on the current page.
            report = invoke_home_actor(config, actor, PromiliaDevice(args.serial),
                                       progress=progress, checkpoint=checkpoint)
        result = {"serial": args.serial, "report": report,
                  "ok": report.get("ok") is True, "completed": report.get("completed") is True}
        try:
            record_metrics(args.serial, args.command, observed_values(report))
        except OSError as exc:
            result["metrics_error"] = type(exc).__name__
        return result


def execute_home(args):
    import copy

    from module.config.config import Config
    from module.device import PromiliaDevice
    from module.home_tasks import run_home_maintenance, run_home_trade
    from module.main import RoutineLedger
    from module.metrics import observed_values, record_metrics
    from module.routine import _production_collection_pending

    config_name = "apc_" + args.serial.rsplit(":", 1)[1]
    ledger = RoutineLedger(config_name)
    with ledger.lock():
        policy = Config(config_name, "DailyRoutine").RoutineSettings
        if (type(policy.HomeMaintenance) is not bool or type(policy.HomeTrade) is not bool
                or type(policy.MaxOrders) is not int or not 0 <= policy.MaxOrders <= 15):
            raise ValueError("invalid saved home policy")
        actors = {"home_maintenance": ("maintenance", policy.HomeMaintenance, run_home_maintenance),
                  "home_trade": ("orders", policy.HomeTrade and policy.MaxOrders > 0, run_home_trade)}
        states = ledger.actor_states(args.serial)
        reports = {key: {"task": actor, "ok": True, "completed": False, "verified": False,
                         "status": "disabled" if not enabled else "skipped",
                         "reason": "home_actor_disabled" if not enabled else "previous_actor_blocked"}
                   for actor, (key, enabled, _) in actors.items()}
        blocked = None
        pending = []
        for actor in (*HOME_ACTORS.values(), *actors):
            state = states.get(actor)
            if actor in states and not isinstance(state, dict):
                blocked = (actor, "invalid_actor_checkpoint")
                break
            if state is not None and (state.get("in_flight") is not None
                    or actor == "home_production" and _production_collection_pending(state)):
                if actor not in actors:
                    blocked = (actor, "actor_reconciliation_required")
                    break
                if not actors[actor][1]:
                    blocked = (actor, "actor_reconciliation_disabled")
                    break
                pending.append(actor)
        if len(pending) > 1:
            blocked = (pending[0], "multiple_pending_home_actors")
        if blocked:
            actor, reason = blocked
            key = actors.get(actor, ("maintenance",))[0]
            reports[key] = {"task": actor, "ok": False, "completed": False, "verified": False,
                            "status": "blocked", "reason": reason, "progress": copy.deepcopy(states.get(actor))}
        else:
            device = None
            # Resume the owner before any other actor can close its receipt.
            # Ordinary visits remain maintenance then trade, once per actor.
            order = pending+[actor for actor in actors if actor not in pending]
            for actor in order:
                key, enabled, function = actors[actor]
                if not enabled:
                    continue
                if device is None:
                    device = PromiliaDevice(args.serial)

                def checkpoint(state, owner=actor):
                    snapshot = copy.deepcopy(state)
                    ledger.save_actor_state(args.serial, owner, snapshot)
                    states[owner] = snapshot

                kwargs = {"progress": copy.deepcopy(states.get(actor)), "checkpoint": checkpoint}
                if actor == "home_trade":
                    kwargs["max_orders"] = min(8, policy.MaxOrders)
                report = function(device, **kwargs)
                reports[key] = report
                if report.get("ok") is not True or report.get("human_takeover") is True or report.get("uncertain") is not None:
                    break
                if (states.get(actor, {}).get("in_flight") is not None
                        or (report.get("progress") or {}).get("in_flight") is not None):
                    reports[key] = {**report, "ok": False, "completed": False,
                                    "reason": "actor_reconciliation_required"}
                    break
        result = {"serial": args.serial, "report": reports,
                  "ok": all(r.get("ok") is True and r.get("human_takeover") is not True
                            and r.get("uncertain") is None for r in reports.values()),
                  "completed": all(r.get("completed") is True for r in reports.values())}
        try:
            record_metrics(args.serial, args.command, observed_values(reports))
        except OSError as exc:
            result["metrics_error"] = type(exc).__name__
        return result


def execute(args, trace):
    if args.command == "catalog":
        from module.content_catalog import load_catalog
        catalog = load_catalog()
        rows = (catalog.get_by_name(args.name, kind=args.kind, difficulty=args.difficulty,
                                    include_historical=args.include_historical) if args.name else
                catalog.records(kind=args.kind, include_historical=args.include_historical))
        return {"ok": True, "content": rows, "authorizes_execution": False}
    if args.command == "metadata":
        from tools.import_metadata import inspect_catalog
        return inspect_catalog(args)
    from alasio.ext.env import set_project_root
    set_project_root(str(ROOT))
    os.environ["APC_SERIAL"] = args.serial
    if args.command in HOME_ACTORS:
        return execute_home_actor(args)
    if args.command == "home":
        return execute_home(args)
    from module.device import PromiliaDevice
    from module.vision import classify
    if args.command in ("status", "track"):
        device = PromiliaDevice(args.serial)
        if args.command == "status":
            foreground = device.foreground_package()
            return {"serial": args.serial, "running": device.game_running(), "foreground": foreground,
                    "observation": classify(device.screenshot()) if foreground == "com.manjuu.promilia" else None}
        frame = device.screenshot()
        from module.minimap import track
        started = time.monotonic()
        time.sleep(.25)
        current = device.screenshot()
        return {"serial": args.serial, "motion": track(frame, current, reference_time=started,
                                                       current_time=time.monotonic())}
    from module.main import Scheduler
    scheduler = Scheduler("apc_" + args.serial.rsplit(":", 1)[1])
    if args.command == "combat":
        from module.combat import CombatConfig, run_combat
        from module.metrics import observed_values, record_metrics
        report = run_combat(PromiliaDevice(args.serial), CombatConfig(
            stage_id=args.stage, max_runs=args.runs, resource_cap=args.resource_cap,
            reserve=args.reserve, multiplier=args.multiplier, navigate=True))
        record_metrics(args.serial, "combat", observed_values(report))
        return {"serial": args.serial, "report": report, "ok": report.get("ok") is True,
                "completed": report.get("completed") is True}
    if args.command in ("daily", "weekly", "all"):
        tasks = {"daily": ("DailyRoutine",), "weekly": ("WeeklyRoutine",),
                 "all": ("DailyRoutine", "WeeklyRoutine")}[args.command]
        for task in tasks:
            scheduler.retry_now(task)
            report = scheduler.run_once(task)
            trace.append({"task": task, **report})
        return {"serial": args.serial, "routines": trace, "ok": all(r["ok"] for r in trace),
                "completed": all(r.get("completed") is True for r in trace)}
    if args.command in ("activity", "mail", "battle-pass"):
        from module.recovery import recover_to_world
        device = PromiliaDevice(args.serial)
        recovery = recover_to_world(device)
        if not recovery["ok"]:
            raise RuntimeError(json.dumps(recovery, ensure_ascii=False))
        if args.command == "activity":
            from module.activity import run_activity
            report = {"daily": run_activity(device, "daily"), "weekly": run_activity(device, "weekly")}
        elif args.command == "mail":
            from module.rewards import run_mail_rewards
            report = run_mail_rewards(device)
        else:
            from module.battle_pass import run_battle_pass
            report = run_battle_pass(device)
        from module.metrics import observed_values, record_metrics
        record_metrics(args.serial, args.command, observed_values(report))
        reports = list(report.values()) if args.command == "activity" else [report]
        return {"serial": args.serial, "report": report,
                "ok": all(item.get("ok") is True for item in reports),
                "completed": all(item.get("completed", item.get("done")) is True for item in reports)}
    if args.command == "schedule":
        return {"serial": args.serial, "schedule": scheduler.run_schedule(
            args.interval, max_runs=None if args.forever else args.count)}
    hooks = {"start": "GotoMain", "stop-game": "StopGame", "restart-game": "RestartGame"}
    if args.command in hooks:
        report = scheduler.run_once(hooks[args.command])
        return {"serial": args.serial, "lifecycle": report, "ok": report.get("ok") is True}
    if args.command == "walk-probe":
        from module.walk_probe import run_walk_probe
        lifecycle = scheduler.run_once("GotoMain")
        report = run_walk_probe(scheduler.device)
        return {"ok": report["ok"], "serial": args.serial, "lifecycle": lifecycle, "walk": report}
    for _ in range(args.repeat):
        report = scheduler.run_once("MapRoundTrip")
        trace.append(report)
        if not report["ok"]:
            raise RuntimeError("MapRoundTrip: " + report["reason"])
    return {"serial": args.serial, "runs": trace}


def main():
    args = cli()
    if args.command == "catalog":
        from module.content_catalog import CatalogError
        try:
            print(json.dumps(execute(args, []), ensure_ascii=False))
            return 0
        except CatalogError as exc:
            print(json.dumps({"ok": False, "error": str(exc)}, ensure_ascii=False))
            return 1
    if args.command == "metadata":
        from module.metadata import MetadataError
        from tools.import_metadata import inspect_catalog
        try:
            print(json.dumps(inspect_catalog(args), ensure_ascii=False))
            return 0
        except MetadataError as exc:
            print(json.dumps({"ok": False, "error": str(exc)}, ensure_ascii=False))
            return 1
    os.umask(0o077)
    records = ROOT / "runs"
    records.mkdir(exist_ok=True)
    trace = []
    with (records / (args.serial.replace(":", "-") + ".lock")).open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            sys.exit("Another APC worker is using this device")
        started = time.monotonic()
        try:
            result = {"ok": True, **execute(args, trace)}
        except (Exception, KeyboardInterrupt) as exc:
            result = dict(ok=False, serial=args.serial, error_type=type(exc).__name__, runs=trace)
            try:
                result["failure"] = json.loads(str(exc))
            except ValueError:
                result["error"] = str(exc)
        result.update(command=args.command, elapsed_s=round(time.monotonic()-started, 3))
        stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S-%fZ")
        with tempfile.NamedTemporaryFile(mode="w", dir=records, prefix=stamp+"-", suffix=".json", delete=False) as f:
            json.dump(result, f, ensure_ascii=False, indent=2)
            print(file=f)
        if args.command == "map-round-trip" and result["ok"]:
            for no, record in enumerate(trace, 1):
                entry = record.get("lifecycle", {})
                steps = [entry.get("entry", "world"), *entry.get("route", [])]
                if steps[-1] != record["initial_page"]:
                    steps.append(record["initial_page"])
                steps.extend(a["outcome"] for a in record["actions"])
                print(f"{no}: " + " -> ".join(steps))
        elif args.command == "schedule" and result["ok"]:
            print("Scheduled tasks completed:", result["schedule"]["completed"])
        elif "lifecycle" in result and "walk" not in result:
            lifecycle = result["lifecycle"]
            print(args.command + ":", " -> ".join(lifecycle.get("route", [])) or lifecycle["reason"])
        elif "walk" in result:
            print("walk-probe:", result["walk"]["reason"])
        else:
            print(json.dumps(result, ensure_ascii=False))
        print("Record:", f.name)
        return 0 if result["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
