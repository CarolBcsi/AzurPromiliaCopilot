"""Verified world -> map -> world; an initial map needs only the closing leg."""

import json
import time

from alasio.base.exception import RequestHumanTakeover
from alasio.base.scheduler.task_entry import alasio_task

from module.vision import classify


_OPEN = (125, 117)
_CLOSE = (1237, 36)
_POLLS = 6
_ATTEMPTS = 2
_SETTLE = 1.0
_INTERVAL = 0.35


def run_round_trip(device, *, sleep=time.sleep):
    """Return JSON-safe evidence; only a twice-observed final world is success.

    At most 4 taps / 30 screenshots. On an uncertain transition we stop rather
    than guessing how to get back. Delays assume screenshot() takes a fresh RGB
    frame on each call. Pass a no-op sleep for offline replay.
    """
    result = {"ok": False, "reason": None, "serial": str(device.serial),
              "initial_page": "unknown", "final_page": "unknown", "states": [], "actions": []}

    def observe(phase):
        try:
            rgb = device.screenshot()
        except Exception as exc:
            observation = {"page": "unknown", "confidence": 0.0,
                           "reason": "screenshot_error", "error_type": type(exc).__name__}
        else:
            observation = classify(rgb)
        result["states"].append({"phase": phase, **observation})
        result["final_page"] = observation["page"]
        return observation

    def wait(phase, allowed, source=None):
        """Return a confirmed destination, or 'unchanged' only for all-source polls."""
        previous = None
        unchanged = source is not None
        for poll in range(_POLLS):
            if poll:
                sleep(_INTERVAL)
            observation = observe(phase)
            page = observation["page"]
            if observation["reason"] in ("invalid_rgb", "screenshot_error"):
                return observation["reason"]
            if page in ("main_menu", "settings", "title"):
                return "unsupported_page"
            if page in allowed and page == previous:
                return page
            previous = page
            unchanged = unchanged and page == source
        return "unchanged" if unchanged else "unconfirmed_page"

    def transition(name, source, target, xy):
        for attempt in range(1, _ATTEMPTS + 1):
            # wait() authorized the first tap with two source frames. A retry
            # requires an entire post-settle sampling window still on source.
            action = {"name": name, "attempt": attempt, "xy": list(xy), "from": source,
                      "to": target, "source_state_index": len(result["states"]) - 1}
            result["actions"].append(action)
            result["final_page"] = "unknown"
            try:
                device.tap(*xy)
            except Exception as exc:
                # An input transport error doesn't prove the tap was not sent.
                action["outcome"] = "tap_error"
                action["error_type"] = type(exc).__name__
                return "tap_error"
            sleep(_SETTLE)
            outcome = wait(name, (target,), source)
            action["outcome"] = outcome
            action["last_state_index"] = len(result["states"]) - 1
            if outcome != "unchanged":
                return outcome
        return "retry_limit"

    start = wait("initial", ("world", "map"))
    if start not in ("world", "map"):
        result["initial_page"] = result["final_page"]
        result["reason"] = start
        return result
    result["initial_page"] = start
    if start == "world":
        outcome = transition("open_map", "world", "map", _OPEN)
        if outcome != "map":
            result["reason"] = outcome
            return result
    outcome = transition("close_map", "map", "world", _CLOSE)
    result["ok"] = outcome == "world"
    result["reason"] = "world_confirmed" if result["ok"] else outcome
    return result


class MapTask:
    def __init__(self, config, device):
        self.config = config
        self.device = device

    @alasio_task('MapRoundTrip')
    def run(self):
        evidence = run_round_trip(self.device)
        if not evidence["ok"]:
            # Alasio treats any normal return as success. Stop its scheduler
            # without triggering recovery taps, restarts or screenshot archives.
            raise RequestHumanTakeover(json.dumps(evidence))
        return evidence
