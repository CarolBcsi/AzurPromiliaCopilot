"""
T19 滚地飞犰 aimed from the game data instead of finding barrels on screen.

Seen on the recorded rolls (12-13..12-15):
- The rear view keeps the camera yaw the character had when 奇波变身 was tapped (20203 21:53: the same skyline before
  and after the tap), so the yaw is known from the minimap cone at the tap.
- The armadillo rolls straight along the view. After a roll the view comes back to the yaw of that roll: 20095
  22:36 rolled after a 3.4° correction and its next view was the corrected one (0.0° apart); 12036 02:35 turned
  +32 then -17 and its third view was +18° from the first.
- A drag in the rear view turns more than asked: 35° sweeps measured 43-50° (20009, 20203), 2.5° gave 3.4°.
- Barrel faces are mostly hidden by fences and wheat: barrel_centres found nothing on 20009/20203 recordings, and
  the 35° sweeps that searched for them ended in 'no stable aligned lane' on almost every attempt.
- The Rebound0 rails are dividers in front of barrel columns. The old lanes took any barrel within ±5° of a bearing:
  the 8-barrel lane of 20095 (219.7°) runs into the divider 8.3 m out ('the straight throw hits the wooden rail').
"""
import math

from alasio.logger import logger

from assets.base.popup.asset import POPUP_CONFIRM
from assets.explore.asset import MG_BOWLING_ROLL
from tasks.map.control.joystick import CAMERA_PX_PER_DEG
from tasks.map.control.waypoint import GotoController
from tasks.map.resource.resource import angle_diff

# A barrel falls when the armadillo passes within this distance of its centre (body + barrel radius), metres
HIT_RADIUS = .9
# A rail stops the armadillo when the line passes within this distance of the rail centre
RAIL_RADIUS = .6
# Degrees of rear-view rotation per degree requested from joystick.camera_turn
REAR_GAIN = 1.38
# Lanes are searched at this step, degrees
STEP = .25
# Expected aiming error of a roll, degrees: the minimap cone and the rear-view drag
AIM_ERROR = 1.5


def _along(origin, theta, point):
    """Distance along the lane and distance off the lane of a point, metres."""
    dx, dz = point[0] - origin[0], point[1] - origin[1]
    s, c = math.sin(math.radians(theta)), math.cos(math.radians(theta))
    return dx * s + dz * c, abs(dx * c - dz * s)


def _ray(origin, theta, barrels, rails):
    """Barrels hit by a straight roll before it meets a rail."""
    stop = min((f for f, side in (_along(origin, theta, r) for r in rails) if f > 0 and side < RAIL_RADIUS),
               default=math.inf)
    hits = []
    for i, barrel in enumerate(barrels):
        forward, side = _along(origin, theta, barrel)
        if 0 < forward < stop and side < HIT_RADIUS:
            hits.append(i)
    return hits


def plan_lanes(origin, barrels, rails, shots=3):
    """
    Greedy straight rolls, each at the bearing with the most standing barrels expected under the aiming error.

    Returns:
        list[tuple[float, int, float, float]]: (bearing, barrels hit at that bearing, expected barrels within
            ±AIM_ERROR, farthest barrel distance)
    """
    standing = set(range(len(barrels)))
    count = round(360 / STEP)
    angles = [i * STEP for i in range(count)]
    reach = round(AIM_ERROR / STEP)
    lanes = []
    for _ in range(shots):
        scores = [len(standing.intersection(_ray(origin, a, barrels, rails))) for a in angles]
        if not any(scores):
            break
        expected = [sum(scores[(i + k) % count] for k in range(-reach, reach + 1)) / (2 * reach + 1)
                    for i in range(count)]
        best = max(range(count), key=lambda i: (expected[i], scores[i]))
        angle = angles[best]
        hits = standing.intersection(_ray(origin, angle, barrels, rails))
        if not hits:
            break
        standing -= hits
        far = max(_along(origin, angle, barrels[i])[0] for i in hits)
        lanes.append((angle, len(hits), round(expected[best], 2), far))
    return lanes


def spec_plan(spec):
    """
    Planned straight rolls of a T19 board, [] when they cannot even reach the first reward.
    12035's dividers stand in front of every column: about 3 straight barrels, still the first chest.
    """
    from tasks.explore.minigames.bowling import _barrels

    starts = spec.objects_by_tag('start')
    barrels = _barrels(spec)
    if len(starts) != 1 or not barrels or not spec.target_3star_score:
        return []
    origin = spec.object_world_pos(starts[0])[:2]
    rails = [spec.object_world_pos(o)[:2] for o in spec.objects_by_tag('Rebound0')]
    lanes = plan_lanes(origin, [spec.object_world_pos(o)[:2] for o in barrels], rails)
    if sum(hits for _, hits, _, _ in lanes) < spec.scores[0]:
        return []
    return lanes


def view_yaw(fix):
    """The view direction from a minimap fix, None if the fix cannot tell it."""
    numbers = [getattr(fix, name, None) for name in ('camera', 'similarity', 'inlier')]
    if (getattr(fix, 'position', None) is None or not getattr(fix, 'local', False)
            or not all(isinstance(n, (int, float)) and math.isfinite(n) for n in numbers)
            or fix.similarity < .68 or fix.inlier < .42):
        return None
    return (fix.camera + GotoController.CONE_OFFSET) % 360.


def remember_yaw(ui, fix):
    """Call on the fix taken right before tapping 奇波变身."""
    yaw = view_yaw(fix)
    ui._bowling_yaw = yaw
    if yaw is not None:
        logger.info(f'T19: rear view yaw at the transformation {yaw:.1f}°')


def cone_target(lane):
    """The minimap cone reading that puts the view on a lane bearing."""
    return (lane - GotoController.CONE_OFFSET) % 360.


def hold_ms(far):
    return min(1650, max(650, round(far * 95)))


def _scene(image):
    return image[150:400:6, 200:1080:6].astype(int)


def _difference(a, b):
    return float(abs(a - b).mean())


# Mean difference of two still rear views at the same yaw and place. 20095 22:36: the view that came back after
# the roll was 7.5-8.4 from the view the roll left from, the armadillo stopped on the plaza 28, and the same
# place 3.4° earlier 19.9.
SAME_VIEW = 12.
# Mean difference of consecutive frames of a still view (1.6-4.4 on 20095), the follow camera moves 8-33
STILL_VIEW = 6.


def aim_planned(ui, yaw, lane, total, remaining, floor, reference=None):
    """
    Turn the rear view from the yaw it came back to onto the next planned lane.

    Args:
        yaw (float): The yaw of the view now, or of the previous roll
        lane (float): Bearing to roll along
        reference: Scene of the view the previous roll left from: the view must come back to it first

    Returns:
        tuple[int, float, object] | None: (knocked, the yaw aimed, its scene), None if the view never came back
    """
    from tasks.explore.minigames.bowling import _rear_view, read_rolls

    turned = False
    previous = None
    for _ in ui.loop(skip_first=False, timeout=(25., 2)):
        if ui.appear(POPUP_CONFIRM) or ui.is_in_main():
            return None
        image = ui.device.image
        if not ui.appear(MG_BOWLING_ROLL) or not ui._mg_is_challenge_hud() or not _rear_view(image):
            previous = None
            continue
        state = read_rolls(image, total)
        if state is None or state[1] != remaining or state[0] < floor:
            previous = None
            continue
        if state[0] == total:
            return total, yaw, None
        scene = _scene(image)
        # The follow camera of the last roll also shows the armadillo's back
        still = previous is not None and previous[0] == state and _difference(scene, previous[1]) < STILL_VIEW
        previous = state, scene
        if not still:
            continue
        if turned:
            return state[0], lane, scene
        if reference is not None and _difference(scene, reference) >= SAME_VIEW:
            continue
        delta = angle_diff(lane, yaw)
        request = delta / REAR_GAIN
        if abs(request) * CAMERA_PX_PER_DEG < 5:
            # Below the smallest drag
            return state[0], yaw, scene
        logger.info(f'T19: view {yaw:.1f}°, lane {lane:.1f}°, turning {delta:+.1f}° (drag {request:+.1f}°)')
        # One drag covers at most 90° requested
        while abs(request) > 1e-6:
            part = max(-80., min(80., request))
            ui.joystick.camera_turn(part)
            request -= part
        ui._mg_settle(.65)
        turned = True
        previous = None
    logger.warning(f'T19: the rear view did not settle for the roll along {lane:.1f}°')
    return None
