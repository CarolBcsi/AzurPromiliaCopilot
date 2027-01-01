"""Execute a T13 遗碑方阵 plan against the live, below-minimap challenge HUD."""

from __future__ import annotations

import math

import cv2
import numpy as np
from alasio.base.timer import Timer
from alasio.logger import logger

from assets.base.popup.asset import POPUP_CONFIRM
from assets.explore.asset import MG_SUBMAP_CHALLENGE_CHECK, MG_SUBMAP_RESTART
from module.base.lang import game_lang
from module.base.words import row_word, variants
from module.ocr.ocr import Ocr
from tasks.chest.chest import CHEST_INTERACTIONS
from tasks.combat.field import FIELD_REFUSED
from tasks.explore.minigames.goal_line import behind_goal
from tasks.map.control.joystick import walk_pulse
from tasks.map.control.waypoint import GotoController
from tasks.map.resource.resource import angle_diff, bearing
from tasks.map.world.world import DONE, FAILED, SKIP

# The counter in the world HUD of pl=10182 is at y=260, well below the timed-game HUD.
OCR_MONUMENT_PROGRESS = behind_goal(Ocr((18, 248, 260, 276), name='OCR_MONUMENT_PROGRESS'),
                                    'altar_organ_05', line=True)
START = variants('开启玩法')
PUSH = ('推动',)
PRESS = ('按压',)
# From how far a tablet and a pillar can show their row, with the error of a fix: on CN pillars had it at 3.87 (10173)
# and 3.61 (10182), tablets at 2.05 (20387). And from how far they are sure to
TABLET_REACH, PILLAR_REACH = 2.8, 4.
TABLET_SURE, PILLAR_SURE = 2., 2.8
# The game draws a thin white line around the object the first row belongs to. px
OUTLINE_WHITE = 225
OUTLINE_AREA = (200, 120, 1190, 640)
# What else has thin white lines there: the team, the goals, the rings of the two skills
OUTLINE_HUD = ((1080, 120, 1190, 330), (200, 220, 330, 330), (925, 355, 1015, 447), (855, 538, 947, 630))
# The rows, 50 high each and all of them around this height
OUTLINE_ROWS, OUTLINE_ROW_Y = (722, 1000), 364
# So long a piece of an upright line is the side of a tablet, and it begins above this height. The sides of a pillar
# lean, only the edge of its block below the board is upright (10215 JP 12-31 21:52, 56 px from 500 on)
OUTLINE_SIDE, OUTLINE_SIDE_Y = 41, 450
OUTLINE_LEAST, OUTLINE_PIECE = 100, 25
# Area of a line, two px wider than it is, by its width and height: 3.0 to 4.8 on 119 pieces of outlines, flowers and
# what else is white in a scene mostly have more
OUTLINE_THIN = 6
# Her kibo right before the camera is drawn as a grid of dots, and the outline behind it breaks up: 10215 JP 12-31
# 23:06:46 the pillar was pressed for the tablet. Share of the pixels that differ from both neighbours by so much: .10
# to .13 on that film, at most .07 on 250 other pictures with a row. There the side of a tablet may have gaps, and is
# all that tells
DOTS_AREA, DOTS_STEP, DOTS_LEAST = (200, 120, 900, 560), 8, .08
DOTS_GAP = 5


def _behind_dots(image):
    x1, y1, x2, y2 = DOTS_AREA
    step = np.diff(cv2.cvtColor(image[y1:y2, x1:x2], cv2.COLOR_RGB2GRAY).astype(np.int16), axis=1)
    before, after = step[:, :-1], step[:, 1:]
    return bool(((before * after < 0) & (np.minimum(abs(before), abs(after)) > DOTS_STEP)).mean() >= DOTS_LEAST)


def which_actions(here, tablets, pillars, count, outlined=None, guess=True):
    """
    JP writes 押す on tablets and pillars alike. Which rows are there follows from the places, their order does not: the
    pillar was first on CN with the tablet nearer (10166, 10173, 20387) and the tablet on 10182, and on 10215 (JP 12-31
    20:45) the row of a pillar that was pressed came back behind that of the tablet. The outline tells the first one.

    Args:
        here (tuple[float, float]): Of the character
        tablets (list): Where they stand now
        pillars (list):
        count (int): Rows on the screen
        outlined (str): outlined_object() of the screen
        guess (bool): If one row without an outline may be told by the distance alone

    Returns:
        list[str | None]: The CN word of each row from the top, None where nobody can tell
    """
    tablet, pillar = PUSH[0], PRESS[0]
    near = {tablet: sum(math.dist(here, p[:2]) <= TABLET_REACH for p in tablets),
            pillar: sum(math.dist(here, p[:2]) <= PILLAR_REACH for p in pillars)}
    if sum(near.values()) < count:
        return [None] * count
    if not all(near.values()):
        return [max(near, key=near.get)] * count
    first = outlined
    if first is None and count == 1 and guess:
        sure = {tablet: any(math.dist(here, p[:2]) <= TABLET_SURE for p in tablets),
                pillar: any(math.dist(here, p[:2]) <= PILLAR_SURE for p in pillars)}
        first = next((word for word in sure if sure[word] and sum(sure.values()) == 1), None)
    if first is None:
        return [None] * count
    # Behind it there can only be the other kind if this was the one of its own
    other = pillar if first == tablet else tablet
    return [first] + [other if near[first] == 1 else None] * (count - 1)


def outlined_object(image, count=1):
    """
    Args:
        image: Screenshot, RGB
        count (int): Rows on the screen

    Returns:
        str | None: The CN word of the object with the outline of the first row: a tablet is a box with upright sides, a
            pillar is flat and wide. None if there is none
    """
    x1, y1, x2, y2 = OUTLINE_AREA
    white = (image[y1:y2, x1:x2].min(axis=2) >= OUTLINE_WHITE).astype(np.uint8)
    solid = cv2.morphologyEx(white, cv2.MORPH_OPEN, np.ones((9, 9), np.uint8))
    white[cv2.dilate(solid, np.ones((7, 7), np.uint8)) > 0] = 0
    rows = OUTLINE_ROWS[0], OUTLINE_ROW_Y - 25 * count, OUTLINE_ROWS[1], OUTLINE_ROW_Y + 25 * count
    for left, top, right, bottom in (*OUTLINE_HUD, rows):
        white[max(top - y1, 0):max(bottom - y1, 0), max(left - x1, 0):right - x1] = 0
    # 10215 JP 12-31 21:30: her kibo stood before the one side and the rows before the other, 65 px of it were left
    sides = cv2.dilate(white[:OUTLINE_SIDE_Y - y1 + OUTLINE_SIDE], np.ones((1, 3), np.uint8))
    dots = _behind_dots(image)
    if dots:
        # No gap to close at the edge of the area
        sides = cv2.copyMakeBorder(sides, DOTS_GAP, DOTS_GAP, 0, 0, cv2.BORDER_CONSTANT)
        sides = cv2.morphologyEx(sides, cv2.MORPH_CLOSE, np.ones((DOTS_GAP, 1), np.uint8))
    if cv2.morphologyEx(sides, cv2.MORPH_OPEN, np.ones((OUTLINE_SIDE, 1), np.uint8)).any():
        return PUSH[0]
    if dots:
        return None
    parts = cv2.connectedComponentsWithStats(cv2.dilate(white, np.ones((3, 3), np.uint8)))[2][1:]
    # The buttons cut it to pieces
    length = sum(max(wide, high) for _, _, wide, high, area in parts.tolist()
                 if max(wide, high) >= OUTLINE_PIECE and area <= OUTLINE_THIN * (wide + high))
    return PRESS[0] if length >= OUTLINE_LEAST else None


# The pair of 10215 with the view turned to the one pillar, px in the middle of the screen on 9 films of JP: down it
# has 5400 of blue or more, up 1050 at most, whatever else is orange there: the other one before the camera (12-31
# 22:01, and CN 09:32), a glow behind the buttons (23:22), the low sun on the wet floor (23:53, paler than a pillar)
AHEAD_BLUE = 3500


def pillar_up(image, ahead=False):
    """
    The same 按压 row is present in both states. Check the lit surface by the player's feet.

    Args:
        image: Screenshot, RGB
        ahead (bool): If the view is turned to one pillar of the pair of 10215. Only the middle of the screen is its own
            then, see AHEAD_BLUE
    """
    hsv = cv2.cvtColor(image[385:650, 280:1000], cv2.COLOR_RGB2HSV)
    orange = cv2.inRange(hsv, (3, 86, 150), (32, 255, 255))
    # The lowered pillar glows at V 250+. Dusk and night floors are blue too, at V 180-240: PL20388 08:04
    # read the raised pillar under the character as lowered (blue 17k vs orange 9k px) and never pressed it.
    blue = cv2.inRange(hsv, (94, 68, 235), (132, 255, 255))
    if ahead:
        # The other one fills the picture below, if it is the one before the camera
        strong = cv2.inRange(hsv[:155], (3, 130, 150), (32, 255, 255))
        up, down, strong = (cv2.countNonZero(mask[:, 180:540]) for mask in (orange, blue, strong))
        if down >= AHEAD_BLUE and down > 2 * strong:
            return False
        return True if up >= AHEAD_BLUE and up > 2 * down else None
    # Approaching from the side can put the pillar to either side of the character.
    # Do not let a blue skill effect on the opposite side cancel an orange pillar.
    for mask, other, state in ((orange, blue, True), (blue, orange, False)):
        for start in (0, 180, 360):
            area = slice(start, start + 360)
            pixels = cv2.countNonZero(mask[:, area])
            if pixels >= 3500 and pixels > 2 * cv2.countNonZero(other[:, area]):
                return state
    return None


def _side_light(image):
    """PL10182 at 162°: the player and skill buttons split the ring on the right."""
    if getattr(image, 'shape', None) != (720, 1280, 3):
        return None
    # Keep the opposite blue tile and the gold floor stripe out of the crop.
    # Mask the skill, lock, attack and Kibo controls before comparing colours.
    patch = cv2.cvtColor(image[470:554, 746:970], cv2.COLOR_RGB2HSV)
    for x, y, radius in ((897, 468, 43), (831, 531, 30), (1023, 530, 74), (902, 583, 47)):
        cv2.circle(patch, (x - 746, y - 470), radius, (0, 0, 0), -1)
    orange = cv2.inRange(patch, (3, 70, 202), (21, 115, 255))
    blue = cv2.inRange(patch, (94, 68, 210), (132, 255, 255))
    for mask, other, state in ((orange, blue, True), (blue, orange, False)):
        if not 1200 <= cv2.countNonZero(mask) <= 3600 or cv2.countNonZero(other) > 120:
            continue
        # 02:38:47–51: the visible arc bends across a 124x56px box,
        # with a second segment visible between the two right controls.
        if cv2.countNonZero(mask[24:68, 170:216]) < 180:
            continue
        _, _, stats, _ = cv2.connectedComponentsWithStats(mask)
        for x, y, w, h, area in stats[1:].tolist():
            if not (20 <= x <= 54 and 3 <= y <= 24 and 105 <= w <= 142 and 45 <= h <= 68
                    and 1.7 <= w / h <= 2.7 and .07 <= area / (w * h) <= .22):
                continue
            arc = mask[y:y+h, x:x+w]
            third, row = w // 3, h // 3
            if (cv2.countNonZero(arc[:row, :third]) >= 85
                    and cv2.countNonZero(arc[:row, third:2*third]) >= 85
                    and cv2.countNonZero(arc[row:2*row, third:2*third]) >= 70
                    and cv2.countNonZero(arc[2*row:, 2*third:]) >= 95
                    and cv2.countNonZero(arc[row:, :third]) <= 35
                    and cv2.countNonZero(arc[:row, 2*third:]) <= 35):
                return state
    return None


def _night_pillar(image):
    """PL10182: distinguish the bright orange ring from the blue floor under the controls."""
    if getattr(image, 'shape', None) != (720, 1280, 3):
        return None
    if _side_light(image) is True:
        return True
    floor = image[495:650, 678:955]
    hue = cv2.cvtColor(floor, cv2.COLOR_RGB2HSV)
    orange = cv2.inRange(hue, (3, 70, 202), (32, 255, 255))
    # The illuminated section is an arc reaching the bottom of the view.
    # Reject solid areas, the distant glow and the blue lowered pillar.
    blue = cv2.inRange(hue, (94, 68, 210), (132, 255, 255))
    warm, cool = cv2.countNonZero(orange), cv2.countNonZero(blue)
    if warm < 800 and cool >= 2200:
        return False
    if warm < 3200 or cool > 750:
        return None
    _, _, stats, _ = cv2.connectedComponentsWithStats(orange)
    if any(12 <= x <= 54 and 15 <= y <= 49 and 85 <= w <= 150 and y + h >= 148
           and 1900 <= area <= .32 * w * h for x, y, w, h, area in stats[1:].tolist()):
        return True
    return None


# PL20385: after inspecting the first slide from the south, the straight
# approach to the north-west bend runs .54m from the moved tablet.
_WEST_CORNERS = ((116.4, 1221.62), (116.4, 1224.9), (120.24, 1225.66))
_PRESS_STANCE = (122.12, 1224.23)


def _switch_leg(ui, spec, here, end, height, blockers):
    """Keep the entire segment on the board, including its clearance from the tablet."""
    from tasks.explore.minigames.cage_route import _samples
    from tasks.map.route.navmesh import WATER_TAG

    tracked = ui.nav_height_here(here)
    if (tracked is None or abs(tracked - height) > 1.25 or not ui.nav_flight_clear_of_gates(spec.plane, here, end)
            or not .8 <= math.dist(here, end) <= 5.):
        return False
    walk = ui.nav_walk(spec.plane)
    mesh = getattr(walk, 'mesh', None)
    if mesh is None or mesh.vertex_y is None or mesh.tags is None:
        return False
    line = walk.line(here, end)
    if line.water or line.steep or line.is_blocked:
        return False
    # The lower mesh at 242–244m overlaps the board at 250.5m.
    for pos in (here, *_samples(here, end, .2)):
        if not any(mesh.contains(t, pos) and mesh.tags[t] != WATER_TAG and abs(mesh.height(t, pos) - height) < .75
                   for t in mesh.candidates(pos)):
            return False
        if any(math.dist(pos, block[:2]) < 1.4 for block in blockers):
            return False
    route = mesh.route(here, end, heights=(height, height), radius=.35)
    return route.status == 'mesh' and route.points == [end]


def push_aligned(here, step):
    """The actual player-to-tablet vector must agree with the intended axis on the 3 m grid."""
    if here is None:
        return False
    box = step['box_pos'][:2]
    direction = bearing(box, step['to_pos'])
    return (0.85 <= math.dist(here, box) <= 2.45
            and abs(angle_diff(bearing(here, box), direction)) <= step.get('cone', 32))


def approach_flank(here, step):
    """Approaching from the far side would walk straight into the tablet. Pass beside it first."""
    if here is None or push_aligned(here, step):
        return None
    x, z, y = step['box_pos']
    sx, sz, _ = step['stand_pos']
    dx, dz = x - sx, z - sz
    side = 1 if (here[0] - x) * dz - (here[1] - z) * dx >= 0 else -1
    if (here[0] - x) * dx + (here[1] - z) * dz > 0.8 * math.hypot(dx, dz):
        return (x + side * dz * 1.45, z - side * dx * 1.45, y)
    # PL20388 02:30:03: beside the tablet at 1.08 m, the straight walk to the stance cut its
    # corner, hopped onto the stone and landed against the raised pillar behind it.
    # Go round the corner on the same side, 1.75 m out from the stance.
    ex, ez = sx - here[0], sz - here[1]
    length = math.hypot(ex, ez)
    if length <= .3:
        return None
    t = max(0., min(1., ((x - here[0]) * ex + (z - here[1]) * ez) / length ** 2))
    if math.dist((x, z), (here[0] + t * ex, here[1] + t * ez)) >= 1.3:
        return None
    scale = 1.75 / math.hypot(dx, dz)
    return (sx + side * dz * scale, sz - side * dx * scale, y)


def gap_stance(here, step, tablets, raised=()):
    """Shift the stance away from a second tablet immediately behind the push."""
    box = step['box_pos']
    sx, sz, _ = step['stand_pos']
    others = [p for p in tablets if math.dist(p[:2], box[:2]) > .3]
    if not any(math.dist(p[:2], (sx, sz)) < 1.5 for p in others):
        return None
    # PL20389 first and last pushes and PL20388 final push: the nominal
    # 1.75 m stance is only 1.25 m from the other tablet. Approach the gap
    # offset to one side, within 28 degrees and closer to the intended tablet.
    x, z, y = box
    length = math.hypot(sx - x, sz - z)
    if length < 1.:
        return None
    ux, uz = (sx - x) / length, (sz - z) / length
    options = []
    for sign in (-1, 1):
        pose = x + 1.38 * ux - sign * .72 * uz, z + 1.38 * uz + sign * .72 * ux, y
        if all(math.dist(p[:2], pose[:2]) > 1.70 for p in others):
            # 23:07:38: walking into the slot between the two stones from its blocked side stuck 1.2 m short.
            # Prefer the side whose mouth is open, then the nearer one.
            mouth = slot_mouth(step, pose)
            closed = any(math.dist(p[:2], mouth[:2]) < 1.8 for p in [*others, *raised])
            options.append(((closed, math.dist(here, pose[:2]) if here else 0.), pose))
    return min(options)[1] if options else None


def slot_mouth(step, pose):
    """The open end of the slot between the two stones, 2.4 m out from its axis on the side of `pose`."""
    x, z, y = step['box_pos']
    sx, sz, _ = step['stand_pos']
    length = math.hypot(sx - x, sz - z)
    ux, uz = (sx - x) / length, (sz - z) / length
    ax, az = x + 1.6 * ux, z + 1.6 * uz
    px, pz = pose[0] - (x + 1.38 * ux), pose[1] - (z + 1.38 * uz)
    side = math.hypot(px, pz) or 1.
    return ax + 2.4 * px / side, az + 2.4 * pz / side, y


def round_pillar(here, point, end, blockers, radius=2.4, clearance=1.5):
    """
    Corners to walk round a raised pillar she stands right beside, `around()` finds none from there. The shorter way
    that keeps `clearance` from the other blockers, () if she stands on that side already or no way is clear.
    """
    if here is None:
        return ()
    start = bearing(point, here)
    turn = angle_diff(bearing(point, end), start)
    if abs(turn) < 45:
        return ()
    for way in (turn, turn - 360 if turn > 0 else turn + 360):
        count = math.ceil(abs(way) / 50)
        path = [(point[0] + radius * math.sin(math.radians(start + way * i / count)),
                 point[1] + radius * math.cos(math.radians(start + way * i / count)), point[2])
                for i in range(count + 1)]
        if all(math.dist(corner[:2], b[:2]) >= clearance for corner in path for b in blockers):
            return tuple(path)
    return ()


def around(here, end, blockers, clearance=1.5):
    """
    One corner to walk round the first blocker the straight line passes within `clearance` of: 2.2 m to the side
    of it, on the side where the next leg is clear too. () if the line is clear or no side works.
    """
    def gap(a, b, p):
        ex, ez = b[0] - a[0], b[1] - a[1]
        t = max(0., min(1., ((p[0] - a[0]) * ex + (p[1] - a[1]) * ez) / max(ex * ex + ez * ez, 1e-9)))
        return math.dist(p[:2], (a[0] + t * ex, a[1] + t * ez))

    if here is None:
        return ()
    hit = [b for b in blockers if gap(here, end, b) < clearance]
    if not hit:
        return ()
    block = min(hit, key=lambda b: math.dist(here, b[:2]))
    length = math.dist(here, end[:2])
    nx, nz = (end[1] - here[1]) / length, -(end[0] - here[0]) / length
    options = []
    for side in (-1, 1):
        corner = (block[0] + side * 2.2 * nx, block[1] + side * 2.2 * nz, end[2])
        # The first leg starts wherever the character stands, maybe right beside the stone.
        start = min(clearance, math.dist(here, block[:2]) - .05)
        if (gap(here, corner, block) >= start and all(gap(corner, end, b) >= clearance for b in blockers)
                and all(gap(here, corner, b) >= clearance for b in blockers if b is not block)):
            options.append((math.dist(here, corner[:2]) + math.dist(corner[:2], end[:2]), corner))
    return (min(options)[1],) if options else ()


def pillar_bypass(here, point, tablets, floor):
    """Walk around a tablet blocking the line to a switch, favouring the side with more floor."""
    if here is None:
        return ()
    dx, dz = point[0] - here[0], point[1] - here[1]
    length = math.hypot(dx, dz)
    if length <= 2.5:
        return ()
    ux, uz = dx / length, dz / length
    for box in sorted(tablets, key=lambda p: math.dist(here, p[:2])):
        x, z, y = box
        along = (x - here[0]) * ux + (z - here[1]) * uz
        if not (0 < along < length - 1.5) or abs((x - here[0]) * uz - (z - here[1]) * ux) > 1.45:
            continue
        options = []
        for side in (-2.45, 2.45):
            path = [(x + dist * ux + side * uz, z + dist * uz - side * ux, y)
                    for dist in (-min(1.7, along), min(2., length - along))]
            if any(math.dist(p[:2], b[:2]) < 1.7 for p in path for b in tablets):
                continue
            deviation = sum(min(math.dist(p[:2], tile[:2]) for tile in floor) for p in path)
            options.append((deviation, path))
        if options:
            return min(options)[1]
    return ()


class MonumentSquare:
    # A board inside an altar (T14): the goals of the altar stay on the HUD from before its start to after its end, it
    # shows none of its own and counts nowhere (its blueprint shows them only without a parent)
    WITHIN = False

    def __init__(self, ui, spec):
        self.ui = ui
        self.spec = spec
        self.goals = {spec.object_world_pos(o)[:2] for o in spec.objects_by_tag('des')}
        self.raised = {spec.object_world_pos(o) for o in spec.objects_by_spawner(6021500)}
        self.pillars = tuple(self.raised)
        self.tablets = [spec.object_world_pos(o) for o in spec.objects_by_spawner(6021480)]
        self.floor = [spec.object_world_pos(o) for o in spec.objects_by_spawner(6021490, 6021500)]
        self.solved = 0
        # Rows of JP on the last look that are the same for tablets and pillars
        self.same_rows = 0
        # If the word of the only row 押す was told by the distance alone
        self.guessed = False
        # If the view was turned to the pillar, one of a pair
        self.ahead = False
        # The fixed enemy group by the board was beaten in this run.
        self.quiet = False

    def _which_actions(self, count):
        """The words of `count` rows 押す, action_rows.ActionRows.push_or_press"""
        self.same_rows = count
        self.guessed = False
        fix = self.ui.minimap.update(self.ui.device.image, rotation=False)
        if fix.position is None or not fix.local or fix.plane != self.spec.plane:
            return [None] * count
        outlined = outlined_object(self.ui.device.image, count)
        words = which_actions(fix.position, self.tablets, self.pillars, count, outlined)
        # One row without an outline between the two kinds: the distance tells, and told wrong twice (10215 JP 12-31
        # 21:51:38 and 22:18:15, it was the pillar's). Good enough to see what a push did, not for a tap
        self.guessed = outlined is None and words != [None] * count and words != which_actions(
            fix.position, self.tablets, self.pillars, count, outlined, guess=False)
        logger.info(f'T13 pl={self.spec.id}: 押す at {fix.position} is {words}, the outline is on {outlined}')
        return words

    def _start_taken(self):
        """If the board runs after the press on 开启玩法: its goals are up, within an altar the row is gone"""
        from tasks.explore.minigames.runner import find_safe_interact_row

        if not self.ui.is_in_main() or not self._active():
            return False
        return not self.WITHIN or find_safe_interact_row(self.ui.device.image, keywords=START) is None

    def _active(self):
        # The white heading loses contrast on a pale sky. The cyan restart link stays readable.
        return (self.ui.appear(MG_SUBMAP_RESTART)
                or self.ui.appear(MG_SUBMAP_CHALLENGE_CHECK, similarity=0.70))

    def _row(self, actions, *, click=False, push=None):
        """Require two readings of the exact dynamic interact row, on the correct HUD."""
        from tasks.explore.minigames.runner import find_safe_interact_row

        previous = None
        last_camera = None
        corrections = 0
        steps_in = 0
        before_turn = last_drag = None
        misses = Timer(2., count=3)
        shifted = turned = False
        needs_active = self.WITHIN or actions != START
        others = ([point[:2] for point in self.tablets if math.dist(point[:2], push['box_pos'][:2]) > .3]
                  if push else [])
        for _ in self.ui.loop(skip_first=False, timeout=12.0 if push else 4.0):
            if not self.ui.is_in_main() or self._active() != needs_active:
                previous = None
                continue
            if push:
                # On pl=10166 camera_set returned at 24°, then the pan coasted to 78°
                # and the second push went along the perpendicular axis. Re-read the
                # cone on both prompt frames, including the actual click frame.
                fix = self.ui.minimap.update(self.ui.device.image, rotation=False)
                if not push_aligned(fix.position, push) or fix.camera is None:
                    previous = last_camera = None
                    continue
                gap = math.dist(fix.position, push['box_pos'][:2])
                if any(math.dist(fix.position, point) < gap + .12 for point in others):
                    if (click and not shifted and self.spec.id == 20388
                            and self.solved == 1 and len(others) == 1
                            and push['box_pos'][:2] == (904.32, -15.038) and others[0] == (907.143, -14.02)):
                        from tasks.explore.minigames.monument_gap import separate_final_pair

                        if not separate_final_pair(self, push, others[0]):
                            return False
                        # Re-read position, camera and the unique prompt twice after release.
                        shifted = True
                    elif (click and push.get('cone') and steps_in < 2 and fix.camera is not None
                          and 1.6 < gap < 2.6):
                        # 18:57:57 (PL20389): in the slot 2.0 m from the box but 1.0 m from the other tablet, 推动
                        # on screen. Never push then: step towards the box until it is the nearer one.
                        logger.info(f'T13 pl={self.spec.id}: in the slot nearer the other tablet at '
                                    f'{fix.position}, stepping towards the box')
                        walk_pulse(self.ui.device, bearing(fix.position, push['box_pos'])
                                   - (fix.camera + GotoController.CONE_OFFSET), min(320, round((gap - 1.5) * 650)))
                        self.ui._mg_settle(.6)
                        steps_in += 1
                        misses.clear()
                    previous = last_camera = None
                    continue
                if shifted and (not fix.local or fix.plane != self.spec.plane
                                or fix.similarity < .68 or fix.inlier < .42 or self.ui.appear(POPUP_CONFIRM)
                                or self.ui.is_field_combat() or math.dist(fix.position, (905.45, -13.82)) > .65):
                    return False
                direction = bearing(push['box_pos'], push['to_pos'])
                # Four orthogonal push directions have boundaries at 45 degrees. Keep half
                # that margin: on PL10166 a steady 48° for the 31° push otherwise oscillates
                # between 48° and 10° with even the shortest camera correction.
                if abs(angle_diff(fix.camera, direction)) > 22:
                    # The next frame after a drag often predates that input. Two consecutive
                    # 24 degree turns on PL10166 swept the camera from 55 to 5 past a 31 degree
                    # target. Let the view settle and send just one correction per observation.
                    previous = None
                    if last_camera is None or abs(angle_diff(last_camera, fix.camera)) > 7:
                        last_camera = fix.camera
                        continue
                    logger.info(f'T13: correcting camera {fix.camera:.0f} -> {direction:.0f}')
                    if corrections >= 2:
                        return False
                    # Near a wall the view swings further than the drag: -31 degrees moved 65 -> 350,
                    # then +38 moved 350 -> 76. Go two thirds of the way first and use
                    # the measured change per degree for the second correction.
                    error = angle_diff(direction, fix.camera)
                    if before_turn is not None and last_drag:
                        gain = abs(angle_diff(fix.camera, before_turn) / last_drag)
                        damping = 0.8 / max(.93, min(gain, 2.5))
                    else:
                        damping = 0.63
                    last_drag = error * damping
                    before_turn = fix.camera
                    self.ui.joystick.camera_turn(last_drag)
                    self.ui._mg_settle(0.8)
                    corrections += 1
                    misses.clear()
                    previous = last_camera = None
                    continue
                if last_camera is not None and abs(angle_diff(last_camera, fix.camera)) > 7:
                    previous = None
                last_camera = fix.camera
            self.guessed = False
            if push and any(math.dist(fix.position, point) <= 2.45 for point in others):
                from tasks.explore.minigames.runner import OCR_MG_INTERACT

                # Two identical rows in the narrow gap cannot tell us which
                # tablet would be pushed. A single exact row is required.
                rows = [(word, r) for r in OCR_MG_INTERACT.detect_and_ocr(self.ui.device.image)
                        if (word := row_word(r.ocr_text.strip(), actions))]
                row = (rows[0][0], rows[0][1].button) if len(rows) == 1 else None
            else:
                row = find_safe_interact_row(self.ui.device.image, keywords=actions)
            if click and row and self.guessed:
                # No tap on a guess. What hid the outline may be beside it from a little further round
                if not turned:
                    turned = True
                    self.ui.joystick.camera_turn(14)
                    self.ui._mg_settle(.5)
                previous = last_camera = None
                continue
            if push:
                # The low pillar offers 按压 from farther away than the tablet offers 推动.
                # After several stable misses, use the next closer stance instead of waiting.
                if row and row[0] in actions:
                    misses.clear()
                elif misses.start().reached():
                    return False
            if row and row[0] in actions and row[0] == previous:
                if click:
                    logger.info(f'T13 pl={self.spec.id}: {row[0]} camera={last_camera}')
                    self.ui.device.click(row[1])
                return True
            previous = row[0] if row else None
        return False

    def _walk(self, point, threshold=0.65):
        # A long walk at ~1 m/s used to time out crossing pl=10182's 17 m diagonal.
        here = self.ui.minimap.position
        dist = math.dist(here, point[:2]) if here is not None else 20.0
        if dist > 8:
            self.ui._mg_move_to(self.spec.plane, point, threshold=2.4, speed='run', allow_fly=False, timeout=12)
            here = self.ui.minimap.position
        for again in (True, False):
            if self.ui._mg_move_to(self.spec.plane, point, threshold=threshold, speed='walk', allow_fly=False,
                                   timeout=10):
                return True
            # 10215 JP 12-31 22:57:14: after a press the game waited 2 s for its server, four chicks over her, and took
            # neither touch of the stick. Not a step was made, so no obstacle is known: once more
            now = self.ui.minimap.position
            if not again or here is None or now is None or math.dist(here, now) > .2:
                return False
            if not self.ui.is_in_main() or not self._active():
                return False
            logger.info(f'T13 pl={self.spec.id}: not a step from {now}, walking again')

    def _step_closer(self, step):
        """Close the last ~0.35 m without waiting for a slow video frame to release the stick."""
        fix = self.ui.minimap.update(self.ui.device.image, rotation=False)
        if fix.camera is None or not push_aligned(fix.position, step):
            return False
        gap = math.dist(fix.position, step['box_pos'][:2]) - 1.25
        if gap < 0.20:
            return False
        heading = bearing(fix.position, step['box_pos']) - (fix.camera + GotoController.CONE_OFFSET)
        walk_pulse(self.ui.device, heading, min(round(gap * 650), 320))
        self.ui._mg_settle(0.45)
        return True

    def _step_onto_board(self, step):
        """Recover one blocked short walk over a board lip. Never hop through a tablet."""
        from tasks.map.route.navmesh import WATER_TAG

        ui = self.ui
        if not hasattr(ui, 'nav_walk'):
            return False
        mesh = getattr(ui.nav_walk(self.spec.plane), 'mesh', None)
        if mesh is None or mesh.vertex_y is None:
            return False
        previous = None
        for _ in ui.loop(skip_first=False, timeout=3.):
            if not ui.is_in_main() or not self._active() or ui.is_field_combat() or ui.appear(POPUP_CONFIRM):
                return False
            fix = ui.minimap.update(ui.device.image, rotation=False)
            here = fix.position
            point = step['stand_pos']
            if (here is None or not fix.local or fix.camera is None or fix.similarity < .68 or fix.inlier < .42
                    or not 1.15 <= math.dist(here, point[:2]) <= 2.4
                    or 'box_pos' in step and push_aligned(here, step)):
                return False
            height = ui.nav_height_here(here)
            if height is not None and abs(height - point[2]) > 1.5:
                return False
            if (previous is None or math.dist(previous.position, here) > .3
                    or abs(angle_diff(previous.camera, fix.camera)) > 8):
                previous = fix
                continue
            # PL20385: the character stayed below the board at (111.28, 1222.68).
            # Verify a continuous floor at board height, including 0.6 m of runoff.
            dist = math.dist(here, point[:2])
            ux, uz = (point[0] - here[0]) / dist, (point[1] - here[1]) / dist
            for i in range(9):
                d = (dist + .6) * i / 8
                p = here[0] + ux * d, here[1] + uz * d
                if (any(math.dist(p, q[:2]) < 1.45 for q in [*self.tablets, *self.raised])
                        or not any(mesh.tags[t] != WATER_TAG and mesh.contains(t, p)
                                   and abs(mesh.height(t, p) - point[2]) < .8
                                   for t in mesh.candidates(p, radius=.35))):
                    return False
            heading = bearing(here, point) - (fix.camera + GotoController.CONE_OFFSET)
            logger.info(f'T13 pl={self.spec.id}: stepping up from {here} towards {point[:2]}')
            walk_pulse(ui.device, heading, min(320, round(dist * 150)), hop=True)
            ui._mg_settle(.85)
            return True
        return False

    def _pose(self, step, actions, *, click=True):
        ui = self.ui
        # PL20385: the sign was readable on the steps by the first tablet,
        # but those steps were outside the angle for a directional push.
        if actions == START and self._start_from_here():
            return True
        if actions == START and click and self.spec.id == 20389:
            from tasks.explore.minigames.monument_gap import start_from_east

            # Inspect the approach before moving to the default flank.
            # The second leg of that walk can enter the southern encounter.
            started = start_from_east(self, step)
            if started is not None:
                # 14:04:19: its east branch refused two 开启玩法 rows (two tablets in reach) right by the stone.
                # Only on a quiet board: with its guards beaten, a start row by the stone is the board's own.
                return started or (self.quiet and self._start_from_here())
        flank = approach_flank(ui.minimap.position, step)
        if click and actions == PUSH and self.spec.id == 20386:
            from tasks.explore.minigames.monument_west import approach_fourth

            west = approach_fourth(self, step)
            if west is False:
                return False
            if west:
                flank = None
        if flank:
            # PL10182: after the third push the next stance for the same tablet is
            # directly across its solid centre. Use both corners of the clearer side.
            if click:
                self._walk(flank, threshold=.9)
            else:
                bypass = pillar_bypass(ui.minimap.position, step['stand_pos'],
                                       [*self.tablets, *self.raised], self.floor)
                for via in bypass or (flank,):
                    if not self._walk(via, threshold=.65) or not ui.is_in_main() or not self._active():
                        return False
        box = step['box_pos']
        facing = bearing(box, step['to_pos'])
        if actions == START and click and self.spec.id == 20389:
            from tasks.explore.minigames.monument_gap import start_from_east

            started = start_from_east(self, step)
            if started is not None:
                return started
        offset = gap_stance(ui.minimap.position, step, self.tablets, self.raised)
        if offset and actions == PUSH:
            # 01:56:02: in the slot the 推动 row was on screen 0.22 m from the 28° pose, at 36° off the axis.
            # The push snaps to the nearest axis (45° boundaries): accept 42° there (21:03:28: 38.6° with the row up).
            step = {**step, 'cone': 42}
        if offset and click and actions == PUSH:
            # Enter the slot from its open mouth, straight along it, never across a stone's corner.
            mouth = slot_mouth(step, offset)
            logger.info(f'T13 pl={self.spec.id}: into the slot from its mouth {mouth[:2]}')
            for via in (*around(ui.minimap.position, mouth, [*self.tablets, *self.raised]), mouth):
                self._walk(via, threshold=.5)
        # If outside interaction range, close the gap along the same axis. Never walk onto the
        # centre of the tablet: that can put the player on the wrong side of it.
        for scale in ((1.0, .9) if offset else (1.0, .8, .7)):
            point = tuple(a + (b - a) * scale for a, b in zip(box, offset or step['stand_pos']))
            if scale == 1.0:
                arrived = self._walk(point, threshold=.25 if offset else .6)
                if not arrived and not offset and actions == PUSH and click:
                    self._step_onto_board(step)
                if not arrived and offset and actions == PUSH:
                    # 05:36:44: the navigator gave up 1.1 m short of the slot pose at its mouth. Push on with the
                    # stick along the slot; the stones keep the character in it.
                    here = ui.minimap.position
                    fix = ui.minimap.update(ui.device.image, rotation=False)
                    gap = math.dist(here, point[:2]) if here is not None else 0.
                    if .4 < gap < 2.5 and isinstance(getattr(fix, 'camera', None), (int, float)):
                        # 07:47:47 (frames 06-08): the north-west mouth of the 20389 slot is on the grass below
                        # the board lip and the stick alone did not climb it. Hop up into the slot. Hops of 900, 650
                        # and 450 ms (09:47, 11:53, 14:43) all carried 2-3 m across it: the jump carries on its own.
                        logger.info(f'T13 pl={self.spec.id}: into the slot by stick from {here}, {gap:.2f}m')
                        walk_pulse(ui.device, bearing(here, point) - (fix.camera + GotoController.CONE_OFFSET),
                                   150, hop=True)
                        ui._mg_settle(.8)
            elif not ui.is_in_main():
                return False
            elif scale == 0.7 or not self._step_closer(step):
                self._walk(point, threshold=0.25)
            if not ui.is_in_main():
                return False
            if not click and actions == PUSH and self._inspect_object(box, PUSH):
                return True
            if scale == .8 and not click and actions == PUSH and self.spec.id == 20388:
                from tasks.explore.minigames.monument_sixth import verify_sixth

                verified = verify_sixth(self, step)
                if verified is not None:
                    return verified
            if actions == START and self._start_from_here():
                return True
            # Use a coarse initial turn only. Final alignment is measured in _row, where
            # we can wait for a pan to settle instead of stacking new drags on stale frames.
            if not ui.camera_set(facing, threshold=35 if actions == PUSH else 12):
                continue
            # A timeout 1 m off the waypoint may still have the correct angle and prompt.
            # Conversely, a reported arrival after coasting may now face the wrong side.
            here = ui.minimap.result.position
            if push_aligned(here, step) and self._row(actions, click=click, push=step if actions == PUSH else None):
                return True
            if scale == 1. and click and actions == PUSH and self.spec.id == 20386:
                from tasks.explore.minigames.monument_third import recover_third

                recovered = recover_third(self, step)
                if recovered is not None:
                    return recovered
            logger.info(f'T13 pl={self.spec.id}: no aligned {actions} at {here}, expected {point[:2]}')
        return False

    def _start_from_here(self):
        here = self.ui.minimap.position
        # PL20389 14:04:16: the walk to the start stance stuck 2.61 m from the first tablet with its 开启玩法 on
        # screen. Any start row by a tablet starts the same board, two of them included.
        if here is None or not any(.85 <= math.dist(here, point[:2]) <= 3. for point in self.tablets):
            return False
        return self._row(START, click=True)

    def _still(self, point, before):
        """
        Returns:
            bool: If two different pictures in a row show the switch as it was, and none before them as it should be
        """
        last = None
        for _ in self.ui.loop(skip_first=False, timeout=2.0):
            if not self.ui.is_in_main() or not self._active():
                return False
            image, state = self.ui.device.image, self._pillar_state(point)
            if state is (not before):
                return False
            if state is not before:
                last = None
            elif last is None:
                last = image
            elif not np.array_equal(last, image):
                return True
        return False

    def _check_ring(self, point):
        return (self.spec.id == 10182
                and point == (221.053, 350.491, 142.784))

    def _pillar_state(self, point):
        if self._check_ring(point) and _night_pillar(self.ui.device.image) is True:
            return True
        return pillar_up(self.ui.device.image, **({'ahead': True} if self.ahead else {}))

    def _inspect_object(self, target, actions, *, before=None):
        """Check an isolated interaction from two fresh local fixes without moving or clicking."""
        from tasks.explore.minigames.runner import OCR_MG_INTERACT

        ui = self.ui
        if actions == PUSH:
            objects = self.tablets
        elif actions == PRESS and before is not None:
            objects = [self.spec.object_world_pos(o) for o in self.spec.objects_by_spawner(6021500)]
        else:
            return False
        if not any(point[:2] == target[:2] for point in objects):
            return False
        neighbours = [point[:2] for point in objects if point[:2] != target[:2]]
        previous = None
        for _ in ui.loop(skip_first=False, timeout=4.5):
            if (not ui.is_in_main() or not self._active() or ui.appear(POPUP_CONFIRM)
                    or ui.is_field_combat()):
                return False
            fix = ui.minimap.update(ui.device.image, rotation=False)
            if (not fix.local or fix.position is None or fix.plane != self.spec.plane
                    or fix.similarity < .68 or fix.inlier < .42
                    or math.dist(fix.position, target[:2]) > 2.45
                    or any(math.dist(fix.position, other) <= 2.8 for other in neighbours)):
                previous = None
                continue
            rows = [r for r in OCR_MG_INTERACT.detect_and_ocr(ui.device.image)
                    if r.ocr_text.strip() in actions]
            if len(rows) != 1 or (before is not None and self._pillar_state(target) is not before):
                previous = None
                continue
            if (previous and math.dist(previous[0], fix.position) <= .45
                    and math.dist(previous[1], rows[0].center) <= 8):
                logger.info(f'T13 pl={self.spec.id}: confirmed {actions} at {target[:2]} from {fix.position}')
                return True
            previous = fix.position, rows[0].center
        return False

    def _landing_side(self, target, here):
        """Find a free side to *inspect* a tablet when its future stance is still blocked."""
        blockers = [p for p in [*self.tablets, *self.raised] if p[:2] != target[:2]]
        x, z, y = target
        radius = math.dist(here, (x, z))
        if not 1.35 <= radius <= 2.6:
            return None
        approach = (here[0] - x) / radius, (here[1] - z) / radius
        options = []
        for tile in self.floor:
            d = math.dist(tile[:2], (x, z))
            if not 2.85 <= d <= 3.15:
                continue
            dx, dz = (x - tile[0]) / d, (z - tile[1]) / d
            # Only inspect from the adjacent side. A diagonal shortcut through
            # the tablet can jam the player against the stone.
            if abs(dx * approach[0] + dz * approach[1]) > .38:
                continue
            pose = x + 1.75 * dx, z + 1.75 * dz, y
            bend = x + 2.25 * (dx + approach[0]), z + 2.25 * (dz + approach[1]), y
            if any(math.dist(p[:2], tile[:2]) < 1.5 or math.dist(p[:2], pose[:2]) <= 2.45
                   or math.dist(p[:2], bend[:2]) < 1.7 for p in blockers):
                continue
            options.append((bend, dict(box_pos=target, stand_pos=pose, to_pos=tile)))
        return options[0] if len(options) == 1 else None

    def _verify_landing(self, target, remaining):
        """Check the moved tablet before touching another one. Reacquire from the next push side, read-only."""
        self._walk(target, threshold=1.8)
        if not self.ui.is_in_main() or not self._active():
            return False
        here = self.ui.minimap.position
        if here is None or math.dist(here, target[:2]) > 4:
            return False
        # A nearby tablet may have an identical row. Do not use it as evidence of this slide.
        close = math.dist(here, target[:2]) <= 2.45
        isolated = all(p == target or math.dist(here, p[:2]) > 2.45 for p in self.tablets)
        if (self.spec.id == 20385 and close and isolated
                and remaining and remaining[0]['action'] == 'toggle_za'):
            from tasks.explore.minigames.monument_corner import verify_south

            verified = verify_south(self, target)
            if verified is not None:
                return verified
        if close and isolated and self._row(PUSH):
            return True
        later = next((s for s in remaining if s.get('box_pos') == target), None)
        if not later or not self.ui.is_in_main() or not self._active():
            return False
        if self.spec.id == 20386:
            from tasks.explore.minigames.monument_corner import approach_corner

            reached = approach_corner(self, target)
            if reached is not None:
                return reached and self._inspect_object(target, PUSH)
        # PL20385: after slide one, the reverse stance is 1.25 m from
        # a raised pillar. The next step lowers it; do not press it early.
        if any(math.dist(p[:2], later['stand_pos'][:2]) < 1.5 for p in self.raised):
            alternate = self._landing_side(target, here)
            if alternate is None:
                return False
            bend, inspect = alternate
            logger.info(f'T13 pl={self.spec.id}: verifying beside the raised pillar from {inspect["stand_pos"][:2]}')
            if not self._walk(bend, threshold=.65) or not self.ui.is_in_main() or not self._active():
                return False
            return self._pose(inspect, PUSH, click=False)
        logger.info(f'T13 pl={self.spec.id}: verifying moved tablet from its next stance {later["stand_pos"][:2]}')
        return self._pose(later, PUSH, click=False)

    def _west_switch(self, point):
        """Walk around the first moved tablet to the observed PL20385 pressing position."""
        ui = self.ui
        if (self.spec.id != 20385 or self.spec.plane != 101000
                or point != (121.812, 1222.436, 250.53) or point not in self.raised
                or (118.886, 1223.098, 250.53) not in self.tablets
                or ui.minimap.position is None or math.dist(ui.minimap.position, (118.72, 1221.62)) > .65):
            return None
        # 03:11:14: the first via point previously triggered a jump,
        # carrying the player 1.4m beyond it. Check the actual corner
        # reached after every short walk before committing to the next.
        origin = (118.72, 1221.62)
        blockers = [*self.tablets, *self.raised]
        for end in (*_WEST_CORNERS, _PRESS_STANCE):
            previous = None
            for _ in ui.loop(skip_first=False, timeout=4.5):
                if (not ui.is_in_main() or not self._active() or ui.appear(POPUP_CONFIRM)
                        or ui.is_field_combat() or ui.is_mounted() or ui.is_flying()):
                    return False
                fix = ui.minimap.update(ui.device.image, rotation=False)
                here = fix.position
                if (not fix.local or fix.plane != self.spec.plane or here is None
                        or not (fix.similarity >= .68 and fix.inlier >= .42)
                        or math.dist(here, origin) > .95):
                    previous = None
                    continue
                if previous is not None and math.dist(previous, here) <= .25:
                    break
                previous = here
            else:
                if end == _PRESS_STANCE:
                    from tasks.explore.minigames.monument_realign import finish_west_turn

                    return finish_west_turn(self, point)
                return False
            if not _switch_leg(ui, self.spec, here, end, point[2], blockers):
                if end == _WEST_CORNERS[0] and game_lang() == 'jp':
                    # 12-31 19:16: a stop .1 m nearer to the tablet than on CN. Nothing was walked yet, the way of
                    # the other boards is open. CN gives the round up here as before
                    return None
                return False
            logger.info(f'T13 pl=20385: walk around the moved tablet from {here} to {end}')
            self._walk((*end, point[2]), threshold=.65)
            origin = end
        # The final walk can time out beside the switch. The caller
        # must independently verify two local fixes, the row and colour.
        return True

    def _twins(self, point):
        """
        Returns:
            list: Other pillars whose 按压 could be the one on the screen beside this pillar: every pillar has the same
                row, read up to 2.45 m from it. Of all boards only 10215 has such a pair, 2.6 m apart
        """
        return [p for p in self.pillars if p[:2] != point[:2] and math.dist(p[:2], point[:2]) < 4.2]

    def _side_stance(self, point, twins=()):
        """
        Stand on the free tile next to a pillar, 1.7 m from its centre: the closest to the player, beside `twins` the
        one farthest from them, and none within reach of their row.
        """
        here = self.ui.minimap.position
        if here is None:
            return None
        blockers = [p for p in [*self.tablets, *self.raised] if p[:2] != point[:2]]
        options = []
        for tile in self.floor:
            d = math.dist(tile[:2], point[:2])
            if not 2.5 <= d <= 3.5 or any(math.dist(tile[:2], b[:2]) < 1.5 for b in blockers):
                continue
            options.append(tuple(c + (t - c) * 1.7 / d for c, t in zip(point[:2], tile[:2])) + (point[2],))
        if twins:
            gaps = {p: min(math.dist(p[:2], t[:2]) for t in twins) for p in options}
            return max((p for p in options if gaps[p] > 2.8), key=gaps.get, default=None)
        return min(options, key=lambda p: math.dist(here, p[:2]), default=None)

    def _face(self, point):
        """
        Turn the character towards a switch with a tap of the stick. 01:58:20: back out of an overshoot, 2.02 m
        from the lowered pillar but facing away from it, no 按压 for 6 s; 11:59:33 read it at 2.06 m facing it.
        """
        fix = self.ui.minimap.update(self.ui.device.image, rotation=False)
        if (not isinstance(getattr(fix, 'position', None), tuple)
                or not isinstance(getattr(fix, 'camera', None), (int, float))):
            return
        heading = bearing(fix.position, point) - (fix.camera + GotoController.CONE_OFFSET)
        walk_pulse(self.ui.device, heading, 90)
        self.ui._mg_settle(.5)

    def _two_rows(self):
        """
        Returns:
            bool | None: If two pillars offer 按压, on two looks. None if nothing was read for 2 s, which is not one row
        """
        from tasks.explore.minigames.runner import OCR_MG_INTERACT

        previous = None
        for _ in self.ui.loop(skip_first=False, timeout=Timer(2., count=3)):
            count = sum(bool(row_word(row.ocr_text.strip(), PRESS))
                        for row in OCR_MG_INTERACT.detect_and_ocr(self.ui.device.image))
            if count and count == previous:
                return count > 1
            previous = count
        return None

    def _away_from_twin(self, point, twin):
        """
        10215 JP 12-31 23:53:15: 1.5 m from the first pillar and 3.4 m from the second both rows were there, the upper
        one was that of the second. To the side of the pillar where the other one is out of reach.

        Returns:
            bool: If no second row is there. None at all is for the next look, only this pillar is within reach
        """
        dist = math.dist(point[:2], twin[:2])
        far = tuple(a + (a - b) * 1.75 / dist for a, b in zip(point[:2], twin[:2])) + (point[2],)
        logger.info(f'T13 pl={self.spec.id}: two pillars offer a row at {self.ui.minimap.position}, '
                    f'to {far[:2]}')
        for via in (*round_pillar(self.ui.minimap.position, point, far, [*self.tablets, *self.raised - {point}]), far):
            walked = self._walk(via, threshold=.5)
        here = self.ui.minimap.position
        if here is None or not walked and not 1.05 <= math.dist(here, point[:2]) <= 2.3:
            return False
        self._face(point)
        self.ui.camera_set(bearing(here, point), threshold=20)
        return self._two_rows() is not True

    def _toggle(self, point):
        self.ahead = False
        # PL10173 opens the board while standing directly behind the tablet. Going
        # straight to the first pillar stalls against it, even with an automatic jump.
        west = self._west_switch(point)
        if west is False:
            return False
        before = point in self.raised
        # PL20388 06:00:36: a walk onto the lowered pillar stopped on top of it, 0.94 m from
        # its centre, and no 按压 was offered. Raise it from the adjacent tile instead.
        # 10215 12-30: 1.3 m from the second pillar already, but still before the first one pressed down, whose row and
        # blue light were read. The first one keeps its old way: a tablet stands beside it, no tile is left.
        twins = [] if west else self._twins(point)
        stance = None if west or (before and not twins) else self._side_stance(point, twins)
        if west is None:
            if stance and before:
                vias = round_pillar(self.ui.minimap.position, point, stance, [*self.tablets, *self.raised - {point}])
            elif stance:
                # PL20388 10:11: the hand-pulsed walk round the moved tablet stalled 1.2 m from its
                # first bend. Walk with the navigator, round the corner of whatever tablet is in the way.
                vias = around(self.ui.minimap.position, stance, [*self.tablets, *self.raised])
            else:
                vias = pillar_bypass(self.ui.minimap.position, point, self.tablets, self.floor)
            for via in vias:
                # 10215 JP 12-31 22:19:57: the tablet before had been checked from the ground below the board, whose
                # edge held her 1.9 m before the corner. Up over it once, as before a push
                if not self._walk(via, threshold=0.8) and not (
                        self._step_onto_board({'stand_pos': via}) and self._walk(via, threshold=0.8)):
                    return False
        # PL20385 at (122.12,1224.23): the walk stopped 1.82 m short.
        # The orange top and the exact 按压 row remained visible.
        if west:
            arrived = True
        elif stance:
            # 23:09:33: the walk coasted 0.7 m past the stance onto the lowered pillar, 0.95 m from its centre,
            # where no 按压 shows. Walk back out once; the way out coasts away from the pillar.
            arrived = False
            for _ in range(2):
                walked = self._walk(stance, threshold=.5)
                here = self.ui.minimap.position
                gap = math.dist(here, point[:2]) if here is not None else None
                if (gap is None or gap >= 1.05) and (walked or (gap is not None and gap <= 2.3)):
                    arrived = True
                    break
            if arrived:
                self._face(point)
            if arrived and twins:
                here = self.ui.minimap.position
                if here is None or min(math.dist(here, t[:2]) for t in twins) <= 2.45:
                    logger.warning(f'T13 pl={self.spec.id}: at {here}, the row could be the one of another pillar')
                    return False
                # Which of them is up is read off the screen
                self.ui.camera_set(bearing(here, point), threshold=20)
        else:
            arrived = self._walk(point, threshold=1.5)
        if arrived and twins and self._two_rows() is not False and not self._away_from_twin(point, twins[0]):
            return False
        if not arrived or west or self._check_ring(point):
            if not self._inspect_object(point, PRESS, before=before):
                if self.spec.id == 20388 and before:
                    from tasks.explore.minigames.monument_rim import press_first

                    return press_first(self, point, left_only=True)
                return False
        elif not self._row(PRESS):
            return False
        elif self._colour(ahead=bool(twins)) is not before:
            if self.spec.id == 20388 and before:
                from tasks.explore.minigames.monument_rim import press_first

                return press_first(self, point)
            logger.info(f'T13 pl={self.spec.id}: the pillar at {point[:2]} does not read {"up" if before else "down"} '
                        f'from {self.ui.minimap.position}, no press')
            return False
        # If only the ring distinguished a raised switch, losing the ring alone
        # is ambiguous. Require a blue light at the same spot after the press.
        check_light = (before and self._check_ring(point)
                       and pillar_up(self.ui.device.image) is not True)
        side_light = check_light and _side_light(self.ui.device.image) is True
        pressed_image = (self.ui.device.image.copy()
                         if self.spec.id == 20388 and not before else None)
        # The colour alone tells what a press did, except where only the ring or a check of its own can (see above)
        plain = not check_light and self.spec.id != 20388
        for again in ((True, False) if plain else (False,)):
            if not self._row(PRESS, click=True):
                return False
            self.switch_seen = False
            self.ui._mg_settle(1.0)
            self.ahead = bool(stance and twins and not before)
            for turn in ((False, True) if stance or plain else (False,)):
                if turn and self.ui.minimap.position is not None:
                    # PL20388 11:59:34: the camera looked north, away from the pillar, and the raised orange top came
                    # up below the view. 07:49:48: turning at once lost a raise that was plainly at the character's
                    # feet. Read first; turn to the pillar only when no change was seen.
                    # 12-27 10:05:07 PL10215: the same for a pillar pressed down, 76 degrees to the left of the view.
                    here = self.ui.minimap.position
                    self.ui.camera_set(bearing(here, point), threshold=20)
                    self.ahead = bool(twins)
                if self._read_switch(point, before, side_light, check_light):
                    return True
            if not again or not self.ui.is_in_main() or not self._active():
                break
            if self.switch_seen or not self._still(point, before):
                break
            logger.info(f'T13 pl={self.spec.id}: the pillar at {point[:2]} is still {"up" if before else "down"} '
                        f'after the press, from {self.ui.minimap.position}, pressing once more')
            # The game did not take it: a press that was taken shows
        if self.spec.id == 20388 and not before:
            from tasks.explore.minigames.monument_fork import verify_west_lift

            if verify_west_lift(self, point, pressed_image):
                self.raised.add(point)
                return True
        return False

    def _colour(self, ahead=False):
        """
        Returns:
            bool | None: If the pillar she looks at is up, the same on two pictures in a row, None without such two in 4 s
        """
        previous = None
        for _ in self.ui.loop(skip_first=False, timeout=4.):
            if not self.ui.is_in_main() or not self._active():
                return None
            # 10215 JP 12-31 23:22: one picture with a skill over the light ended the round
            state = pillar_up(self.ui.device.image, **({'ahead': True} if ahead else {}))
            if state is not None and state is previous:
                return state
            previous = state
        return None

    def _read_switch(self, point, before, side_light, check_light):
        """Two readings of the changed switch colour within 4 s."""
        stable = 0
        for _ in self.ui.loop(skip_first=False, timeout=4.0):
            if not self.ui.is_in_main() or not self._active():
                return False
            if side_light:
                # Blue on the neighbouring tile was already present before
                # the press. Confirm a blue ring in the original right sector.
                if self.ui.appear(POPUP_CONFIRM) or self.ui.is_field_combat():
                    return False
                fix = self.ui.minimap.update(self.ui.device.image, rotation=False)
                if (not fix.local or fix.plane != self.spec.plane or fix.position is None
                        or fix.similarity < .68 or fix.inlier < .42 or math.dist(fix.position, point[:2]) > 2.45):
                    return False
                state = _side_light(self.ui.device.image)
            else:
                state = _night_pillar(self.ui.device.image) if check_light else self._pillar_state(point)
            if state is (not before):
                self.switch_seen = True
                stable += 1
                if stable == 2:
                    self.raised.symmetric_difference_update({point})
                    return True
            else:
                stable = 0
        return False

    def _other_row(self, step):
        """
        JP has 押す for both: if a push did nothing, the row was that of the one pillar near by, or the game did not take
        the tap. The pillar tells: put it back if it changed, or if nothing can be read of it.

        Returns:
            bool: If it is as before, and the push can be tried again
        """
        here = self.ui.minimap.position
        if game_lang() != 'jp' or here is None or not self.ui.is_in_main() or not self._active():
            return False
        near = [p for p in self.pillars if math.dist(here, p[:2]) <= PILLAR_REACH]
        if len(near) != 1:
            return False
        self.ui.camera_set(bearing(here, near[0]), threshold=20)
        if self._colour(ahead=bool(self._twins(near[0]))) is (near[0] in self.raised):
            logger.info(f'T13 pl={self.spec.id}: no slide from {here}, the pillar at {near[0][:2]} is as it was, '
                        f'pushing once more')
            return True
        logger.info(f'T13 pl={self.spec.id}: no slide from {here}, back with the pillar at {near[0][:2]} and once more')
        self.raised.symmetric_difference_update(near)
        return self._toggle(near[0])

    def _check_slide(self, step):
        """Check release at the origin and count each newly occupied destination twice."""
        from tasks.explore.minigames.runner import find_safe_interact_row, parse_progress_pair

        target = step['to_pos'][:2]
        speed = float(self.spec.parsed_params().get('BoxMoveSpeed', 5))
        self.ui._mg_settle(math.dist(step['box_pos'][:2], target) / max(speed, 1) + 0.5)
        on_goal = target in self.goals
        if on_goal:
            self.solved += 1
        verified = 0
        rows = self.same_rows
        uncovered = any(math.dist(p[:2], step['box_pos'][:2]) < .3 for p in self.pillars)
        for _ in self.ui.loop(skip_first=False, timeout=3.5):
            if not self.ui.is_in_main():
                verified = 0
                continue
            self.same_rows = 0
            if not self._active():
                # On the last push the counter may disappear before the reader sees N/N.
                # This only permits looking for the board's own reward at its exact position.
                ok = self.solved == len(self.goals)
            elif on_goal and not self.WITHIN:
                count = parse_progress_pair(OCR_MONUMENT_PROGRESS.ocr_single_line(self.ui.device.image))
                ok = count == (self.solved, len(self.goals))
            else:
                ok = find_safe_interact_row(self.ui.device.image, keywords=PUSH) is None
                if rows:
                    # Whose row is left does not matter: she has not moved, so one less is that of the tablet. 10215 JP
                    # 12-31 21:41: that of the pillar was taken for the tablet that had slid away. A tablet that stood
                    # on a lowered pillar leaves the row of that one, the outline tells (21:52)
                    ok = self.same_rows < rows or uncovered and ok and self.same_rows == rows
            verified = verified + 1 if ok else 0
            if verified >= 2:
                return True
        return False

    def guard_groups(self):
        """Fixed enemy groups standing on or next to the board (within 6 m of a tile, same level)."""
        from tasks.map.route.target import select_targets

        tiles = [*self.floor, *self.tablets]
        return [t for t in select_targets(self.spec.plane, categories=['enemy_fixed'])
                if any(math.dist(t.position[:2], p[:2]) <= 6. and abs(t.height - p[2]) <= 3. for p in tiles)]

    def _clear_guards(self):
        """
        PL20389: the Lv.62 elite of group 6202, 3 m south of the board, walked onto it and hit the character on
        every approach to the first tablet (05:10, 05:58). It respawns after 600 s, longer than the board takes:
        beat it at its spot first, the way WorldFight does (provoke, with the plate and special kibo guards).

        Returns:
            str: DONE, SKIP if they are not to be attacked, FAILED
        """
        ui = self.ui
        for group in self.guard_groups():
            if ui.field_special_kibo() is not None:
                return SKIP
            logger.info(f'T13 pl={self.spec.id}: enemy group {group.ref} at {group.position} guards the board, '
                        f'fighting it first')
            # Stay on the north of the board, clear of the tablets: the elite came to (986.96, 1374.09), 10 m from
            # its spawn, on its own. WorldFight fights blocked elites from 12 m.
            ui._mg_move_to(self.spec.plane, (*group.position, group.height), threshold=10., allow_fly=False,
                           timeout=15.)
            # 08:00:53: two Lv.62 elites (shielded) were still at 25-40% HP after 117 s, the team at full HP.
            result = ui.field_fight(provoke=True, timeout=360, shiny_action='abort')
            if result in FIELD_REFUSED:
                return SKIP
            if result not in ('win', 'none'):
                return FAILED
        return DONE

    def _reward(self):
        for chest in self.spec.objects_by_spawner(50030):
            pos = self.spec.object_world_pos(chest)
            # 20385 JP 12-31 19:52: she stood still for 6 s after the last push, the scene of the solved board, and the
            # walk gave up 5.7 m from the chest. CN has one try as before
            if not any(self._walk(pos, threshold=1.3) for _ in range(2 if game_lang() == 'jp' else 1)):
                continue
            if self.ui.interact_until_gone(CHEST_INTERACTIONS, wait=self.ui.CHEST_ROW_WAIT,
                                           taps=self.ui.CHEST_TAPS, retap=self.ui.CHEST_RETAP):
                self.ui.chest_count += 1
                return DONE
        return FAILED

    def run(self, plan):
        from tasks.explore.minigames.runner import OCR_MG_INTERACT

        OCR_MG_INTERACT.push_or_press = self._which_actions
        try:
            return self._run(plan)
        finally:
            OCR_MG_INTERACT.push_or_press = None

    def _run(self, plan):
        self.ui._mg_dismount()
        # The 'root' marker is often just a floor tile. The game offers 开启玩法 at the
        # tablets themselves. Activate before approaching any of the pillar controls.
        first = next(step for step in plan if step['action'] == 'push')
        if self.guard_groups():
            cleared = self._clear_guards()
            if cleared != DONE:
                logger.warning(f'T13 pl={self.spec.id}: the enemies by the board are still there')
                return cleared
            self.quiet = True
            # PL20389 11:57:34: back on the landing pad after the fight, the first hand-pulsed step of the
            # northern approach went 1.2 m the wrong way and the approach gave up. With the guards beaten the
            # board is quiet: walk with the navigator to the free tile beside the first tablet and start there.
            stance = self._side_stance(first['box_pos'])
            if stance is not None:
                logger.info(f'T13 pl={self.spec.id}: guards beaten, walking to the start stance {stance[:2]}')
                # 20:38:54: the corner walk stuck 0.5 m short of its via point and the run gave up there.
                # Where each walk stops does not matter: the start read below checks the actual position.
                for via in (*around(self.ui.minimap.position, stance, self.tablets), stance):
                    self._walk(via, threshold=.5)
        if not self._pose(first, START):
            logger.warning(f'T13 pl={self.spec.id}: no start prompt on the initial tablet')
            # 20385 JP 12-31 20:09: solved at the visit before, no start any more, and its chest still stood there
            return self._reward() if game_lang() == 'jp' and not self.WITHIN else FAILED
        for attempt in range(2):
            self.ui._mg_settle(0.8)
            if not self.ui.is_in_main():
                self.ui._mg_dismiss_intro(start_drawer=False)
            # Within an altar only the missing row tells, and one look can miss a row
            looks, needed = 0, 2 if self.WITHIN else 1
            for _ in self.ui.loop(skip_first=False, timeout=3.0):
                looks = looks + 1 if self._start_taken() else 0
                if looks >= needed:
                    break
            started = looks >= needed
            # 17:01:32 (PL20389): the tap on 开启玩法 was not taken (the row stayed, no challenge HUD).
            # Tap the same start row once more; never a different one.
            if started or attempt or not self._start_from_here():
                break
        if not started:
            logger.warning(f'T13 pl={self.spec.id}: start was not acknowledged')
            return FAILED
        for i, step in enumerate(plan):
            logger.info(f'T13 pl={self.spec.id} step {i + 1}/{len(plan)}: {step}')
            if step['action'] == 'toggle_za':
                if not self._toggle(step['pos']):
                    logger.warning('T13: pillar did not switch state')
                    return FAILED
                continue
            pushed = None
            if i == 1 and self.spec.id == 20386:
                from tasks.explore.minigames.monument_east import push_second

                pushed = push_second(self, plan[0], step)
            if pushed is None:
                pushed = self._pose(step, PUSH)
            solved = self.solved
            slid = pushed and self._check_slide(step)
            if pushed and not slid and self._other_row(step):
                self.solved = solved
                slid = self._pose(step, PUSH) and self._check_slide(step)
            if not slid:
                logger.warning('T13: unconfirmed push, abandoning plan')
                return FAILED
            moved = min(range(len(self.tablets)), key=lambda j: math.dist(self.tablets[j][:2], step['box_pos'][:2]))
            self.tablets[moved] = step['to_pos']
            # The next push will independently reacquire the moved tablet at its expected
            # location. If changing tablets or operating a pillar, verify this landing now.
            target = step['to_pos']
            if target[:2] not in self.goals and (i + 1 == len(plan) or plan[i + 1].get('box_pos') != target):
                if not self._verify_landing(target, plan[i + 1:]):
                    # 05:33:16 (PL20389 step 3): the slide was released and confirmed, but the walk to its next
                    # stance stuck 2.1 m short. The next push of that tablet checks its own aligned row; go on.
                    logger.warning(f'T13: no verified push prompt at predicted stop {target}, continuing')
        return self._reward() if self.solved == len(self.goals) else FAILED
