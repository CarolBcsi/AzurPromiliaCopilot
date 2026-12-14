"""PL10105: cross the western seed before folding the leaves at the eastern stack."""
import math

from alasio.logger import logger

from assets.base.popup.asset import POPUP_CONFIRM
from module.base.lang import game_lang
from tasks.explore.minigames.cage_route import _samples
from tasks.explore.minigames.data import minigame_spec
from tasks.map.route.navmesh import WATER_TAG

ENTRY = (157.966, -469.259, 134.474)
WEST = (156.486, -475.399, 134.274)
BASE = (161.336, -475.379, 135.364)
STACK = (BASE, (*BASE[:2], 138.116), (*BASE[:2], 140.286))
FAR = ((179.716, -459.839, 133.101), (171.506, -458.119, 134.431),
       (171.506, -458.119, 132.5), (171.506, -458.119, 130.862))
LOW = (172.136, -478.159, 127.899)


def late_low_seed(ui, spec, seeds, deferred, target, height, budget):
    """Reconcile a delayed landing on the isolated low seed. This never sends an input."""
    from tasks.explore.minigames.chick import _score
    from tasks.explore.minigames.chick_first_flight import FIRST, _clear, _fresh

    if (game_lang() != 'cn' or spec != minigame_spec(10105) or height != FIRST[2] or len(seeds) != 18
            or target != (168.556, -474.499, 134.274) or deferred != {(181.478, -483.498), LOW[:2]}
            or getattr(ui, '_mg_chick_course', None) != spec.id or not ui._has_nav_context()):
        return False
    layout = [spec.object_world_pos(o) for o in spec.objects_by_tag('zz') if o.spawner == 6021410]
    if (sorted(layout) != sorted([FIRST, *seeds]) or LOW not in seeds
            or any(math.dist(LOW[:2], p[:2]) < 4.8 for p in seeds if p != LOW)):
        return False
    # 05:03:36: after a step toward the high western seed, the
    # counter advanced to 2/19 only 0.22m from the previous point.
    # The next target was still 5.29m away. The intervening airtime
    # cannot identify the height, but the only seed here is at 127.899m.
    previous = None
    for _ in ui.loop(skip_first=False, timeout=3.5):
        image = ui.device.image
        if budget.reached() or ui.joystick.is_down or not _clear(ui, image):
            return False
        fix = ui.minimap.update(image, rotation=False)
        p = fix.position
        if (not fix.local or fix.plane != spec.plane or p is None or not math.dist(p, LOW[:2]) <= .55
                or not (fix.similarity >= .89 and fix.inlier >= .56)
                or fix.camera is None or not 210. <= fix.camera <= 235. or ui.nav_gate_at(spec.plane, p)
                or _score(ui, 19) != 2 or ui.device.image is not image or budget.reached()):
            return False
        if previous is not None and math.dist(previous[0], p) <= .2 and _fresh(previous[1], image):
            logger.info(f'T05 pl=10105: 2/19 on the low landing at {p}, west seed still pending')
            return True
        previous = p, image
    return False


def _passage(ui, spec, a, b):
    from tasks.explore.minigames.chick import _can_cut_corner

    if not ui.nav_flight_clear_of_gates(spec.plane, a, b) or not _can_cut_corner(spec, a, b):
        return False
    mesh = getattr(ui.nav_walk(spec.plane), 'mesh', None)
    if mesh is None or mesh.tags is None or mesh.vertex_y is None:
        return False
    # The 185m navmesh is the terrain *above* the cave. Never use
    # that layer to set a height. The measured route runs under it.
    for p in (a, *_samples(a, b, .35)):
        if ui.nav_gate_at(spec.plane, p):
            return False
        overhead = False
        for t in mesh.candidates(p):
            if not mesh.contains(t, p):
                continue
            y = mesh.height(t, p)
            if not math.isfinite(y) or 131.5 <= y <= 142.:
                return False
            if mesh.tags[t] != WATER_TAG and 183. <= y <= 187.:
                overhead = True
        if not overhead:
            return False
    return True


def ledge_target(ui, spec, fix, seeds, height, last_column, flying, dest):
    """Offer a destination only. The caller still verifies every pickup on two fresh HUD readings."""
    from tasks.explore.minigames.chick import _active

    if (spec.id != 10105 or spec.plane != 100000 or spec.type != 5 or game_lang() != 'cn'
            or spec != minigame_spec(10105) or not flying or len(seeds) not in (7, 8)
            or not fix.local or fix.plane != spec.plane or fix.position is None or fix.camera is None
            or not (fix.similarity >= .88 and fix.inlier >= .58 and 207. <= fix.camera <= 237.)
            or not all(map(math.isfinite, fix.position)) or ui.appear(POPUP_CONFIRM)
            or not _active(ui) or not ui._has_nav_context()):
        return dest
    layout = [spec.object_world_pos(o) for o in spec.objects_by_tag('zz') if o.spawner == 6021410]
    if len(layout) != 19 or len(set(layout)) != 19 or not {ENTRY, WEST, *STACK, *FAR}.issubset(layout):
        return dest
    p = fix.position
    if len(seeds) == 8:
        # Five approaches at 11/19 stopped at (159.09–159.16, -469.75…-469.64).
        # Rock 15826 peaks at 130.64m on the westbound line. After a
        # fold at the stack it drops from 132.98m to 128.15m under
        # the 134.27m seed. Walking back on that slope missed all five times.
        if (height != ENTRY[2] or last_column != ENTRY[:2] or dest not in (BASE, WEST)
                or sorted(seeds) != sorted((WEST, *STACK, *FAR))
                or math.dist(p, (159.13, -469.70)) > .45
                or not _passage(ui, spec, p, WEST[:2]) or not _passage(ui, spec, WEST[:2], BASE[:2])):
            return dest
        logger.info(f'T05 pl=10105: approach the west seed first from {p} at 11/19')
        return WEST
    # The west pickup, not merely a horizontal crossing, must be the last
    # confirmed one. Keep the 12/19 east-first lift on its original path.
    if (height != WEST[2] or last_column != WEST[:2] or sorted(seeds) != sorted((*STACK, *FAR))
            or math.dist(p, WEST[:2]) > .9 or not _passage(ui, spec, p, BASE[:2])):
        return dest
    logger.info(f'T05 pl=10105: west seed verified at 12/19, return to stack from {p}')
    return BASE


def return_to_last_stack(ui, spec, fix, remaining, previous, height):
    """The single eastern pickup puts the last stack back within reach on the lower level."""
    from tasks.explore.minigames.chick import _active

    # 21:35:48: hovering over the stack at 15/19 did not collect
    # anything. Moving east then produced 16/19 at (177.95,-459.35).
    # Recheck the return on the new level only after a real pickup.
    if (game_lang() != 'cn' or spec != minigame_spec(10105)
            or previous != FAR[0] or height != FAR[0][2]
            or sorted(remaining) != sorted(FAR[1:]) or fix.plane != spec.plane or not fix.local
            or fix.position is None or not all(map(math.isfinite, fix.position))
            or not math.dist(fix.position, FAR[0][:2]) <= 2. or not (fix.similarity >= .88 and fix.inlier >= .58)
            or fix.camera is None or not math.isfinite(fix.camera) or not ui._has_nav_context()
            or ui.appear(POPUP_CONFIRM) or not _active(ui)):
        return False
    return _passage(ui, spec, fix.position, FAR[1][:2])
