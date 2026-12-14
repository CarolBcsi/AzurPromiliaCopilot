"""PL10114 flowers 8 and 9 on the continuous rock above the lower path."""
import math
import time

from alasio.logger import logger

from module.base.lang import game_lang
from tasks.explore.minigames.cage_route import _samples
from tasks.explore.minigames.data import minigame_spec
from tasks.explore.minigames.wind_contact import _quiet, entry_risk
from tasks.map.control.joystick import walk_pulse
from tasks.map.control.waypoint import GotoController, MotionModel
from tasks.map.resource.resource import angle_diff, bearing
from tasks.map.route.navmesh import load_navmesh
from tasks.map.route.target import select_targets
from tasks.map.route.walk import BLOCKED, LAND, NEAR, ROAD, load_walk

SEVENTH = (-20.341, 721.38, 108.996)
EIGHTH = (-27.552, 722.037, 108.466)
NINTH = (-31.763, 728.988, 108.266)
SPAN = math.dist(EIGHTH[:2], NINTH[:2])
DX, DZ = ((b-a)/SPAN for a, b in zip(EIGHTH[:2], NINTH[:2]))
# Scene 100, collider 4606. The top of the rock is continuous here.
# The centre line skims the western cliff. At .46m to its east the
# upward normal stays above .82, with no solid at body height.
OFFSET = .46
PROFILE = ((0., 108.49), (1., 108.49), (3., 108.67), (4., 108.74),
           (6., 108.72), (7., 108.61), (8., 108.36), (8.7, 108.32))
# These 2m cells have no navigation triangles. Never accept a newly
# blocked cell or use the underlying 101m level as the rock surface.
HOLES = {(-28, 723), (-28, 725), (-30, 725), (-30, 727), (-30, 729), (-32, 729)}


def _along(p):
    x, z = p[0] - EIGHTH[0], p[1] - EIGHTH[1]
    return x*DX + z*DZ, x*DZ - z*DX


def _inside(p):
    along, side = _along(p)
    if -.85 <= along <= .6:
        return -.2 <= side <= .88
    if .6 < along <= 1.15:
        return -.05 <= side <= .76
    return 1.15 < along <= 8.7 and .23 <= side <= .69


def rock_surface(mesh, p, site):
    """Supplement missing triangles only. Never override an existing floor or a water tag."""
    if (site != 10114 or game_lang() != 'cn' or not _inside(p) or mesh is None
            or mesh is not load_navmesh(100000) or mesh.tags is None or mesh.vertex_y is None
            or any(mesh.contains(t, p) for t in mesh.candidates(p))):
        return None
    along, _ = _along(p)
    for (a, y), (b, z) in zip(PROFILE, PROFILE[1:]):
        if along <= b:
            return y + max(0., along-a) * (z-y) / (b-a)
    return None


def rock_lane(ui, spec, walk, a, b):
    """Check both the intended line and the measured travel, never clearing a learned obstruction."""
    from tasks.explore.minigames.wind_melody import _surface

    base = load_walk(100000)
    if (spec.id != 10114 or spec.plane != 100000 or game_lang() != 'cn' or spec != minigame_spec(10114)
            or not base or not walk or walk.plane != 100000 or walk.cell != 2. or walk.origin != base.origin
            or walk.mesh is not load_navmesh(100000) or not ui.nav_flight_clear_of_gates(spec.plane, a, b)
            or not math.dist(a, b) <= 9.5):
        return False
    blocked = ui.nav_blocked_cells(spec.plane)
    if not isinstance(blocked, (set, frozenset)):
        return False
    line = walk.line(a, b)
    if line.water or line.steep:
        return False
    last = None
    for p in (a, *_samples(a, b, .15)):
        i, j = walk.cell_of(*p)
        if (not walk.contains(i, j) or (i, j) in blocked or ui.nav_gate_at(spec.plane, p)
                or walk.classes[j, i] != base.classes[j, i]):
            return False
        kind = walk.classes[j, i]
        if kind == BLOCKED:
            if not _inside(p) or walk.centre(i, j) not in HOLES:
                return False
        elif kind not in (LAND, NEAR, ROAD):
            return False
        y = _surface(walk.mesh, p, spec.id)
        if y is None or not 108.05 <= y <= 109.65 or (last is not None and abs(y-last) > .45):
            return False
        last = y
    return True


def approach_rock(melody, fix, point):
    """One already verified light. Keep the existing fresh-frame and original arrival checks."""
    from tasks.explore.minigames.wind_melody import _surface

    ui, spec, walk = melody.ui, melody.spec, melody.walk
    if (point not in (EIGHTH, NINTH) or spec.id != 10114 or game_lang() != 'cn'
            or tuple(melody.path[6:9]) != (SEVENTH, EIGHTH, NINTH)
            or spec != minigame_spec(10114) or not ui._has_nav_context()):
        return None
    previous = SEVENTH if point == EIGHTH else EIGHTH
    if fix.position is None or math.dist(fix.position, previous[:2]) > .95:
        return None
    goal = point[0] + OFFSET*DZ, point[1] - OFFSET*DX
    target_y = _surface(walk.mesh, goal, spec.id)
    if target_y is None or not abs(target_y-point[2]) <= 1.25:
        return None
    hazards = select_targets(spec.plane, categories=['enemy_fixed', 'enemy_random', 'boss', 'kibo'])
    near = [o.position for o in hazards if math.dist(o.position, goal) < 15.]
    for _ in range(20):
        p = fix.position
        if (time.monotonic() >= melody.deadline or p is None or not fix.local or fix.plane != spec.plane
                or not (fix.similarity >= .68 and fix.inlier >= .42) or fix.camera is None
                or not all(map(math.isfinite, (*p, fix.camera))) or not _quiet(ui) or entry_risk(ui)
                or ui.joystick.is_down or ui.nav_interrupted() or ui.is_world_dead()):
            return None
        height = _surface(walk.mesh, p, spec.id)
        tracked = ui.nav_height_here(p)
        if height is None or (tracked is not None and not abs(height-tracked) <= 1.5):
            return None
        gap = math.dist(p, goal)
        if gap <= .35 and math.dist(p, point[:2]) <= .95 and abs(height-point[2]) <= 1.25:
            return fix
        if (not rock_lane(ui, spec, walk, p, goal)
                or any(math.dist(q, hazard) < 4. for hazard in near for q in (p, *_samples(p, goal, .2)))):
            logger.info(f'T06 pl=10114: rock path unverified from {p} to {goal}')
            return None
        travel = min(1.05, gap - .2)
        if travel < .13 or time.monotonic() >= melody.deadline:
            return None
        aim = goal
        if point == NINTH and gap > 2.:
            # Recentre on the narrow shelf after every short pulse.
            # Aiming directly at the distant plant lets yaw error accumulate.
            ahead = _along(p)[0] + 2.
            aim = EIGHTH[0] + ahead*DX + OFFSET*DZ, EIGHTH[1] + ahead*DZ - OFFSET*DX
            if not rock_lane(ui, spec, walk, p, aim):
                return None
        heading = angle_diff(bearing(p, aim), fix.camera + GotoController.CONE_OFFSET)
        walk_pulse(ui.device, heading, round(1000 * travel / MotionModel.WALK_SPEED))
        fresh = melody._settled(p, travel * 1.45 + .3)
        if (not fresh or math.dist(fresh.position, goal) > gap - .12
                or not rock_lane(ui, spec, walk, p, fresh.position)):
            return None
        fix = fresh
    return None
