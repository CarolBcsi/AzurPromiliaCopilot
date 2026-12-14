"""Offline T02 flight diagnostics. Run from the repository root with the local game tables.

    .venv/bin/python -m dev_tools.race_replay 10077 FRAME_DIRECTORY PROGRESS_LOG

Use the original watch_<monotonic milliseconds>.jpg files from one attempt,
with their modification times intact. The log must contain the same attempt's
T02 launch and Race review _fly_race lines in the machine's local time zone.
Only the minimap is read from the images. The JSON contains no image, full
path, raw OCR text or account data.

Times are seconds. Distances are planar metres, angles are degrees. Watch
intervals are intervals between saved frames, not controller loop timings.
Counter lag measures the delay from the first valid logged read to controller
confirmation. A cone reversal is an unstable view reading, not a measured
steering command. Angles accumulating clockwise are positive. Bend radius
uses the circumscribed circle of three adjacent fixes on a turn of 15–120°.

The experiment reuses each eligible oblique approach with identical initial
poses and turn caps. Its baseline uses the ordinary horizontal intercept
and 5 m speed threshold, without course-specific steering or vertical input.
The early slowdown also accounts for turning radius and movement during
one frame plus input lag. The slow speed is varied to test sensitivity.
These are correlated starting poses from one run, not independent trials.
Neither scenario can certify altitude or award a pickup.
"""
import contextlib
import io
import json
import math
import re
import sys
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from statistics import median

import cv2
import numpy as np

from tasks.map.resource.resource import angle_diff, bearing


@dataclass
class Attempt:
    launch: float
    reads: list = field(default_factory=list)
    confirmed: list = field(default_factory=list)
    retries: list = field(default_factory=list)
    end: float = 0.
    index: int = 0


@dataclass(frozen=True)
class Frame:
    time: float
    point: tuple | None
    camera: float | None = None
    arrow: float | None = None


def attempts(lines, pid, total):
    """Keep actual reads distinct from accepted counts and provisional crossings."""
    run = None
    board = None
    for line in lines:
        match = re.match(r'^(\d{4}-\d\d-\d\d \d\d:\d\d:\d\d\.\d+) \| \w+ \| (.*)$', line)
        if not match:
            continue
        message = match[2]
        if message.startswith('MINIGAME ') or message.startswith('Focus: attempt'):
            board = message.startswith(f'MINIGAME T02 PL={pid} ')
            run = None
        if not board or ('T02' not in message and 'Race review' not in message):
            continue
        stamp = datetime.fromisoformat(match[1]).timestamp()
        if message == 'T02: already mounted at countdown':
            run = Attempt(stamp)
        if run is None:
            continue
        raw = re.fullmatch(r'\[OCR_T02_SEEDS [\d.]+s\] \((\d+), (\d+), (\d+)\)', message)
        hud = re.match(r'T02: flight HUD (\d+)/(\d+) at \(([-.\d]+), ([-.\d]+)\), estimated height=([-.\d]+)m', message)
        retry = re.match(r'T02: flight retry seed (\d+) ', message)
        review = re.match(rf'Race review pl={pid} _fly_race .*?\bindex=(\d+)\b', message)
        if raw and int(raw[3]) == total and int(raw[1]) + int(raw[2]) == total:
            run.reads.append((stamp, int(raw[1])))
        elif hud and int(hud[2]) == total and 1 <= int(hud[1]) <= total:
            run.confirmed.append((stamp, int(hud[1]), (float(hud[3]), float(hud[4])), float(hud[5])))
        elif retry and 1 <= int(retry[1]) <= total:
            run.retries.append((stamp, int(retry[1])))
        elif review:
            run.end, run.index = stamp, int(review[1])
            if run.end > run.launch and 0 <= run.index <= total:
                yield run
            run = None


def align(folder, sessions):
    """Convert monotonic capture times using the median JPEG write offset."""
    files = sorted((int(m[1]) / 1000., path) for path in folder.glob('watch_*.jpg')
                   if (m := re.fullmatch(r'watch_(\d+)\.jpg', path.name)))
    if len(files) < 2:
        raise ValueError('missing frames')
    offsets = [path.stat().st_mtime - stamp for stamp, path in files]
    offset = median(offsets)
    if sum(abs(v - offset) <= .25 for v in offsets) < .9 * len(files):
        raise ValueError('changed file times')
    candidates = [s for s in sessions if files[0][0] + offset - .5 <= s.launch <= files[-1][0] + offset]
    if len(candidates) != 1:
        raise ValueError('ambiguous session')
    run = candidates[0]
    selected = [(t + offset, path) for t, path in files if run.launch <= t + offset <= run.end]
    if len(selected) < 2:
        raise ValueError('too few frames')
    return run, selected


def track(files, spec, course):
    """Reset continuity at unreadable or frozen frames. Never bridge them with a chord."""
    from tasks.map.control.waypoint import FlyMotion
    from tasks.map.minimap.minimap import MinimapTracker

    tracker = MinimapTracker()
    tracker.set_plane(spec.plane, position=course.start[:2], radius=40.)
    tracker.set_speed_max(FlyMotion.SPEED_MAX)
    origin = tracker.position_time - files[0][0]
    last = None
    for stamp, path in files:
        data = np.frombuffer(path.read_bytes(), np.uint8)
        image = cv2.imdecode(data, cv2.IMREAD_COLOR) if data.size else None
        if image is None or image.shape != (720, 1280, 3):
            yield Frame(stamp, None)
            continue
        image[235:] = 0
        image[:, 245:] = 0
        sample = image[:230:2, :238:2]
        duplicate = last is not None and np.array_equal(sample, last)
        last = sample.copy()
        fix = tracker.update(cv2.cvtColor(image, cv2.COLOR_BGR2RGB), now=stamp + origin, rotation=True)
        if (duplicate or fix.position is None or not fix.local or fix.plane != spec.plane
                or not (fix.similarity >= .68 and fix.inlier >= .42)
                or not all(map(math.isfinite, fix.position))):
            yield Frame(stamp, None)
            continue
        yield Frame(stamp, fix.position, fix.camera, fix.rotation)


def _segment(a, b):
    from tasks.map.control.waypoint import FlyMotion

    dt = b.time - a.time
    return (a.point is not None and b.point is not None and .1 <= dt <= 2.5
            and math.dist(a.point, b.point) <= min(18., dt * FlyMotion.SPEED_MAX))


def _closest(a, b, goal):
    dx, dz = b[0] - a[0], b[1] - a[1]
    length = dx * dx + dz * dz
    if length <= 1e-8:
        return math.dist(a, goal)
    t = ((goal[0] - a[0]) * dx + (goal[1] - a[1]) * dz) / length
    t = min(1., max(0., t))
    return math.dist((a[0] + t * dx, a[1] + t * dz), goal)


def _reversal(a, b, c):
    """A brief cone jump followed by a return to the original view."""
    return (None not in (a.camera, b.camera, c.camera) and c.time - a.time <= 1.6
            and abs(angle_diff(b.camera, a.camera)) >= 60. and abs(angle_diff(c.camera, a.camera)) <= 15.)


def _median(values):
    return round(median(values), 3) if values else None


def measure(frames, seed):
    goal = seed[:2]
    turns, speed, intervals, arrows, radii = [], [], [], [], []
    gaps = [math.dist(f.point, goal) for f in frames if f.point is not None]
    chords = []
    offset = 0.
    reversals = tangent = missed = long_steps = 0
    for i, (a, b) in enumerate(zip(frames, frames[1:])):
        if not _segment(a, b):
            missed += 1
            continue
        dt = b.time - a.time
        intervals.append(dt)
        chords.append(_closest(a.point, b.point, goal))
        step = math.dist(a.point, b.point)
        long_steps += int(step > 4.8)
        if i and _segment(frames[i-1], a):
            prior = frames[i-1]
            reversals += int(_reversal(prior, a, b))
            if step >= 1. and math.dist(prior.point, a.point) >= 1.:
                turn = angle_diff(bearing(a.point, b.point), bearing(prior.point, a.point))
                turns.append(abs(turn) * 2. / (b.time - prior.time))
                if 15. <= abs(turn) <= 120.:
                    radii.append(math.dist(prior.point, b.point) / (2. * math.sin(math.radians(abs(turn)))))
        if step < 1.:
            continue
        speed.append(step / dt)
        heading = bearing(a.point, b.point)
        if b.arrow is not None:
            arrows.append(abs(angle_diff(heading, b.arrow)))
        # Inside the pickup radius a bearing can reverse in one step
        # through the centre. Do not count this as an orbit.
        if chords[-1] > 2.4 and max(math.dist(p, goal) for p in (a.point, b.point)) <= 16.:
            offset += angle_diff(bearing(b.point, goal), bearing(a.point, goal))
            tangent += int(60. <= abs(angle_diff(heading, bearing(b.point, goal))) <= 145.)
    return {
        'frames': len(frames), 'discarded_segments': missed,
        'sample_s': _median(intervals), 'longest_sample_s': round(max(intervals), 3) if intervals else None,
        'moving_mps': _median(speed), 'turn_deg_s': _median(turns), 'arrow_vs_motion_deg': _median(arrows),
        'bend_radius_m': _median(radii), 'steps_over_diameter': long_steps,
        'closest_fix_m': round(min(gaps), 3) if gaps else None,
        'closest_chord_m': round(min(chords), 3) if chords else None,
        'cone_reversals': reversals, 'tangent_steps': tangent, 'net_turns_outside': round(offset / 360., 2),
    }


def _initial_turns(frames, goal):
    """Use every measured fast oblique approach, excluding jumps in the camera reading."""
    for a, b in zip(frames, frames[1:]):
        if not _segment(a, b) or a.camera is None or b.camera is None:
            continue
        if abs(angle_diff(b.camera, a.camera)) > 15.:
            continue
        dt = b.time - a.time
        speed = math.dist(a.point, b.point) / dt
        angle = abs(angle_diff(bearing(a.point, b.point), bearing(b.point, goal)))
        if (5. <= speed <= 16. and 3. <= math.dist(b.point, goal) <= 12. and 60. <= angle <= 145.
                and _closest(a.point, b.point, goal) > 2.4):
            yield a, b


def turn_distance(a, b, goal, interval, lag, brake, slow_speed):
    """Minimum horizontal separation over 4.2 s, with a hypothetical 90°/s turn cap."""
    from tasks.explore.minigames.race import _intercept
    from tasks.explore.minigames.race_turn import inside_turn

    if not 0. < interval <= 1. or not 0. <= lag < interval or slow_speed <= 0. or not _segment(a, b):
        raise ValueError('invalid simulation interval or starting pose')
    previous, point = a.point, b.point
    dt = b.time - a.time
    fast = math.dist(previous, point) / dt
    heading = bearing(previous, point)
    last = heading, fast
    closest = math.dist(point, goal)
    for _ in range(round(4.2 / interval)):
        distance = math.dist(point, goal)
        aim = _intercept(previous, point, goal, dt)
        # Compare the ordinary horizontal speed threshold with an earlier
        # slow command when the next turn cannot fit inside the remaining gap.
        error = abs(angle_diff(bearing(point, goal), heading))
        slow = distance < 5. or (brake and inside_turn(distance, fast, error, interval, lag))
        command = aim, min(fast, slow_speed) if slow else fast
        previous = point
        for (target, speed), duration in ((last, lag), (command, interval - lag)):
            count = max(1, math.ceil(duration / .025))
            step = duration / count
            for _ in range(count):
                turn = max(-90. * step, min(90. * step, angle_diff(target, heading)))
                angle = math.radians(heading + turn / 2)
                point = (point[0] + speed * step * math.sin(angle), point[1] + speed * step * math.cos(angle))
                heading += turn
                closest = min(closest, math.dist(point, goal))
        last, dt = command, interval
    return closest


def compare(frames, seed):
    """Vary sampling and lag independently. A smaller value is a closer pass, never a score."""
    from tasks.map.control.waypoint import FlyMotion

    goal = seed[:2]
    starts = list(_initial_turns(frames, goal))
    cases = []
    for speed in (FlyMotion.WALK_SPEED, 6.) if starts else ():
        for interval in (.35, .7):
            for lag in (.1, .3):
                row = {'sample_s': interval, 'lag_s': lag, 'slow_mps': speed}
                for early, key in ((False, 'baseline'), (True, 'early_slow')):
                    gaps = [turn_distance(a, b, goal, interval, lag, early, speed) for a, b in starts]
                    row[key] = {'median_min_m': _median(gaps), 'outside_2_4m': sum(d > 2.4 for d in gaps)}
                cases.append(row)
    return {'starts': len(starts), 'turn_cap_deg_s': 90., 'horizon_s': 4.2, 'cases': cases}


def report(pid, course, run, frames):
    """Use the returned controller index, even if a single OCR read is higher."""
    confirmed = []
    for stamp, count, point, height in run.confirmed:
        first = next((t for t, n in run.reads if n == count and t <= stamp), None)
        near = [f for f in frames if f.point and 0 <= stamp - f.time <= 1.5 and math.dist(f.point, point) <= .8]
        confirmed.append({
            'count': count, 'read_to_confirm_s': round(stamp - first, 3) if first is not None else None,
            'matched_frame_age_s': round(stamp - near[-1].time, 3) if near else None,
            'estimated_minus_seed_height_m': round(height - course.seeds[count-1][2], 3),
        })
    result = {
        'course': pid, 'frames': len(frames), 'controller_count': run.index, 'total': len(course.seeds),
        'highest_read': max((n for _, n in run.reads), default=None), 'confirmations': confirmed,
    }
    if run.index == len(course.seeds):
        return result
    marks = [t for t, n, _, _ in run.confirmed if n == run.index]
    if run.index and not marks:
        # Special launch handlers can advance without a normal flight HUD
        # event. Do not mix earlier poses into a different leg.
        result['leg_unaligned'] = True
        return result
    start = marks[-1] if marks else run.launch
    seed = course.seeds[run.index]
    leg = [f for f in frames if start <= f.time <= run.end]
    retry = next((t for t, n in run.retries if n == run.index + 1 and t >= start), None)
    result['next_seed'] = run.index + 1
    result['height_change_m'] = round(seed[2] - (course.seeds[run.index - 1] if run.index else course.start)[2], 3)
    result['observed'] = measure(leg, seed)
    if retry is not None:
        result['after_retry'] = measure([f for f in leg if f.time >= retry], seed)
    result['simulated_xy_only'] = compare(leg, seed)
    return result


def replay(pid, folder, log):
    from tasks.explore.minigames.data import minigame_spec
    from tasks.explore.minigames.race import Course

    spec = minigame_spec(pid)
    course = Course.from_spec(spec) if spec and spec.type == 2 else None
    if not course:
        raise ValueError('unknown course')
    with log.open(encoding='utf-8', errors='replace') as lines:
        run, files = align(folder, attempts(lines, pid, len(course.seeds)))
    return report(pid, course, run, list(track(files, spec, course)))


def main(args):
    if len(args) != 3 or not args[0].isdecimal():
        print('Run python -m dev_tools.race_replay COURSE_ID FRAME_DIRECTORY PROGRESS_LOG', file=sys.stderr)
        return 2
    cv2.setNumThreads(1)
    try:
        # Importing game resources may log local paths. Never forward them.
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            from alasio.logger import logger

            logger.set_level(60)
            result = replay(int(args[0]), Path(args[1]), Path(args[2]))
    except (OSError, ValueError, cv2.error):
        print('No usable flight. Check the course ID, original timestamps, frames and review log.', file=sys.stderr)
        return 1
    print(json.dumps(result, allow_nan=False, indent=2))
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
