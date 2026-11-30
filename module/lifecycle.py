"""Bring the serial-bound Promilia client to its world HUD without generic UI input."""

import math
import time

from module.vision import classify

_GAME = "com.manjuu.promilia"
_HOME = "com.android.launcher3"  # script720's resolved HOME package
_CLOSE = (1237, 36)
_TRANSITIONS = {"title": ("start_title", (640, 555), "world"),
                "map": ("close_map", _CLOSE, "world"),
                "settings": ("close_settings", _CLOSE, "main_menu"),
                "main_menu": ("close_menu", _CLOSE, "world")}
_WAIT_PAGES = {"unknown", "loading", "pre_world_load"}
_RETRY_DELAY = 6.0


class _Deadline(Exception):
    pass


def ensure_world(device, *, restart=False, timeout=180.0, poll_interval=1.0,
                 clock=time.monotonic, sleep=time.sleep):
    """Return JSON diagnostics; callers must stop the pipeline on ok=False.

    Timeouts are bounded, retryable observation failures, not uncertain claims.
    Only restart=True force-stops the client. Ordinary entry may launch the
    adapter's fixed game component once. ADB and focus/geometry guards belong
    to the adapter. entry describes the process state; route lists confirmed
    pages. No raw frames, account text or subprocess output are saved.
    """
    if type(restart) is not bool:
        raise ValueError("restart must be a boolean")
    if not all(math.isfinite(v) and v > 0 for v in (timeout, poll_interval)):
        raise ValueError("timeout and poll_interval must be finite positive seconds")
    start = clock()
    deadline = start + timeout
    events, evidence, route = [], [], []
    entry = "client_restart" if restart else "unobserved"
    operation = None
    page = "unobserved"

    def finish(reason):
        ok = reason == "world_confirmed"
        retryable = reason in ("deadline", "unknown_page_timeout")
        return {"ok": ok, "reason": reason, "retryable": retryable,
                "human_takeover": not (ok or retryable),
                "serial": str(device.serial), "elapsed_s": round(clock() - start, 3),
                "entry": entry, "route": route, "final_page": page,
                "events": events, "evidence": evidence}

    def check_time():
        if clock() >= deadline:
            raise _Deadline

    def command(name, fn, *args):
        nonlocal operation
        check_time()
        operation = name
        event = {"action": name, "at_s": round(clock() - start, 3),
                 "evidence_index": len(evidence) - 1 if evidence else None}
        if args:
            event["xy"] = list(args)
        events.append(event)
        # If the transport fails, delivery is uncertain. Never resend on error.
        event["outcome"] = "unconfirmed"
        fn(*args)
        event["outcome"] = "sent"

    verifying_stop = restart
    launched = seen_game = False
    previous = pending = None
    attempts = 0
    retry_at = 0.0
    uninterrupted = False
    try:
        if restart:
            command("stop_game", device.stop_game)
        for poll in range(math.ceil(timeout / poll_interval) + 1):
            check_time()
            sample = {"at_s": round(clock() - start, 3)}
            evidence.append(sample)
            page = "unobserved"
            if verifying_stop:
                operation = "game_running"
                sample["running"] = device.game_running()
                page = "stopping" if sample["running"] else "stopped"
                sample["page"] = page
                if not sample["running"]:
                    command("launch_game", device.launch_game)
                    verifying_stop, launched = False, True
            else:
                operation = "foreground_package"
                package = sample["package"] = device.foreground_package()
                check_time()
                if package == _GAME:
                    if entry == "unobserved":
                        entry = "already_running"
                    seen_game = True
                    operation = "screenshot"
                    frame = device.screenshot()
                    operation = "classify"
                    observation = classify(frame)
                    sample.update(observation)
                    page = observation["page"]
                    check_time()
                    if observation.get("reason") == "invalid_rgb":
                        return finish("invalid_rgb")
                    if page not in _TRANSITIONS and page != "world" and page not in _WAIT_PAGES:
                        return finish("unsupported_page")
                    if (pending and page not in _WAIT_PAGES
                            and page not in (pending, _TRANSITIONS[pending][2])):
                        return finish("unexpected_destination")
                    # Menu classification only verifies its toolbar icons, not its X.
                    if page == "main_menu":
                        close_score = observation.get("anchors", {}).get("close", 0)
                        if not 0.80 <= close_score <= 1.0:
                            return finish("close_not_visible")
                    if page == "world" and ((poll == 0 and not restart) or previous == "world"):
                        route.append("world")
                        return finish("world_confirmed")
                    confirmed = page in _TRANSITIONS and page == previous
                    retry_ready = uninterrupted and clock() >= retry_at
                    if confirmed and (pending != page or retry_ready):
                        if pending != page:
                            attempts = 0
                            route.append(page)
                        elif attempts >= 2:
                            return finish("retry_limit")
                        name, xy, _ = _TRANSITIONS[page]
                        command(name, device.tap, *xy)
                        attempts += 1
                        pending, uninterrupted = page, True
                        retry_at = clock() + _RETRY_DELAY
                else:
                    page = "home" if package == _HOME else "no_focus" if package is None else "other_app"
                    sample["page"] = page
                    if not seen_game and not launched:
                        operation = "game_running"
                        sample["running"] = device.game_running()
                        if page == "home" or not sample["running"]:
                            entry = "resume_from_home" if sample["running"] else "cold_launch"
                            command("launch_game", device.launch_game)
                            launched = True
                        elif package is not None:
                            return finish("unexpected_foreground")
                    elif page == "other_app" or (seen_game and page == "home"):
                        return finish("unexpected_foreground")

            # A transition or focus gap invalidates the evidence for a retry,
            # even if the old source appears again. Only a new destination counts.
            if page != pending:
                uninterrupted = False
            previous = page
            check_time()
            sleep(min(poll_interval, max(0.0, deadline - clock())))
    except _Deadline:
        pass
    except Exception as exc:  # noqa: BLE001 - return a sanitized report at the adapter boundary
        # Error messages can contain private Android output. Preserve only type/stage.
        evidence.append({"operation": operation, "error_type": type(exc).__name__})
        return finish(f"{operation}_error")
    return finish("unknown_page_timeout" if page == "unknown" else "deadline")
