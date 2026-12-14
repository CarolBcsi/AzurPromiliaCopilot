"""T02 ride courses. Guide 3202 requires every seed within the time limit."""
from __future__ import annotations

import math
import re
from dataclasses import dataclass

import cv2
import numpy as np
from alasio.base.timer import Timer
from alasio.logger import logger

from assets.base.popup.asset import POPUP_CONFIRM
from assets.explore.asset import (
    MG_DRAWER_GOLD,
    MG_DRAWER_SILVER,
    MG_DRAWER_START,
    MG_SUBMAP_CHALLENGE_CHECK,
    MG_SUBMAP_RESTART,
)
from module.base.button import get_button
from module.base.lang import game_lang
from module.ocr.ocr import DigitCounter, Ocr
from tasks.base.popup import (
    MINIGAME_START_BUTTON,
    OCR_MINIGAME_REWARD,  # noqa: F401 (the tests patch it here)
    OCR_MINIGAME_START,
    is_minigame_reward_header,
    is_minigame_start_label,
    read_minigame_reward_header,
)
from tasks.explore.minigames.data import MinigameSpec
from tasks.map.control.control import MountMotion
from tasks.map.control.waypoint import FlyMotion, GotoController, Waypoint
from tasks.map.resource.resource import angle_diff, bearing
from tasks.map.world.world import FAILED, SKIP


class SeedCounter(DigitCounter):
    def format_result(self, result):
        # PL20040: "2/15" became "2715" against the grass. Only repair the
        # separator in a whole numeric token. _score verifies the course total.
        # PL10048 and PL12061 are the two eight-seed courses. The compact
        # fraction 0/8 read as 018 throughout the entire PL10048 start.
        match = re.fullmatch(r'(0|[1-9]\d?)[17／]([1-9]\d|8)', result.replace(' ', ''))
        if match:
            current, total = int(match[1]), int(match[2])
            if current <= total:
                return current, total - current, total
        return super().format_result(result)


OCR_SEEDS = SeedCounter((108, 247, 175, 275), name='OCR_T02_SEEDS')
OCR_SHORT_SEEDS = Ocr((0, 0, 240, 100), name='OCR_T02_SHORT_SEEDS')
OCR_RACE_CLOCK = Ocr((631, 24, 696, 50), name='OCR_T02_CLOCK')


def _active(ui):
    return (ui._mg_is_challenge_hud() or ui.match_white(MG_SUBMAP_CHALLENGE_CHECK, similarity=.83)
            or ui.appear(MG_SUBMAP_RESTART))


def _score(ui, total):
    current, _, required = OCR_SEEDS.ocr_single_line(ui.device.image)
    if required == total and 0 <= current <= total:
        return current
    if current == 0 and required == 81 and total == 8 and game_lang() == 'cn':
        return _verify_short_start(ui.device.image)
    return None


def _verify_short_start(image):
    """PL12061: the dark tree past the eight was read as an extra digit during the countdown."""
    if getattr(image, 'shape', None) != (720, 1280, 3) or image.dtype != np.uint8:
        return None
    x1, y1, x2, y2 = OCR_SEEDS.area
    gray = cv2.cvtColor(image[y1:y2, x1:x2], cv2.COLOR_RGB2GRAY)
    ink = gray >= 188
    if (not 23 <= ink[:, 8:20].sum() <= 48 or not 8 <= ink[:, 22:32].sum() <= 22
            or not 26 <= ink[:, 34:47].sum() <= 51 or ink[:, 47:].any()
            or ink[:, 8:12].sum() < 5 or ink[:, 15:20].sum() < 5):
        return None
    # Check the slope of the slash, including when OCR appends a vertical stroke.
    ys, xs = np.nonzero(ink[:, 22:32])
    if not (8 <= np.ptp(ys) <= 16 and 2 <= np.ptp(xs) <= 6 and np.corrcoef(ys, xs)[0, 1] < -.75):
        return None
    canvas = np.zeros((100, 240, 3), np.uint8)
    digits = np.clip((gray[:, 5:51].astype(np.int16)-151)*4, 0, 255).astype(np.uint8)
    canvas[8:92, 43:197] = cv2.resize(digits, (154, 84), interpolation=cv2.INTER_CUBIC)[..., None]
    if re.fullmatch(r'0[/／17]8', OCR_SHORT_SEEDS.ocr_single_line(canvas).replace(' ', '')):
        return 0
    return None


@dataclass(frozen=True)
class Course:
    entrance: tuple
    start: tuple
    seeds: tuple
    kind: int
    gold: int
    limit: int
    boosts: frozenset[int] = frozenset()

    @classmethod
    def from_spec(cls, spec: MinigameSpec):
        # The entrance starts the dialogue. "start" is the actual race spawn, sometimes
        # 17 m away. Array order is the course order. "acc" is a boost, not a second seed.
        params = spec.parsed_params()
        seeds = tuple(spec.object_world_pos(o) for o in spec.objects_by_tag('point'))
        entrances, starts = spec.objects_by_tag('entrance'), spec.objects_by_tag('start')
        if not seeds or len(entrances) != 1 or len(starts) != 1 or spec.forbid_mount:
            return None
        try:
            kind = int(params.get('MountType', '0'))
            limit = int(params.get('challengeTime', params['tier1']))
            gold = int(params['tier3'])
        except (ValueError, KeyError):
            return None
        if kind not in (0, 1, 2) or (kind == 1 and spec.forbid_fly) or not 0 < gold <= limit:
            return None
        pads = [spec.object_world_pos(o) for o in spec.objects_by_tag('acc')] if kind == 2 else []
        boosts = frozenset(i for i, seed in enumerate(seeds) if any(math.dist(seed, p) <= 2.4 for p in pads))
        return cls(spec.object_world_pos(entrances[0]), spec.object_world_pos(starts[0]),
                   seeds, kind, gold, limit, boosts)


def crossed(previous, here, target, radius=2.4, *, max_span=12.):
    """The mount can cross a seed between two frames. Reject long gaps and side passes."""
    if math.dist(here, target[:2]) <= radius:
        return True
    if previous is None:
        return False
    dx, dz = here[0] - previous[0], here[1] - previous[1]
    length_sq = dx * dx + dz * dz
    if not 0 < length_sq <= max_span ** 2:
        return False
    t = ((target[0] - previous[0]) * dx + (target[1] - previous[1]) * dz) / length_sq
    if not 0 < t < 1:
        return False
    closest = previous[0] + t * dx, previous[1] + t * dz
    return math.dist(closest, target[:2]) <= radius


def _boost_crossing(previous, here, target, interval):
    """A long stride is a reason to read the counter, never a pickup on its own."""
    if previous is None or not .55 <= interval <= 1.25:
        return False
    span = math.dist(previous, here)
    if not 12. < span <= min(18., interval * MountMotion.SPEED_MAX):
        return False
    return crossed(previous, here, target, radius=1.8, max_span=18.)


def _finish_pair(previous, here, course, interval):
    """The HUD can vanish on the last two seeds of a short straight in one frame."""
    penultimate, last = course.seeds[-2:]
    if previous is None or not .1 <= interval <= 1.25 or math.dist(here, last[:2]) > 2.4:
        return False
    span = math.dist(previous, here)
    if not 4.8 < span <= min(18., interval * MountMotion.SPEED_MAX):
        return False
    if (math.dist(previous, penultimate[:2]) >= math.dist(previous, last[:2])
            or math.dist(here, penultimate[:2]) <= 2.4):
        return False
    return crossed(previous, here, penultimate, max_span=18.)


def _late_finish(course, here, score, fix):
    """Stay mounted through a late pickup on the last short straight in PL10039."""
    from tasks.explore.minigames.data import minigame_spec

    return (score == 14 and len(course.seeds) == 15 and course.kind == 0 and game_lang() == 'cn'
            and getattr(fix, 'plane', None) == 100000 and fix.local and fix.similarity >= .85 and fix.inlier >= .5
            and course == Course.from_spec(minigame_spec(10039))
            and min(math.dist(here, q[:2]) for q in course.seeds[-2:]) <= 4.5)


def _close_pair(course, index, here):
    """Two nearby orbs can register before the first crossing is localized."""
    if index + 2 >= len(course.seeds):
        return False
    a, b = course.seeds[index:index + 2]
    return (math.dist(a[:2], b[:2]) <= 12. and math.dist(here, b[:2]) <= 10.
            and math.dist(here, a[:2]) <= 18.)


def _overshot(previous, here, target):
    """The seed is now behind the moving mount. Do not drag a full turn around it."""
    if previous is None or math.dist(previous, here) < 1:
        return False
    remaining = math.dist(here, target[:2])
    return (2.4 < remaining < 18 and remaining > math.dist(previous, target[:2]) + .5
            and abs(angle_diff(bearing(previous, here), bearing(here, target))) > 105)


def _ground_flank(ui, here, seed):
    """Find a short lateral step around a confirmed blockage without dropping a seed."""
    from tasks.map.route.navmesh import WATER_TAG

    plane = ui.minimap.plane
    if plane not in (100000, 101000) or not 8. <= math.dist(here, seed[:2]) <= 18.:
        return None
    walk = ui.nav_walk(plane)
    mesh = getattr(walk, 'mesh', None)
    if mesh is None or mesh.tags is None or mesh.vertex_y is None:
        return None
    direct = walk.line(here, seed[:2])
    if not direct.is_blocked or direct.water or direct.steep:
        return None

    def clear(a, b):
        line = walk.line(a, b)
        if line.is_blocked or line.water or line.steep or not ui.nav_flight_clear_of_gates(plane, a, b):
            return False
        n = math.ceil(line.length / .5)
        last = None
        for i in range(n + 1):
            p = tuple(x + (y - x) * i / n for x, y in zip(a, b))
            floors = [t for t in mesh.candidates(p, radius=.4) if mesh.contains(t, p)]
            if not floors or any(mesh.tags[t] == WATER_TAG for t in floors):
                return False
            heights = [float(mesh.height(t, p)) for t in floors]
            if (max(heights) - min(heights) > .75 or abs(heights[0] - seed[2]) > 3.5
                    or (last is not None and abs(heights[0] - last) > .8)):
                return False
            last = heights[0]
        return True

    # PL10039: the straight retry had 2.93m of tree trunk in its
    # path. Both legs on the right are clear. The left leads into water.
    direction = bearing(here, seed)
    for offset in (90, -90, 105, -105, 120, -120, 135, -135):
        turn = math.radians(direction + offset)
        side = here[0] + 3.5 * math.sin(turn), here[1] + 3.5 * math.cos(turn)
        if clear(here, side) and clear(side, seed[:2]):
            return side
    return None


def _tight_bend(course, index):
    """A boost before a short turn can carry us past the entire next leg."""
    water_boost = course.kind == 2 and index in course.boosts
    if (course.kind != 0 and not water_boost) or index + 1 >= len(course.seeds):
        return False
    before = course.seeds[index - 1] if index else course.start
    seed, after = course.seeds[index:index + 2]
    # PL20039: water boost two carries the rider 14.76m in one frame,
    # already past the turn into a 22.34m leg at a 33.7 degree angle.
    if math.dist(seed[:2], after[:2]) > (23. if water_boost else 22.) or math.dist(before[:2], seed[:2]) < 1.:
        return False
    return abs(angle_diff(bearing(seed, after), bearing(before, seed))) >= (32. if water_boost else 45.)


def _coasting_to_seed(previous, here, seed, interval):
    """Pre-release only when the current velocity points through the pickup circle."""
    if previous is None or not 0 < interval <= 1.25:
        return False
    travelled = math.dist(previous, here)
    if not 1. <= travelled <= 12.:
        return False
    speed = travelled / interval
    if not 6 <= speed <= MountMotion.SPEED_MAX:
        return False
    distance = math.dist(here, seed[:2])
    if distance <= 2.4:
        return True
    # Include the observed frame age before the release reaches the mount.
    coast = MountMotion.COAST_RUN + speed * (min(interval / 2, .35) + MountMotion.INPUT_LAG)
    error = angle_diff(bearing(here, seed), bearing(previous, here))
    return (distance <= min(coast, 8.) and abs(error) < 40.
            and abs(distance * math.sin(math.radians(error))) <= 1.8)


def _intercept(previous, here, target, interval):
    """Aim from the estimated position when the steering correction will take effect.

    On PL20040 a 15 m/s boost covered most of a seed radius between reading the
    minimap and moving the stick. Keep the uncorrected bearing near the centre
    and on discontinuities, and never use this estimate as proof of a pickup.
    """
    direct = bearing(here, target)
    if previous is None or not .1 <= interval <= 1.25 or math.dist(here, target[:2]) < 3.:
        return direct
    dx, dz = here[0] - previous[0], here[1] - previous[1]
    speed = math.hypot(dx, dz) / interval
    if not 4. <= speed <= MountMotion.SPEED_MAX:
        return direct
    ahead = min(.25, 3. / speed, .55 * math.dist(here, target[:2]) / speed) / interval
    aim = bearing((here[0] + dx * ahead, here[1] + dz * ahead), target)
    return (direct + max(-20., min(20., angle_diff(aim, direct)))) % 360.


def _drawer(ui, course):
    if not ui.appear(MG_DRAWER_START):
        return False
    if ui.appear(MG_DRAWER_GOLD) and ui.appear(MG_DRAWER_SILVER):
        return True
    # PL10077 and PL12061: five paragraphs of flight instructions
    # move both medals down 124px. The Start button stays in place.
    # Search the original icon templates without moving their saved buttons.
    image = ui.device.image
    if course.kind != 1 or getattr(image, 'shape', None) != (720, 1280, 3):
        return False
    return all(any(t.match(image, similarity=.88, search=area) for t in get_button(icon).templates)
               for icon, area in ((MG_DRAWER_GOLD, (804, 427, 859, 478)), (MG_DRAWER_SILVER, (804, 459, 859, 510))))


def _recross(stick, ui, course, index, approach, timer):
    """Release, then retrace a measured approach if still inside a missed pickup.

    PL20040 crossed the nominal circle at 2/15. Reassigning the same seed while
    still in the circle would pass it again without moving. Only back out along
    the observed short segment, never towards an invented detour or an obstacle.
    """
    stick.release()
    seed = course.seeds[index]
    if course.kind == 1 or approach is None:
        return False
    previous = None
    # One short backtrack at most. A stationary or invalid fix cannot prolong it.
    try:
        for _ in ui.loop(skip_first=False, timeout=Timer(3.5)):
            if (timer.reached() or not ui.is_in_main() or not _active(ui)
                    or not ui.is_mounted() or ui.appear(POPUP_CONFIRM) or ui.is_field_combat()):
                return False
            fix = ui.minimap.update(ui.device.image, rotation=False)
            if (fix.position is None or fix.camera is None or not fix.local
                    or fix.similarity < .68 or fix.inlier < .42):
                return False
            here = fix.position
            if previous is not None and math.dist(previous, here) > 12.:
                return False
            if not 2.4 < math.dist(approach, seed[:2]) <= 12. or math.dist(here, approach) > 12.:
                return False
            if math.dist(here, seed[:2]) > 2.4:
                return True
            stick.camera = (fix.camera + GotoController.CONE_OFFSET) % 360
            stick.steer(bearing(here, approach), run=False)
            previous = here
        return False
    finally:
        stick.release()


def _stalled_sign(ui, spec, course):
    """PL12061: the sign blocked a 1.15m approach but showed its row at 1.27m."""
    from tasks.explore.minigames.runner import find_safe_interact_row

    previous = None
    for _ in ui.loop(skip_first=False, timeout=3.):
        if (not ui.is_in_main() or ui.appear(POPUP_CONFIRM) or ui.is_field_combat() or _active(ui)
                or ui.is_flying() or ui.is_mounted()):
            return None
        fix = ui.minimap.update(ui.device.image, rotation=False)
        if (fix.position is None or not fix.local or fix.plane != spec.plane or fix.similarity < .68
                or fix.inlier < .42 or math.dist(fix.position, course.entrance[:2]) > 1.5):
            return None
        hit = find_safe_interact_row(ui.device.image, keywords=('坐骑挑战',))
        if not hit or hit[0] != '坐骑挑战':
            previous = None
            continue
        if previous is not None and math.dist(previous, fix.position) <= .3:
            logger.info(f'T02 pl={spec.id}: verified the ride prompt after stopping at {fix.position}')
            ui.device.click(hit[1])
            return hit[0]
        previous = fix.position
    return None


def _start(ui, spec, course):
    if not ui._mg_move_to(spec.plane, course.entrance, threshold=1.8, allow_fly=not spec.forbid_fly, timeout=20.0):
        return False
    ui._mg_dismount()
    # PL10048: the sign is beside three gatherables. A camera drag beginning
    # on the interaction list opened the race drawer and the "overlay" return
    # immediately closed it. The preview sets its own camera on the starting line.
    if ui.is_in_main():
        keywords = ('坐骑挑战', '开启挑战', '挑战开始', '开始挑战')
        trigger = ui._mg_trigger_prompt(spec, keywords=keywords, wait_s=3.5)
        if (trigger is None and ui.is_in_main() and not ui.appear(POPUP_CONFIRM)
                and not ui.is_field_combat() and not _active(ui)):
            from tasks.explore.minigames.race_sign_turn import retry_flight_sign

            retry = retry_flight_sign(ui, spec, course) if spec.id == 10077 and game_lang() == 'cn' else None
            if retry is not None:
                if not retry:
                    return False
                trigger = '坐骑挑战'
            elif spec.id == 20117 and game_lang() == 'cn':
                from tasks.explore.minigames.race_water_sign import retry_water_sign

                if not retry_water_sign(ui, spec, course):
                    return False
                trigger = '坐骑挑战'
            else:
                # PL10039: the only visible row was a shrub at 1.76 m. Recheck
                # from the sign itself before leaving, without any camera drags.
                arrived = ui._mg_move_to(spec.plane, course.entrance, threshold=1.15, speed='walk', allow_fly=False,
                                         timeout=7.)
                if not arrived and spec.id == 12061 and game_lang() == 'cn':
                    trigger = _stalled_sign(ui, spec, course)
                elif not arrived and spec.id == 20041 and game_lang() == 'cn':
                    from tasks.explore.minigames.race_water_sign import stalled_water_sign

                    if not stalled_water_sign(ui, spec, course):
                        return False
                    trigger = '坐骑挑战'
                elif arrived and ui.is_in_main() and not ui.is_field_combat():
                    ui._mg_face_nearby(course.entrance)
                    if ui.is_in_main() and not ui.appear(POPUP_CONFIRM) and not ui.is_field_combat():
                        trigger = ui._mg_trigger_prompt(spec, keywords=keywords, wait_s=2.5)
        if not trigger or trigger == 'overlay':
            if not _drawer(ui, course):
                return False
        else:
            ui._mg_settle(1.4)
    elif not _drawer(ui, course):
        return False
    previous = None
    started = False
    anchored = False
    first_gap = math.dist(course.start[:2], course.seeds[0][:2])
    first_at_start = first_gap <= 2.4
    # 10039 showed a 12 s fly-through of the race *after* 开始, followed by 3-2-1.
    # Keep the race clock separate from the preview and check the seed total on two frames.
    for _ in ui.loop(skip_first=False, timeout=Timer(35.0)):
        if ui.appear(POPUP_CONFIRM):
            break
        on_map = ui.is_in_main()
        if started and on_map and _active(ui):
            score = _score(ui, len(course.seeds))
            airborne = (spec.id in (10041, 10053) and game_lang() == 'cn' and score == 0
                        and ui.is_flying() and ui.is_fly_up_visible())
            if (course.kind == 1 or airborne) and not anchored and score in (0, 1):
                # The fly-through can last long enough to lose the old
                # minimap. A full search on PL12061 took 1.94s and the
                # first confirmed position arrived after the flight gap limit.
                ui.minimap.set_plane(spec.plane, position=course.start[:2], radius=40.)
                anchored = True
            nearby = False
            if course.kind == 1 and not first_at_start and first_gap <= 6. and score == 1:
                # PL10077: the countdown carries the rider through the
                # first orb. Both 1/13 frames were within 2.4m of it.
                fix = ui.minimap.update(ui.device.image, rotation=False)
                nearby = (fix.position is not None and fix.plane == spec.plane and fix.local
                          and fix.similarity >= .68 and fix.inlier >= .42
                          and math.dist(fix.position, course.seeds[0][:2]) <= 2.4)
                if not nearby:
                    previous = None
                    continue
            # PL10048 starts 1.07 m from its first seed. The mount is moved
            # several metres automatically before control passes to the player.
            if score == previous and (score == 0 or (score == 1 and (first_at_start or nearby))):
                return True
            previous = score
            continue
        previous = None
        if on_map or ui.handle_guide_card(interval=1.0) or started:
            continue
        if _drawer(ui, course):
            ui.device.click(MG_DRAWER_START)
            started = True
            continue
        header = read_minigame_reward_header(ui.device.image)
        if not is_minigame_reward_header(header):
            continue
        label = OCR_MINIGAME_START.ocr_single_line(ui.device.image).replace(' ', '')
        if is_minigame_start_label(label):
            ui.device.click(MINIGAME_START_BUTTON)
            started = True
    logger.warning(f'T02 pl={spec.id}: race HUD missing after the entrance')
    return False


def _wait_flight_clock(ui, spec, course):
    """Wait for control to pass from the automatic countdown to the player."""
    previous = None
    for _ in ui.loop(skip_first=False, timeout=Timer(9., count=3)):
        if (not ui.is_in_main() or ui.appear(POPUP_CONFIRM) or ui.is_field_combat()
                or not _active(ui) or not ui.is_flying()):
            return False
        # PL10077 already showed 1/13 for the whole 3-2-1 sequence.
        # Holding through it left the joystick down and the rider still
        # for 16s. PL12061 counted the same delay as 12m of false climb.
        text = OCR_RACE_CLOCK.ocr_single_line(ui.device.image).replace(' ', '')
        if not re.fullmatch(r'\d{2}[:：][0-5]\d', text):
            previous = None
            continue
        left = 60 * int(text[:2]) + int(text[3:])
        if not course.limit - 8 <= left <= course.limit:
            previous = None
            continue
        fix = ui.minimap.update(ui.device.image, rotation=False)
        if (not fix.local or fix.plane != spec.plane or fix.position is None
                or fix.similarity < .68 or fix.inlier < .42):
            previous = None
            continue
        if math.dist(fix.position, course.start[:2]) > 8.:
            return False
        if previous and 0 < previous[0] - left <= 3 and math.dist(previous[1], fix.position) <= .55:
            score = _score(ui, len(course.seeds))
            if score == 0 or (score == 1 and math.dist(fix.position, course.seeds[0][:2]) <= 2.4):
                logger.info(f'T02 pl={spec.id}: clock running at {left}s, launch at {fix.position}, HUD={score}')
                return True
        previous = left, fix.position
    return False


def _air_crossing(previous, here, before, height, seed, span):
    """Interpolate height at closest approach, including a nearly vertical crossing."""
    end = (*here, height)
    if math.dist(end, seed) <= 2.4:
        return True
    if previous is None or math.dist(previous, here) > span:
        return False
    start = (*previous, before)
    vector = tuple(b - a for a, b in zip(start, end))
    length = sum(v * v for v in vector)
    if not length:
        return False
    t = sum((b - a) * v for a, b, v in zip(start, seed, vector)) / length
    return 0. < t < 1. and math.dist(tuple(a + v * t for a, v in zip(start, vector)), seed) <= 2.4


def _launch_heading(fix, previous, course):
    """Only substitute an arrow on the straight automatic run through the first orb."""
    yaw = getattr(fix, 'rotation', None)
    if yaw is None or previous is None or not fix.local or len(course.seeds) < 2:
        return None
    before, direction = previous
    first, second = course.seeds[:2]
    if (math.dist(fix.position, before) > .35 or math.dist(fix.position, first[:2]) > 1.
            or abs(angle_diff(yaw, direction)) > 6.
            or abs(angle_diff(yaw, bearing(course.start, first))) > 12.
            or abs(angle_diff(yaw, bearing(fix.position, second))) > 12.):
        return None
    return yaw - GotoController.CONE_OFFSET


def _late_flight_pair(course, index, here, height):
    """The HUD counts pickups, without identifying which of two nearby orbs registered."""
    if course.kind != 1 or index + 2 >= len(course.seeds) or game_lang() != 'cn':
        return False
    lower, upper = course.seeds[index:index + 2]
    return (5. <= math.dist(lower[:2], upper[:2]) <= 9. and 4. < upper[2] - lower[2] <= 7.
            and math.dist(here, upper[:2]) <= 1.4 and abs(upper[2] - height) <= 5.5)


def _climb_retry(course, index, distance):
    """Only PL12061's upper four orbs have been checked for room below the seed."""
    from tasks.explore.minigames.data import minigame_spec

    if course.kind != 1 or index < 4 or distance > 1.4 or game_lang() != 'cn':
        return False
    seed = course.seeds[index]
    if seed[2] - course.start[2] < 70. or seed[2] - course.seeds[index - 1][2] < 16.:
        return False
    spec = minigame_spec(12061)
    return spec is not None and spec.plane == 100000 and course == Course.from_spec(spec)


def _opening_double(course, previous, here, dt, fix):
    """PL10077: 1/13 turned into 3/13 as the automatic launch crossed two close orbs."""
    from tasks.explore.minigames.data import minigame_spec

    if (game_lang() != 'cn' or course.kind != 1 or len(course.seeds) != 13 or previous is None
            or getattr(fix, 'plane', None) != 100000 or not .15 <= dt <= 1.4
            or course != Course.from_spec(minigame_spec(10077))):
        return False
    second, third = course.seeds[1:3]
    return (3. <= math.dist(previous, second[:2]) <= 6.6 and math.dist(here, third[:2]) <= 2.4
            and crossed(previous, here, second, radius=1.6, max_span=min(12., dt * 15.)))


def _downhill_brake(distance, speed, dt, drop, down):
    """Reserve time for the remaining descent and one delayed steering frame."""
    descent = max(0., drop - .8) / down
    # 19:44:52: a .52 s interval was followed by a 1.04 s gap at the
    # marker. A fast screenshot just before OCR is a poor lag estimate.
    reaction = min(.8, max(.6, dt)) + FlyMotion.INPUT_LAG
    return distance <= 2.4 + speed * (descent + reaction)


def _third_descent(ui, previous, fix, dt, height, seed, down, reason=None):
    """PL12081, after the second pickup. Adjust steering only on the inbound slope."""
    from tasks.explore.minigames.cage_route import _floor, _samples
    from tasks.explore.minigames.race_river import _flying, _valid

    if (not _valid(fix) or not _flying(ui, reason=reason) or not ui._has_nav_context()
            or not math.isfinite(height) or not ui.nav_flight_clear_of_gates(fix.plane, fix.position, seed[:2])
            or ui.nav_gate_at(fix.plane, fix.position)):
        return None
    here = fix.position
    unchanged = height, False, None
    if (previous is None or not .2 <= dt <= 1.4 or not all(map(math.isfinite, previous))
            or not (fix.similarity >= .85 and fix.inlier >= .5)
            or not 288. <= here[0] <= 295. or not -597. <= here[1] <= seed[1] + 2.4):
        return unchanged
    speed = math.dist(previous, here) / dt
    gap = math.dist(here, seed[:2])
    if (not 2.5 <= speed <= 16. or math.dist(previous, seed[:2]) <= gap + .6
            or abs(angle_diff(bearing(previous, here), 350.)) > 35.):
        return unchanged
    mesh = getattr(ui.nav_walk(fix.plane), 'mesh', None)
    if mesh is None or mesh.tags is None or mesh.vertex_y is None:
        return None
    # 19:44:51: dead reckoning reached 192.7 m while the only dry
    # floor was still at 198.1 m. Do not count descent through rock.
    floor = _floor(mesh, here)
    if floor is None or not seed[2] <= floor <= seed[2] + 7.:
        return unchanged
    height = max(height, floor)
    brake = _downhill_brake(gap, speed, dt, height - seed[2], down)
    # A direct line from the second seed crosses the tree cutout at
    # (289.8,-581). Only turn toward the east side while it is ahead.
    east = (291.6, -582.4)
    if east[1] - here[1] < 2.5:
        return height, brake, None
    if (ui.nav_gate_at(fix.plane, east)
            or not ui.nav_flight_clear_of_gates(fix.plane, here, east)
            or not ui.nav_flight_clear_of_gates(fix.plane, east, seed[:2])):
        return None
    for a, b in ((here, east), (east, seed[:2])):
        for offset in (-.4, 0., .4):
            last = None
            for x, z in _samples(a, b, .25):
                y = _floor(mesh, (x + offset, z))
                if y is None or not seed[2] <= y <= seed[2] + 7. or (last is not None and abs(y - last) > .4):
                    return height, brake, None
                last = y
    aim = _intercept(previous, here, east, dt)
    if abs(angle_diff(aim, bearing(here, seed))) > 25.:
        return height, brake, None
    return height, brake, aim


def _fly_race(ui, course, timer, stick, *, took_off):
    """Keep vertical control independent of the minimap's planar steering."""
    from tasks.explore.minigames.race_cave_launch import FirstClimb
    from tasks.explore.minigames.race_descent import SecondDescent
    from tasks.explore.minigames.race_fourth_bend import fourth_bend
    from tasks.explore.minigames.race_fris_clock import departure_agrees, departure_view
    from tasks.explore.minigames.race_fris_cone import FrisLaunch

    descent = SecondDescent.for_course(course, took_off=took_off)
    first_climb = None if took_off else FirstClimb.for_course(course)
    slowing = False
    retry_turn = None
    launch_cone = FrisLaunch.for_course(course, took_off=took_off)
    departure = None if took_off else departure_view(ui, course)
    if not took_off and course.kind == 1 and len(course.seeds) == 23:
        from tasks.explore.minigames.race_ridge_cone import RidgeLaunch

        launch_cone = RidgeLaunch.for_course(course)
    seeds = course.seeds
    up = 3. if ui.nav_fly_has_stamina is True else 4.
    down = 6.5
    # A jump launch has some lift even at climb_s=0. This is a steering
    # estimate only. A race that started mounted already has a spawn height.
    height = course.start[2] + (1.5 if took_off else 0.)
    rate = 0.
    index = 0
    previous = None
    last_time = timer.current_time()
    pending = None
    predicted = None
    revisit = None
    retried = False
    backtrack = None
    vertical_return = 0.
    retry_lift = 0.
    approach = None
    lost = Timer(2.5)
    last_score = None
    early_pair = None
    first_pass = None
    deadline = last_time + 16.
    launch = None
    low = False
    recheck = False
    if not took_off and course.kind == 1 and len(seeds) in (8, 13):
        if len(seeds) == 13:
            from tasks.explore.minigames.race_fris_first import fris_first

            first = fris_first(ui, course, timer, stick)
        else:
            from tasks.explore.minigames.race_ascent import first_ascent

            first = first_ascent(ui, course, timer, stick)

        if first is False:
            return False
        if first:
            index = last_score = 1
            height = seeds[0][2]
            last_time = timer.current_time()
            deadline = last_time + 16.
            logger.info(f'T02: confirmed the first pickup at 1/{len(seeds)} from {course.start}')
            if len(seeds) == 13:
                from tasks.explore.minigames.race_fris_lift import fris_lift_second

                passed = fris_lift_second(ui, course, timer, stick, last_time)
                if passed is False:
                    return False
                if passed:
                    index = last_score = 2
                    height = seeds[1][2]
                    last_time = timer.current_time()
                    deadline = last_time + 16.
                    logger.info('T02 pl=20116: confirmed second pickup at 2/13')
    for _ in ui.loop(skip_first=False):
        now = timer.current_time()
        dt = now - last_time
        last_time = now
        if timer.reached() or now > deadline or dt > 2.5:
            return False
        if not ui.is_in_main() or ui.appear(POPUP_CONFIRM) or ui.is_field_combat():
            return False
        active = _active(ui)
        if active:
            if not ui.is_flying() or ui.is_fly_up_locked():
                return False
            stamina = ui.flight_stamina()
            if stamina is not None and stamina < ui.FLY_STAMINA_LAND_MIN:
                stick.release()
                stick.fly_vertical_release()
                if (stamina == 0. and not took_off and course.kind == 1 and not low and index == 2 and not rate
                        and previous is not None and retried and predicted is None and pending is None
                        and last_score == 2 and ui.nav_fly_has_stamina is False):
                    from tasks.explore.minigames.race_third_flash import verify_retry

                    if not verify_retry(ui, course, timer, previous, deadline):
                        return False
                    low = True
                    previous = approach = last_score = None
                    last_time = timer.current_time()
                    continue
                if (stamina == 0. and not took_off and course.kind == 0 and not low and not index and not rate
                        and previous is not None and not retried and predicted is None and pending is None
                        and ui.nav_fly_has_stamina is False):
                    from tasks.explore.minigames.race_flash import review_first_arc, verify_first_orb

                    reviewed = review_first_arc(ui, course, timer, previous, deadline)
                    if reviewed is False:
                        return False
                    if reviewed:
                        low = True
                        previous = approach = last_score = None
                        last_time = timer.current_time()
                        continue
                    if not verify_first_orb(ui, course, timer, previous):
                        return False
                    logger.info('T02 pl=10053: 1/13 confirmed after the first pickup flash')
                    index = last_score = 1
                    height = seeds[0][2]
                    low = True
                    previous = approach = None
                    last_time = timer.current_time()
                    deadline = last_time + 16.
                    continue
                # PL12061: orange ground during the countdown produced
                # one empty reading. Release and reacquire two clean
                # frames only on a previously verified stamina-free mount.
                if low or ui.nav_fly_has_stamina is not False or index or rate or previous is not None:
                    return False
                low = recheck = True
                launch = None
                continue
            if recheck:
                recheck = False
                continue
        # A long screenshot still leaves the vertical contact held for its
        # entire duration. Estimate where it will be when release takes effect.
        before = height
        height += rate * dt
        opening = (active and not took_off and index <= 1 and now <= 7.
                   and math.dist(course.start, seeds[0]) <= 6.)
        fix = ui.minimap.update(ui.device.image, rotation=opening)
        camera = fix.camera if fix.position is not None else None
        valid = fix.position is not None and fix.local and fix.similarity >= .68 and fix.inlier >= .42
        if (launch_cone is not None and active and index == 0 and not retried
                and (now <= 7. or (course.kind == 1 and len(seeds) == 23 and now <= deadline - 9.))
                and valid and camera is not None):
            camera = launch_cone.camera(ui, fix)
        launch_score = None
        if valid and opening and camera is None and getattr(fix, 'rotation', None) is not None:
            # PL10077: the cone disappeared behind a map icon, but
            # the arrow stayed at 161–162° on the first marked orb.
            camera = _launch_heading(fix, launch, course)
            launch = fix.position, fix.rotation
            if camera is not None:
                launch_score = _score(ui, len(seeds))
                if launch_score != 1:
                    camera = None
        else:
            launch = None
        if departure is not None and valid and camera is not None:
            # Keep both contacts up on a reflected heading. Reuse the
            # ordinary lost-fix timeout and require a fresh camera reading.
            if departure_agrees(departure, ui.device.image, fix):
                departure = None
            else:
                if not lost.started():
                    logger.info(f'T02: waiting for a fresh launch view at {fix.position}, '
                                f'clock heading={departure[0].camera:.1f}°, current={camera:.1f}°')
                camera = None
        if not valid or camera is None:
            stick.release()
            stick.fly_vertical_release()
            previous = last_score = None
            rate = 0.
            if (not active or first_pass is not None or early_pair is not None
                    or revisit is not None or retry_lift or lost.start().reached()):
                return False
            continue
        lost.clear()
        ui.device.stuck_record_clear()
        here = fix.position
        stick.camera = (camera + GotoController.CONE_OFFSET) % 360.
        seed = revisit if revisit is not None and retried else seeds[index]
        distance = math.dist(here, seed[:2])
        if retry_lift and (distance > 1.4 or dt > .95 or getattr(fix, 'plane', None) != 100000):
            return False
        span = min(18., max(2.4, dt * FlyMotion.SPEED_MAX))
        crossing = crossed(previous, here, seed, max_span=span)
        through = crossing and _air_crossing(previous, here, before, height, seed, span)
        if not active:
            # The natural transition may clear the HUD on contact. The
            # caller still requires the separate finish-line reward check.
            # The last contact can stop movement halfway through a long
            # descent. Require the current vertical interval to overlap
            # the pickup band and actual proximity in the horizontal plane.
            low, high = sorted((before, height))
            return (index == len(seeds) - 1 and predicted is None
                    and (through or (distance <= 2.4 and low - 2.4 <= seed[2] <= high + 2.4)))
        score = None
        if (not index and not took_off and course.kind == 0 and not low and not rate and not crossing
                and previous is not None and last_score == 0 and not retried and pending is None
                and predicted is None and 1.1 <= dt <= 1.65):
            from tasks.explore.minigames.race_flash import long_first_pass

            if long_first_pass(course, previous, fix, dt, height):
                # The launch crossed the first orb between two slow
                # screenshots. Release before OCR, then use a second
                # live 1/13 for the usual stable-score path below.
                stick.release()
                stick.fly_vertical_release()
                if _score(ui, len(seeds)) != 1:
                    return False
                first_pass = here, ui.device.image[120:540:8, 240:1060:8].copy()
                previous, last_score = None, 1
                continue
        if (distance <= 8. or crossing or pending is not None or predicted is not None or backtrack is not None
                or early_pair is not None
                or revisit is not None
                or last_score == index + 1):
            score = launch_score if launch_score is not None else _score(ui, len(seeds))
        stable = score is not None and score == last_score
        if first_pass is not None:
            delta = cv2.absdiff(first_pass[1], ui.device.image[120:540:8, 240:1060:8])
            if (not stable or score != 1 or dt > 1.8 or getattr(fix, 'plane', None) != 100000
                    or not (fix.similarity >= .8 and fix.inlier >= .5)
                    or math.dist(here, first_pass[0]) > 6. or not 4. <= math.dist(here, seeds[1][:2]) <= 12.
                    or np.count_nonzero(delta.max(axis=2) > 20) < 8):
                return False
            first_pass = None
            logger.info('T02 pl=10053: verified the first orb after a long frame')
        if (not took_off and index == 1 and not retried and predicted is None and pending is None
                and score == 3 and last_score == 1 and _opening_double(course, previous, here, dt, fix)):
            # Do not steer back towards #2 while waiting for a fresh read.
            stick.release()
            stick.fly_vertical_release()
            rate = 0.
            early_pair = here, ui.device.image[120:540:8, 240:1060:8].tobytes()
            previous, last_score = here, score
            continue
        prior_score, last_score = last_score, score
        # A missing read may look ahead for one frame only. Do not book
        # that pickup until the HUD catches up. If it stays behind, stop
        # here and retry the original target rather than chaining guesses.
        pair = (predicted is not None and score == index + 2
                and _air_crossing(previous, here, before, height, seeds[index + 1], span))
        if early_pair is not None:
            if (not stable or score != 3 or getattr(fix, 'plane', None) != 100000 or dt > 1.5
                    or math.dist(here, early_pair[0]) > 7. or math.dist(here, seeds[2][:2]) > 6.
                    or early_pair[1] == ui.device.image[120:540:8, 240:1060:8].tobytes()):
                return False
            early_pair = None
            previous = None
            pair = True
            height = seeds[2][2]
            logger.info('T02 pl=10077: confirmed 1/13 to 3/13 across the opening pair')
        pickup = pair or (score == index + 1 and (crossing or stable or predicted is not None))
        # SecondDescent is restricted to the verified CN 12081 layout.
        # Check the ground only after making the normal pickup decision.
        slope_aim = None
        downhill = (descent is not None and (index == 2 or (index == 1 and pickup and score == 2))
                    and predicted is None and not retried and pending is None
                    and previous is not None and math.dist(previous, here) > .6
                    and getattr(fix, 'plane', None) == 100000 and callable(getattr(ui, '_has_nav_context', None)))
        if downhill:
            frame = ui.device.image
            rejected = []
            leg = _third_descent(ui, previous, fix, dt, height, seeds[2], down, rejected.append)
            checked = timer.current_time()
            if (frame is not ui.device.image or timer.reached()
                    or checked > deadline or checked - now > 2.5):
                return False
            if leg is None:
                if (rejected != ['plate'] or index != 2 or score is not None or prior_score != 2
                        or rate != -down or vertical_return or retry_lift or backtrack or revisit or crossing):
                    return False
                resumed = descent.wait_third(ui, course, timer, stick, previous, fix, dt, height, now, deadline)
                if resumed is None:
                    return False
                now, fix, leg = resumed
                last_time = now
                here = fix.position
                previous = None
                rate = 0.
                distance = math.dist(here, seed[:2])
                stick.camera = (fix.camera + GotoController.CONE_OFFSET) % 360.
            height, brake, slope_aim = leg
            if brake and not slowing:
                logger.info(f'T02 pl=12081: slow on descent at {here}, height={height:.1f}m')
                slowing = True
        if pickup:
            # PL10077: after a provisional crossing at #4 the HUD stayed
            # at 3/13 for two frames. The fourth pickup only registered
            # within .56m of #5. Keep the lower orb as a retry candidate.
            revisit = (seed if pending is not None and not retried and not pair and stable
                       and _late_flight_pair(course, index, here, height) else None)
            if retry_lift:
                # Only a new count near the same orb can re-anchor the steering estimate.
                height = seed[2]
                retry_lift = 0.
            index = score
            logger.info(f'T02: flight HUD {index}/{len(seeds)} at {here}, estimated height={height:.1f}m')
            if index == len(seeds):
                return True
            if (launch_cone is not None and course.kind == 2 and index == 1 and not took_off
                    and not retried and predicted is None):
                from tasks.explore.minigames.race_fris_second import fris_second

                passed = fris_second(ui, course, timer, stick, fix, height, rate, now)
                if passed is False:
                    return False
                if passed:
                    index = last_score = 2
                    height = seeds[1][2]
                    rate = vertical_return = retry_lift = 0.
                    predicted = pending = backtrack = approach = previous = revisit = None
                    retried = False
                    last_time = timer.current_time()
                    deadline = last_time + 16.
                    continue
            if index == 6 and course.kind == 2 and getattr(fix, 'plane', None) == 100000:
                from tasks.explore.minigames.race_river import river_pass

                passed = river_pass(ui, course, timer, stick, fix, height, rate)
                if passed is False:
                    return False
                if passed:
                    index = last_score = 7
                    height = seeds[index - 1][2]
                    rate = vertical_return = retry_lift = 0.
                    predicted = pending = backtrack = approach = previous = revisit = None
                    retried = False
                    last_time = timer.current_time()
                    deadline = last_time + 16.
                    continue
            seed = seeds[index]
            distance = math.dist(here, seed[:2])
            predicted = pending = backtrack = approach = None
            if revisit is not None:
                pending = now
            vertical_return = 0.
            retried = False
            deadline = now + 16.
        elif predicted is not None:
            pending, predicted = predicted, None
        elif (descent is not None and index == 1 and pending is None and not retried
              and descent.return_crossing(ui, fix, previous, dt, score, stable)):
            pending = now
        elif (pending is None and index + 1 < len(seeds) and not retried
              and ((score is None and through)
                   or (score == index + 1 and crossed(previous, here, seed, radius=3., max_span=span)))):
            # PL10053: 1/13 appeared 2.62m beyond the first orb. Allow
            # one provisional turn only. Verify again even outside 8m.
            logger.info(f'T02: predicted flight crossing {index + 1}, awaiting HUD')
            predicted = now
            seed = seeds[index + 1]
            distance = math.dist(here, seed[:2])
        elif (distance <= 1.4 and backtrack is None and not vertical_return and pending is None
              and (height >= seed[2] + retry_lift - 1.15 if retry_lift else abs(height - seed[2]) <= 1.15)):
            pending = now
        if pending is not None:
            stick.release()
            stick.fly_vertical_release()
            rate = 0.
            previous = None
            if (now == pending and index == 4 and score == 4 and course.kind == 2
                    and not took_off and not retried and revisit is None and predicted is None):
                from tasks.explore.minigames.race_river_fifth import retry_fifth

                passed = retry_fifth(ui, course, timer, stick, fix, height, now, deadline)
                if passed is False:
                    return False
                if passed:
                    index = last_score = 5
                    height = seeds[4][2]
                    rate = vertical_return = retry_lift = 0.
                    predicted = pending = backtrack = approach = previous = revisit = None
                    retried = False
                    last_time = timer.current_time()
                    deadline = last_time + 16.
                    continue
            if now - pending > 3.5:
                return False
            if now - pending < 1.3 or not stable:
                continue
            if score != index or (retried and revisit is None):
                return False
            pending = None
            # Re-enter from the measured inbound leg. A vertical stack
            # (PL20134 seeds 12/13) has no horizontal approach to retrace.
            if revisit is not None:
                if distance > 2.4:
                    return False
                if not retried:
                    # The count stayed one short over the upper orb.
                    # Estimate height from this contact for steering
                    # only. Do not book either orb without a HUD change.
                    height = seeds[index][2]
                    seed = revisit
                    logger.info(f'T02: checking lower seed {index} from {here} at HUD {score}/{len(seeds)}')
                else:
                    # The first increment might have been late. Return
                    # to the upper orb once if the lower one was empty.
                    revisit = None
                    seed = seeds[index]
                distance = math.dist(here, seed[:2])
            elif distance <= 2.4:
                if (ui.nav_fly_has_stamina is False and dt <= .95 and abs(height - seed[2]) <= 1.15
                        and getattr(fix, 'plane', None) == 100000 and _climb_retry(course, index, distance)):
                    # PL12061 climbs 139m. A 2.5% rate error leaves the mount
                    # 3.5m off despite a centred minimap fix. Spend the existing
                    # single retry crossing the height band instead of flying
                    # out and back at the height that already missed.
                    retry_lift = 3.5
                    vertical_return = -down
                elif approach is not None:
                    backtrack = approach
                elif index and abs(seeds[index - 1][2] - seed[2]) > 4.:
                    vertical_return = up if seeds[index - 1][2] > seed[2] else -down
                else:
                    return False
            retried = True
            if revisit is None:
                logger.info(f'T02: flight retry seed {index + 1} at {here}')
                if index in (1, 4) and not took_off and not retry_lift and not vertical_return and backtrack is None:
                    from tasks.explore.minigames.race_turn import RetryTurn

                    retry_turn = RetryTurn.for_course(course, index)
        if backtrack is not None:
            if math.dist(here, backtrack) > 14.:
                return False
            if distance <= 3.:
                stick.steer(bearing(here, backtrack), run=False)
                previous = None
                continue
            backtrack = None
        if predicted is None and 3.5 <= distance <= 12.:
            approach = here
        if (index == 2 and course.kind == 1 and not took_off and not retried and predicted is None
                and seed == seeds[2] and fourth_bend(ui, course, previous, fix, dt, height, score)):
            stick.release()
            stick.fly_vertical_release()
            rate = 0.
            previous = here
            continue
        delta = seed[2] - height + retry_lift
        # A single slow frame of diving can exceed the pickup's diameter.
        # Release at the nearer frame boundary and pace approach to the
        # vertical travel still required, especially on the steep PL12061.
        desired = up if delta > .7 else -down if delta < -.8 else 0.
        if (first_climb and not index and not retried and predicted is None and revisit is None
                and not vertical_return and seed == seeds[0]):
            frame = ui.device.image
            level = first_climb.check(ui, fix, previous, now, dt, rate > 0.)
            checked = timer.current_time()
            if (level is None or frame is not ui.device.image or timer.reached()
                    or checked > deadline or checked-now > 1.):
                return False
            if level:
                if rate > 0.:
                    logger.info(f'T02 pl=10107: end the first climb at {distance:.1f}m from the orb')
                desired = 0.
        if downhill and index == 2 and slowing and distance <= 1.4 and abs(delta) < 1.5:
            # Do not keep descending through another one-second frame.
            # This releases both contacts without inferring a pickup.
            desired = 0.
        if vertical_return:
            if abs(seed[2] - height) < 3.5:
                desired = vertical_return
            else:
                vertical_return = 0.
        if desired != rate:
            stick.fly_vertical_release()
            if desired > 0.:
                stick.fly_up_hold()
            elif desired < 0.:
                stick.fly_down_hold()
            rate = desired
        if rate:
            stick.action_keepalive()
        if distance < 1.4 or retry_lift:
            stick.release()
        else:
            climb_time = max(0., abs(delta) - .8) / (up if delta > 0 else down)
            run = distance >= 5. and distance >= 10. * climb_time
            aim = _intercept(previous, here, seed, dt)
            if downhill and index == 2 and predicted is None:
                run = run and not slowing
                if slope_aim is not None:
                    aim = slope_aim
            if (index == 2 and course.kind == 0 and not took_off and not retried
                    and predicted is None and seed == seeds[2]):
                from tasks.explore.minigames.race_third import third_aim

                aim, run = third_aim(ui, course, previous, fix, dt, height, aim, run)
            if (index == 3 and course.kind == 0 and not took_off and not retried
                    and predicted is None and seed == seeds[3]):
                from tasks.explore.minigames.race_fourth import fourth_aim

                aim = fourth_aim(ui, course, previous, fix, dt, height, aim)
            if (index == 3 and course.kind == 2 and not took_off and not retried
                    and predicted is None and seed == seeds[3]):
                from tasks.explore.minigames.race_river_drop import river_drop_aim

                inbound = river_drop_aim(ui, course, previous, fix, dt, height, aim, run)
                if inbound is None:
                    return False
                aim, run = inbound
            if descent is not None and index <= 1 and predicted is None:
                aim, run = descent.steer(ui, fix, previous, dt, index, score, retried, aim, run)
            if (index == 4 and course.kind == 2 and len(seeds) == 16 and not took_off and not retried
                    and predicted is None and revisit is None and seed == seeds[4]):
                from tasks.explore.minigames.race_river import river_fifth_run

                frame = ui.device.image
                started = timer.current_time()
                run = river_fifth_run(ui, course, previous, fix, dt, height, score, run, stable=stable)
                checked = timer.current_time()
                if (run is None or frame is not ui.device.image or timer.reached() or checked > deadline
                        or checked - started > .5 or checked - now > .8):
                    return False
            if (descent is not None and index == 4 and predicted is None
                    and revisit is None and seed == seeds[4]):
                from tasks.explore.minigames.race_descent_turn import brake_fifth

                frame = ui.device.image
                started = timer.current_time()
                run = brake_fifth(ui, course, previous, fix, dt, height, score, run,
                                  retried=retried, vertical=bool(rate or vertical_return))
                checked = timer.current_time()
                if (run is None or frame is not ui.device.image or timer.reached() or checked > deadline
                        or checked - started > .5 or checked - now > .8):
                    return False
            if (retry_turn is not None and index == retry_turn.index and retried and not rate and not vertical_return
                    and predicted is None and revisit is None and seed == retry_turn.seed):
                frame = ui.device.image
                run = retry_turn.observe(ui, fix, previous, now, dt, height, score, run)
                checked = timer.current_time()
                if (run is None or frame is not ui.device.image or timer.reached()
                        or checked > deadline or checked - now > 2.5):
                    return False
            stick.steer(aim, run=run)
        previous = here
    return False


def _race(ui, course: Course, timer: Timer) -> bool:
    """Hold the mount through the course without routing around seeds or dismounting at each point."""
    flying = course.kind == 1
    took_off = False
    if ui.is_mounted() and (not flying or ui.is_flying()):
        # 10039 started on the player's winged mount, even on a 奔腾 course.
        ui.nav_riding = True
        ui.nav_flying = ui.is_flying()
        # PL10041 is categorized as water, but the game starts the player
        # airborne. The fourth orb is 16.53m below the third. Passing over
        # it twice left 3/16 unchanged. Never launch or climb from a
        # swimming mount just because the course has a waterfall.
        # PL12081 likewise starts in the air on a ground course. The
        # first orb was 3.86m below spawn even though its planar miss
        # was just .24m. Check the actual controls before changing axes.
        if (not flying and ui.nav_flying and ui.is_fly_up_visible()
                and any(abs(a[2] - b[2]) > 3.5 for a, b in zip((course.start, *course.seeds), course.seeds))):
            flying = True
            logger.info('T02: both flight controls visible on a multi-level course')
        logger.info('T02: already mounted at countdown')
    elif flying:
        if not ui.fly_takeoff(climb_s=0, heading=bearing(course.start, course.seeds[0])):
            return False
        took_off = True
    elif not ui.mount_set(True):
        return False
    motion = FlyMotion if flying else MountMotion
    ui._nav_sync_speed_max(motion)
    ui.device.screenshot_interval_set(ui.GOTO_SCREENSHOT_INTERVAL)
    previous = None
    index = 0
    controller = None
    lost = Timer(2.5)
    dash = Timer(1.5)
    last_score = confirmed = 0
    pair_seen = None
    flanked = set()
    missed = Timer(1.3)
    retried = set()
    approaches = {}
    final = None
    brakes = {}
    braking = None
    ground = course.kind == 0
    first_at_start = math.dist(course.start[:2], course.seeds[0][:2]) <= 2.4
    last_time = timer.current_time()
    try:
        with ui.joystick as stick:
            if flying:
                return _fly_race(ui, course, timer, stick, took_off=took_off)
            for _ in ui.loop(skip_first=False):
                elapsed = timer.current_time()
                if timer.reached():
                    logger.warning(f'T02: timed out at {index}/{len(course.seeds)} after {elapsed:.1f}s')
                    return False
                interval = elapsed - last_time
                last_time = elapsed
                if not ui.is_in_main() or ui.appear(POPUP_CONFIRM) or ui.is_field_combat():
                    return False
                active = _active(ui)
                finish_pair = False
                if not active:
                    if final is not None:
                        return True
                    # The HUD and mount may both disappear on contact with the final seed.
                    # Release immediately and require an independent final position fix.
                    finish_pair = index == len(course.seeds) - 2 and index > 0 and last_score == index
                    if not finish_pair and index != len(course.seeds) - 1:
                        return False
                    stick.release()
                    stick.fly_vertical_release()
                elif not ui.is_mounted():
                    return False
                fix = ui.minimap.update(ui.device.image, rotation=False)
                if fix.position is None or fix.camera is None or fix.similarity < .68 or fix.inlier < .42:
                    if not active:
                        return False
                    stick.release()
                    stick.fly_vertical_release()
                    controller = previous = None
                    pair_seen = None
                    if lost.start().reached():
                        return False
                    continue
                lost.clear()
                here = fix.position
                ui.device.stuck_record_clear()
                if not fix.local:
                    previous = None
                if finish_pair:
                    # PL10039 has a short final straight. This only permits
                    # checking for finish-line rewards after the HUD is gone.
                    # Credit still requires an independent gold chest.
                    return _finish_pair(previous, here, course, interval)
                if final is not None:
                    # The time stamp of the last location is not a score.
                    # Allow for the delayed counter before dismounting or retrying.
                    score = _score(ui, len(course.seeds))
                    stable = score is not None and score == last_score
                    last_score = score
                    if stable and score == len(course.seeds):
                        return True
                    if elapsed - final > 3.5:
                        return False
                    if not stable or elapsed - final < 1.3:
                        continue
                    if index in retried and score == index and _late_finish(course, here, score, fix):
                        # At 03:58:50 the HUD was still 14/15 after 1.6 s.
                        # When the player stopped by the penultimate orb three
                        # finish indicators appeared. Retain the 3.5 s cap
                        # and wait for an actual count or world transition.
                        continue
                    if score != index or index in retried or not fix.local:
                        return False
                    retried.add(index)
                    if (math.dist(here, course.seeds[index][:2]) <= 2.4
                            and not _recross(stick, ui, course, index, approaches.get(index), timer)):
                        return False
                    logger.info(f'T02: HUD {score}/{len(course.seeds)}, retrying the final seed once')
                    final = previous = controller = braking = None
                    confirmed = score
                    missed.clear()
                    continue
                distance = math.dist(here, course.seeds[index][:2])
                if fix.local and 2.4 < distance <= 12.:
                    approaches[index] = here
                drift = math.dist(previous, here) if previous is not None else 0.
                # PL10039: the fifth pickup accelerates into a 49 degree turn,
                # with just 9 m to seed six. Don't hold through a slow OCR call.
                if (active and braking is None and index not in brakes and _tight_bend(course, index)
                        and _coasting_to_seed(previous, here, course.seeds[index], interval)):
                    stick.release()
                    braking = elapsed
                    brakes[index] = 1
                    logger.info(f'T02: coasting into bend at seed {index + 1} from {here}')
                # Only sample around crossings. A cloud frame may miss a 2.4 m seed even on a
                # straight line. Confirm the game count before driving past a missed seed.
                score = None
                boost = (fix.local and active and distance > 2.4
                         and _boost_crossing(previous, here, course.seeds[index], interval))
                if active and (boost or braking is not None or pair_seen is not None
                               or confirmed < index or distance <= 6 or (index == 0 and first_at_start)):
                    score = _score(ui, len(course.seeds))
                    # PL10048: 0/8 became 2/8 between two frames. The first
                    # seed was 9.1m behind, so a retry at the old waypoint
                    # ran back into a rock. Do not extrapolate to the finish.
                    if (fix.local and score == index + 2 and _close_pair(course, index, here)
                            and not crossed(previous, here, course.seeds[index])):
                        if pair_seen is None:
                            pair_seen = elapsed, here
                            stick.release()
                            last_score = score
                            previous = here
                            continue
                        stamp, point = pair_seen
                        dt = elapsed - stamp
                        if (score == last_score and 0. < dt <= 2.
                                and math.dist(point, here) <= dt * motion.SPEED_MAX + 1.):
                            index += 2
                            confirmed = index
                            logger.info(f'T02: two pickups confirmed at {here}, HUD {score}/{len(course.seeds)}')
                            pair_seen = previous = controller = braking = None
                            missed.clear()
                            last_score = score
                            continue
                    pair_seen = None
                    if score is not None and score == last_score and confirmed <= score <= index + 1:
                        confirmed = score
                        if confirmed < index and missed.start().reached():
                            if confirmed in retried:
                                logger.warning(f'T02: seed {confirmed + 1} still missing on the HUD')
                                return False
                            logger.info(f'T02: HUD {confirmed}/{len(course.seeds)}, returning for seed {confirmed + 1} '
                                        f'from {here}')
                            retried.add(confirmed)
                            index = confirmed
                            controller = previous = None
                            braking = None
                            missed.clear()
                            if math.dist(here, course.seeds[index][:2]) <= 2.4:
                                if not fix.local or not _recross(
                                        stick, ui, course, index, approaches.get(index), timer):
                                    return False
                                continue
                        elif confirmed >= index:
                            missed.clear()
                    last_score = score
                seed = course.seeds[index]
                passed = crossed(previous, here, seed)
                # PL20117: the first two seeds are only 6.86 m apart. At
                # 13.4 m/s a slow frame can cross the first and finish on
                # the second. Only extend the geometry window with a matching
                # count. Leave confirmation and missed-seed recovery intact.
                if boost and (score == index + 1 or (
                        score == index + 2 and index + 1 < len(course.seeds)
                        and crossed(previous, here, course.seeds[index + 1], max_span=18.))):
                    passed = True
                advanced = passed or confirmed == index + 1
                if advanced:
                    # A HUD increment does not stop the mount. On a tight bend,
                    # keep sampling the drift until the same two-fix stop check passes.
                    if not _tight_bend(course, index):
                        braking = None
                    index += 1
                    logger.info(f'T02: passed seed location {index}/{len(course.seeds)} in {elapsed:.1f}s '
                                f'at {here}, camera={fix.camera:.0f}, counter={score}')
                    if index == len(course.seeds):
                        if not active or score == index:
                            return True
                        # The HUD is still up and the count is incomplete or unreadable.
                        # Stay mounted until the transition or two confirmed readings.
                        stick.release()
                        stick.fly_vertical_release()
                        index -= 1
                        final = elapsed
                        previous = None
                        continue
                    seed = course.seeds[index]
                    controller = None
                    # PL10039's short 14 -> 15 stretch can go from the previous
                    # pickup to inside the final circle in one slow frame.
                    if fix.local and 2.4 < math.dist(here, seed[:2]) <= 12.:
                        approaches[index] = here
                    if math.dist(here, seed[:2]) <= 2.4:
                        # PL10048: the first two seeds are only 7.64 m apart.
                        # One fast frame may cross the first and end inside the
                        # second. A new controller here would immediately return
                        # "arrive" and abort. Read the next frame before steering.
                        stick.release()
                        previous = here
                        continue
                    if ground and confirmed < index and score is not None and score < index:
                        # PL20040: the course passed within 2.4 m of seed three, but
                        # the HUD stayed at 2/15. Limit drift while awaiting confirmation.
                        if braking is None:
                            stick.release()
                            braking = elapsed
                if not active:
                    return False
                if braking is not None:
                    # PL10039: the boost continued 36 m after release. Once the HUD
                    # confirms the pickup, steer out of a sustained glide immediately,
                    # without treating an ordinary 1–2 m coast as a new approach.
                    delay = elapsed - braking
                    boosted = (0 < index <= confirmed and drift >= 3. and .1 <= interval <= 1.25
                               and 6. <= drift / interval <= motion.SPEED_MAX)
                    pending_pickup = last_score == index + 1 and delay < 2.
                    if delay > 3.5:
                        logger.warning(f'T02: unresolved drift at seed {index + 1}, HUD={confirmed}, fix={here}')
                        return False
                    if (pending_pickup or previous is None or delay < .45
                            or (not boosted and drift > .45) or (confirmed < index and delay < 1.3)):
                        previous = here
                        continue
                    if (ground and not boosted and brakes.get(index) == 1 and index not in flanked
                            and fix.local and confirmed == score == index and not advanced):
                        from tasks.map.control.joystick import walk_pulse

                        side = _ground_flank(ui, here, seed)
                        # PL10039: the first counter read at the tree took .94s.
                        # Stay released within the same 3.5s brake window and
                        # recompute both legs on a fresh fix before spending the step.
                        now = timer.current_time()
                        if side is not None and game_lang() == 'cn' and (now - elapsed >= .75 or now - braking > 3.5):
                            previous = here
                            continue
                        if side is not None and not timer.reached() and now - elapsed < .75:
                            stick.release()
                            angle = bearing(here, side) - fix.camera - GotoController.CONE_OFFSET
                            logger.info(f'T02: blocked approach to seed {index + 1}, step towards {side}')
                            walk_pulse(ui.device, angle, 350)
                            flanked.add(index)
                            braking = controller = previous = None
                            continue
                    # Two stable fixes after release. Recompute the heading from the stopped
                    # mount rather than carrying a turn from the previous leg into the retry.
                    braking = controller = previous = None
                    if boosted:
                        logger.info(f'T02: steering into seed {index + 1} during boost from {here}')
                overshot = not advanced and _overshot(previous, here, seed)
                travel = bearing(previous, here) if previous and math.dist(previous, here) > 1 else None
                compensate = ground or (course.kind == 2 and ui.nav_flying and index - 1 in course.boosts)
                aim = _intercept(previous, here, seed, interval) if compensate and fix.local else None
                if (index == 1 and course.kind == 2 and ui.nav_flying
                        and index not in brakes and confirmed == score == 1):
                    from tasks.explore.minigames.race_bend import water_bend_aim

                    aim = water_bend_aim(ui, course, previous, fix, interval, aim)
                previous = here
                if controller is None:
                    waypoint = Waypoint(seed[:2], threshold=2.4, height=seed[2], precise=True, timeout=15.0)
                    controller = GotoController(waypoint, end=False, motion=motion)
                controller.camera_hint(fix.camera)
                command = controller.step(here, elapsed, local=fix.local)
                # PL10039: 6/15 was visible 24.8 m away from the sixth location.
                # A stall outside the 6 m OCR window needs a stationary counter check.
                if (overshot or command.action == 'stuck') and brakes.get(index, 0) < 2:
                    # PL10039 ran 12.7 m past seed 4, then circled 6–14 m to either side.
                    logger.info(f'T02: braking before retrying seed {index + 1} from {math.dist(here, seed[:2]):.1f}m')
                    stick.release()
                    braking = elapsed
                    brakes[index] = brakes.get(index, 0) + 1
                    continue
                if command.action == 'steer':
                    stick.camera = command.camera
                    stick.steer(command.bearing if aim is None else aim, run=command.run)
                    # PL20018 is 432 m in 40 seconds. Save the mount sprint for straight
                    # approaches and retain the standard terrain, food and cooldown checks.
                    if (course.kind == 0 and command.run and travel is not None
                            and math.dist(here, seed[:2]) >= 30 and index not in brakes
                            and controller.start_distance - math.dist(here, seed[:2]) > 2
                            and abs(angle_diff(command.bearing, travel)) < 10
                            and dash.reached() and ui._nav_mount_dash_due(waypoint, here)):
                        stick.dash()
                        dash.reset()
                elif command.action == 'release':
                    stick.release()
                elif command.is_end:
                    logger.warning(f'T02: stopped before seed {index + 1} ({command.action})')
                    return False
    finally:
        ui.device.screenshot_interval_set()
    return False


def mount_race(ui, spec: MinigameSpec) -> str:
    course = Course.from_spec(spec)
    if not course:
        return SKIP
    if not _start(ui, spec, course):
        if not ui.is_in_main():
            ui._mg_safe_exit()
        return FAILED
    logger.info(f'T02 pl={spec.id}: {len(course.seeds)} seeds, gold {course.gold}s, course limit {course.limit}s')
    ui._mg_active_race = course
    timer = Timer(course.limit).start()
    try:
        if spec.id == 20134 and game_lang() == 'cn' and ui.is_mounted() and ui.is_flying():
            from tasks.explore.minigames.race_20134_clock import wait_ridge_clock

            if not wait_ridge_clock(ui, spec, course):
                return FAILED
        # 10107 also supplies a flying mount during the countdown. Holding
        # the stick across 3-2-1 left it at the start for the full 16s.
        if (game_lang() == 'cn' and ((spec.id in (10077, 10107, 10117, 12061, 20116) and course.kind == 1)
                                     or (spec.id == 12081 and course.kind == 0
                                         and ui.is_fly_up_visible() and not ui.is_fly_up_locked()))
                and ui.is_mounted() and ui.is_flying() and not _wait_flight_clock(ui, spec, course)):
            logger.warning(f'T02 pl={spec.id}: could not confirm the starting clock')
            return FAILED
        if (spec.id in (10041, 20017, 20018, 20040, 20042, 20118)
                and (spec.id != 10041 or ui.is_fly_up_visible())
                and game_lang() == 'cn' and ui.is_mounted() and ui.is_flying()):
            from tasks.explore.minigames.race_fris_clock import wait_fris_clock

            if not wait_fris_clock(ui, spec, course):
                return FAILED
        passed = _race(ui, course, timer)
        finish_time = timer.current_time()
    finally:
        if ui.is_in_main():
            ui._mg_dismount()
    if not passed:
        return FAILED
    # Collect only after all the course locations and a natural transition back to the world.
    # Exiting an unfinished race and walking to a random nearby chest is never a completion.
    world = 0
    for _ in ui.loop(skip_first=False, timeout=Timer(6.0)):
        if ui.is_in_main() and not _active(ui):
            world += 1
            if world >= 2:
                # The local clock includes 3-2-1 and waiting for the
                # last HUD update. A fresh, verified top-tier drop at
                # this finish is authoritative even across that boundary.
                ui._mg_race_gold = None
                result = ui._mg_claim_all_rewards(spec, require_chest=True)
                verified_gold = ui._mg_race_gold == spec.id
                ui._mg_race_gold = None
                return result if finish_time <= course.gold or verified_gold else FAILED
        else:
            world = 0
    return FAILED
