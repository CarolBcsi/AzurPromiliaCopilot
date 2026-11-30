"""Bounded joystick experiment. All distances are relative terrain pixels."""

import math
import time

from .minimap import MAX_REFERENCE_AGE_S, track
from .vision import classify


_STILL_PX = 0.15
_MIN_OUT_PX = 1.25
_DRAG_PX = 65
_PULSE_MS = 1050
_SETTLE = 0.15


class _Stop(Exception):
    """Expected failure; preserve observations and never attempt recovery input."""


def run_walk_probe(device, *, clock=time.monotonic, sleep=time.sleep):
    """One +65px drag, at most two -65px drags and six fresh screenshots.

    joystick_drag uses signed offsets from the physical center (200,533).
    Success verifies a local return within 1/4 of the excursion (at most 2 px).
    A failure may leave the character displaced; no blind undo is attempted.
    """
    started = clock()
    frames = []
    result = dict(ok=False, reason=None, frames=frames, out=[], back=[])

    def observe(phase):
        stamp = clock()  # Capture start bounds age even for slow screenshots.
        record = dict(phase=phase, at_s=round(stamp - started, 3))
        frames.append(record)
        try:
            rgb = device.screenshot()
        except Exception as exc:
            record["error_type"] = type(exc).__name__
            raise _Stop("screenshot_error") from exc
        page = classify(rgb)
        record.update(page=page["page"], confidence=page["confidence"], reason=page["reason"])
        if page["page"] != "world":
            raise _Stop("not_world")
        return rgb, stamp

    def measure(label, reference, current):
        motion = track(reference[0], current[0], reference_time=reference[1], current_time=current[1])
        frames[-1][label] = motion
        if clock() - reference[1] > MAX_REFERENCE_AGE_S:
            raise _Stop("expired_reference")
        if (motion["status"] not in ("translated", "stationary") or motion["confidence"] < 0.65
                or motion["map_delta_subpx"] is None):
            raise _Stop("weak_localization")
        return motion["map_delta_subpx"]

    def drag(phase, previous, dx, duration):
        now = clock()
        if (now - previous[1] > 1.5
                or now - origin[1] + duration / 1000 + _SETTLE >= MAX_REFERENCE_AGE_S):
            raise _Stop("expired_reference")
        action = dict(from_frame=len(frames)-1, joystick_delta_px=[dx, 0], duration_ms=duration)
        result[phase].append(action)
        try:
            device.joystick_drag(dx, 0, duration)
        except Exception as exc:
            action["error_type"] = type(exc).__name__
            raise _Stop("drag_error") from exc
        sleep(_SETTLE)
        action["to_frame"] = len(frames)
        return observe(phase)

    try:
        initial = observe("initial")
        sleep(_SETTLE)
        origin = observe("origin")
        if math.hypot(*measure("baseline", initial, origin)) > _STILL_PX:
            raise _Stop("baseline_moving")

        # +65 for 340 ms moved only about 0.5 terrain px on walk_ref/step_01.
        # This longer trial is not assumed to move: measure before reversing.
        duration = _PULSE_MS
        previous = drag("out", origin, _DRAG_PX, duration)
        outward = residual = measure("from_origin", origin, previous)
        out_len = math.hypot(*outward)
        if out_len < _MIN_OUT_PX:
            raise _Stop("out_dead_zone")
        tolerance = min(2.0, out_len / 4)
        result["return_tolerance_px"] = tolerance

        for _ in range(2):
            current = drag("back", previous, -_DRAG_PX, duration)
            step = measure("from_previous", previous, current)
            remaining = measure("from_origin", origin, current)
            step_len, distance = math.hypot(*step), math.hypot(*remaining)
            if math.dist(remaining, [r + s for r, s in zip(residual, step)]) > min(1.5, tolerance):
                raise _Stop("inconsistent_motion")
            if step_len <= _STILL_PX:
                raise _Stop("back_dead_zone")
            # Camera-relative controls: learn the axis from the outward drag.
            alignment = -sum(a*b for a, b in zip(step, outward))
            if alignment < 0.75 * step_len * out_len or distance >= math.hypot(*residual):
                raise _Stop("return_not_converging")
            if distance <= tolerance:
                sleep(_SETTLE)
                final = observe("confirm")
                stationary = math.hypot(*measure("from_previous", current, final)) <= _STILL_PX
                closure = measure("from_origin", origin, final)
                if not stationary or math.hypot(*closure) > tolerance:
                    raise _Stop("return_unconfirmed")
                result.update(ok=True, reason="local_return_verified")
                return result
            if sum(a*b for a, b in zip(remaining, outward)) < 0.75 * distance * out_len:
                raise _Stop("return_off_axis")
            duration = max(250, min(650, round(duration * distance / step_len)))
            previous, residual = current, remaining
        raise _Stop("return_limit")
    except _Stop as exc:
        result["reason"] = str(exc)
        return result
