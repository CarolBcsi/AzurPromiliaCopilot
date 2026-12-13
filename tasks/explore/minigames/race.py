"""T02 ride courses. Guide 3202 requires every seed within the time limit."""
from __future__ import annotations

import math
import re
from dataclasses import dataclass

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
from module.ocr.ocr import DigitCounter
from tasks.base.popup import (
    MINIGAME_START_BUTTON,
    OCR_MINIGAME_REWARD,
    OCR_MINIGAME_START,
    is_minigame_reward_header,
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


def _active(ui):
    return (ui._mg_is_challenge_hud() or ui.match_white(MG_SUBMAP_CHALLENGE_CHECK, similarity=.83)
            or ui.appear(MG_SUBMAP_RESTART))


def _score(ui, total):
    current, _, required = OCR_SEEDS.ocr_single_line(ui.device.image)
    if required == total and 0 <= current <= total:
        return current
    return None


@dataclass(frozen=True)
class Course:
    entrance: tuple
    start: tuple
    seeds: tuple
    kind: int
    gold: int
    limit: int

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
        return cls(spec.object_world_pos(entrances[0]), spec.object_world_pos(starts[0]), seeds, kind, gold, limit)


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


def _overshot(previous, here, target):
    """The seed is now behind the moving mount. Do not drag a full turn around it."""
    if previous is None or math.dist(previous, here) < 1:
        return False
    remaining = math.dist(here, target[:2])
    return (2.4 < remaining < 18 and remaining > math.dist(previous, target[:2]) + .5
            and abs(angle_diff(bearing(previous, here), bearing(here, target))) > 105)


def _tight_bend(course, index):
    """A boost before a short turn can carry us past the entire next leg."""
    if course.kind != 0 or index + 1 >= len(course.seeds):
        return False
    before = course.seeds[index - 1] if index else course.start
    seed, after = course.seeds[index:index + 2]
    if math.dist(seed[:2], after[:2]) > 22. or math.dist(before[:2], seed[:2]) < 1.:
        return False
    return abs(angle_diff(bearing(seed, after), bearing(before, seed))) >= 45.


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


def _drawer(ui):
    return ui.appear(MG_DRAWER_GOLD) and ui.appear(MG_DRAWER_SILVER) and ui.appear(MG_DRAWER_START)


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
            # PL10039: the only visible row was a shrub at 1.76 m. Recheck
            # from the sign itself before leaving, without any camera drags.
            if ui._mg_move_to(spec.plane, course.entrance, threshold=1.15, speed='walk', allow_fly=False,
                              timeout=7.) and ui.is_in_main() and not ui.is_field_combat():
                ui._mg_face_nearby(course.entrance)
                if ui.is_in_main() and not ui.appear(POPUP_CONFIRM) and not ui.is_field_combat():
                    trigger = ui._mg_trigger_prompt(spec, keywords=keywords, wait_s=2.5)
        if not trigger or trigger == 'overlay':
            if not _drawer(ui):
                return False
        else:
            ui._mg_settle(1.4)
    elif not _drawer(ui):
        return False
    previous = None
    started = False
    first_at_start = math.dist(course.start[:2], course.seeds[0][:2]) <= 2.4
    # 10039 showed a 12 s fly-through of the race *after* 开始, followed by 3-2-1.
    # Keep the race clock separate from the preview and check the seed total on two frames.
    for _ in ui.loop(skip_first=False, timeout=Timer(35.0)):
        if ui.appear(POPUP_CONFIRM):
            break
        on_map = ui.is_in_main()
        if started and on_map and _active(ui):
            score = _score(ui, len(course.seeds))
            # PL10048 starts 1.07 m from its first seed. The mount is moved
            # several metres automatically before control passes to the player.
            if score == previous and (score == 0 or (score == 1 and first_at_start)):
                return True
            previous = score
            continue
        previous = None
        if on_map or ui.handle_guide_card(interval=1.0) or started:
            continue
        if _drawer(ui):
            ui.device.click(MG_DRAWER_START)
            started = True
            continue
        header = OCR_MINIGAME_REWARD.ocr_single_line(ui.device.image).replace(' ', '')
        if not is_minigame_reward_header(header):
            continue
        label = OCR_MINIGAME_START.ocr_single_line(ui.device.image).replace(' ', '')
        if label in ('开始', '开启挑战', '开始挑战'):
            ui.device.click(MINIGAME_START_BUTTON)
            started = True
    logger.warning(f'T02 pl={spec.id}: race HUD missing after the entrance')
    return False


def _race(ui, course: Course, timer: Timer) -> bool:
    """Hold the mount through the course without routing around seeds or dismounting at each point."""
    flying = course.kind == 1
    motion = FlyMotion if flying else MountMotion
    if ui.is_mounted() and (not flying or ui.is_flying()):
        # 10039 started on the player's winged mount, even on a 奔腾 course.
        ui.nav_riding = True
        ui.nav_flying = ui.is_flying()
        logger.info('T02: already mounted at countdown')
    elif flying:
        if not ui.fly_takeoff(climb_s=0, heading=bearing(course.start, course.seeds[0])):
            return False
    elif not ui.mount_set(True):
        return False
    ui._nav_sync_speed_max(motion)
    ui.device.screenshot_interval_set(ui.GOTO_SCREENSHOT_INTERVAL)
    previous = None
    index = 0
    controller = None
    lost = Timer(2.5)
    vertical = 0
    dash = Timer(1.5)
    last_score = confirmed = 0
    missed = Timer(1.3)
    retried = set()
    approaches = {}
    final = None
    brakes = {}
    braking = None
    altitude = course.start[2]
    ground = course.kind == 0
    first_at_start = math.dist(course.start[:2], course.seeds[0][:2]) <= 2.4
    last_time = timer.current_time()
    try:
        with ui.joystick as stick:
            for _ in ui.loop(skip_first=False):
                elapsed = timer.current_time()
                if timer.reached():
                    logger.warning(f'T02: timed out at {index}/{len(course.seeds)} after {elapsed:.1f}s')
                    return False
                # Flight-height estimates guide the two vertical controls only. They never prove
                # the seed was picked up or that the race cleared.
                interval = elapsed - last_time
                altitude += vertical * min(interval, 1.0)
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
                    finish_pair = (not flying and index == len(course.seeds) - 2
                                   and index > 0 and last_score == index)
                    if not finish_pair and index != len(course.seeds) - 1:
                        return False
                    stick.release()
                    stick.fly_vertical_release()
                elif flying:
                    if not ui.is_flying() or ui.is_fly_up_locked():
                        return False
                    stamina = ui.flight_stamina()
                    if stamina is not None and stamina < ui.FLY_STAMINA_LAND_MIN:
                        return False
                elif not ui.is_mounted():
                    return False
                fix = ui.minimap.update(ui.device.image, rotation=False)
                if fix.position is None or fix.camera is None or fix.similarity < .68 or fix.inlier < .42:
                    if not active:
                        return False
                    stick.release()
                    stick.fly_vertical_release()
                    controller = previous = None
                    vertical = 0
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
                    if score != index or index in retried or flying or not fix.local:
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
                boost = (not flying and fix.local and active and distance > 2.4
                         and _boost_crossing(previous, here, course.seeds[index], interval))
                if active and (boost or braking is not None or confirmed < index or distance <= 6
                               or (index == 0 and first_at_start)):
                    score = _score(ui, len(course.seeds))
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
                passed = crossed(previous, here, seed) and (not flying or abs(seed[2] - altitude) <= 2.4)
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
                    if not flying and math.dist(here, seed[:2]) <= 2.4:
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
                    # Two stable fixes after release. Recompute the heading from the stopped
                    # mount rather than carrying a turn from the previous leg into the retry.
                    braking = controller = previous = None
                    if boosted:
                        logger.info(f'T02: steering into seed {index + 1} during boost from {here}')
                overshot = not advanced and _overshot(previous, here, seed)
                travel = bearing(previous, here) if previous and math.dist(previous, here) > 1 else None
                aim = _intercept(previous, here, seed, interval) if ground and fix.local else None
                previous = here
                if controller is None:
                    waypoint = Waypoint(seed[:2], threshold=2.4, height=seed[2], precise=True, timeout=15.0)
                    controller = GotoController(waypoint, end=False, motion=motion)
                if flying:
                    delta = seed[2] - altitude
                    rate = 4.0 if delta > 1.5 else -6.5 if delta < -1.5 else 0
                    if rate != vertical:
                        stick.fly_vertical_release()
                        if rate > 0:
                            stick.fly_up_hold()
                        elif rate < 0:
                            stick.fly_down_hold()
                        vertical = rate
                    if vertical:
                        stick.action_keepalive()
                    if math.dist(here, seed[:2]) <= 2.4:
                        stick.release()
                        continue
                controller.camera_hint(fix.camera)
                command = controller.step(here, elapsed, local=fix.local)
                # PL10039: 6/15 was visible 24.8 m away from the sixth location.
                # A stall outside the 6 m OCR window needs a stationary counter check.
                if not flying and (overshot or command.action == 'stuck') and brakes.get(index, 0) < 2:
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
    timer = Timer(course.limit).start()
    try:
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
                result = ui._mg_claim_all_rewards(spec, require_chest=True)
                return result if finish_time <= course.gold else FAILED
        else:
            world = 0
    return FAILED
