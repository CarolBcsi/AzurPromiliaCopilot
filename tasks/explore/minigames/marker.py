"""Verify the completion tick on a specific, unscored exploration tent."""
import math
from dataclasses import dataclass
from functools import lru_cache

import numpy as np

from assets.explore.marker.asset import MG_MARKER_COMPLETE, MG_MARKER_PENDING
from module.base.button import get_button
from tasks.map.keywords import MapPlane
from tasks.map.minimap.radar import MIN_RADAR_RADIUS_PX, RADAR_SPECS, MinimapTargetObservation
from tasks.map.resource.const import MINIMAP_CENTER, MINIMAP_CENTER_OFFSET
from tasks.map.resource.resource import load_map
from tasks.map.route.objects import load_objects


# Rows and columns of the tent (21, 17) with a tick over its right leg, by 817 of them (12-26): the stroke of the tick,
# the dark disc around it, and the leg that is white without one
STROKE = [16, 17, 17, 18, 18], [15, 12, 14, 13, 14]
DISC = [14, 14, 15, 15, 15, 16, 19, 19], [12, 13, 12, 13, 14, 13, 14, 15]
LEG = [14, 14, 14, 14, 15, 15, 15, 16, 16, 16], [10, 11, 12, 13, 11, 12, 13, 11, 12, 13]
# Pictures of the way to a challenge with the tick on its tent that make it a finished one
TICKS_ON_WAY = 2
# Of one she only comes past, and of them two at places so far apart, m: the pictures of one place have the same ground
# behind the tent and are wrong together. And how far a tent shows
TICKS_PASSED = 3
PASSED_APART = 3.
PASSED_METRES = 42.
# How much brighter the tent is than the ground in its gaps: 27 at least in 99 % of 1393 looks on every kind of ground
CLEAR = 25.


@lru_cache(maxsize=1)
def _tent():
    """
    Returns:
        tuple[np.ndarray, np.ndarray]: Pixels of a tent that are white, and gaps that show the ground, with a tick or
            without. The flag gives way to an arrow where the tent stands higher than she does, the lower edge where it
            stands lower, and the right leg to the tick
    """
    faces = np.stack([t.image.min(axis=2) for asset in (MG_MARKER_COMPLETE, MG_MARKER_PENDING)
                      for t in get_button(asset).templates])
    white, gaps = faces.min(axis=0) >= 175, faces.max(axis=0) <= 165
    for part in white, gaps:
        part[:5] = part[17:] = False
    white[12:, 9:] = gaps[12:, 8:] = False
    gaps[:, [0, 16]] = False
    return white, gaps


def _clearness(area):
    """
    How clearly a tent stands at every place of `area` (RGB): its white parts against its gaps.

    The tent is white on any ground, so it is told by its shape. Compared as a picture it was not known on ground of
    another colour than that of the picture: 57 of 115 looks up to 12-26 gave nothing.

    Returns:
        tuple[np.ndarray, np.ndarray]: The least of the three colours (high for white only) of the (21, 17) window at
            every place, and the clearness there
    """
    white, gaps = _tent()
    least = np.lib.stride_tricks.sliding_window_view(area.min(axis=2), (21, 17))
    return least, np.percentile(least[..., white], 20, axis=-1) - np.percentile(least[..., gaps], 80, axis=-1)


def _classify(crop, *, hidden=False):
    """
    Allow two pixels of minimap rounding, never search the rest of the map.

    Args:
        hidden (bool): Another tent may cover the leg of this one

    Returns:
        bool | None: If the tent has a tick, None: not clear
    """
    if crop.shape != (25, 21, 3) or (crop.max(axis=2) < 45).mean() > .20:
        return None
    white, gaps = _tent()
    least, clear = _clearness(crop)
    y, x = np.unravel_index(clear.argmax(), clear.shape)
    if clear[y, x] < CLEAR:
        return None
    ground, tent = np.median(least[y, x][gaps]), np.median(least[y, x][white])
    leg = np.median((least[y, x][LEG[0], LEG[1]] - ground) / (tent - ground))
    if leg >= .8:
        # Neither her arrow nor another icon is over it
        area = np.s_[12:18, 8:16]
        pending = get_button(MG_MARKER_PENDING).templates[0].image.min(axis=2)
        alike = np.corrcoef(least[y, x][area].ravel(), pending[area].ravel())[0, 1]
        return False if alike >= .6 and not hidden else None
    red, green = np.moveaxis(crop[y:y + 21, x:x + 17, :2].astype(int), 2, 0)
    stroke, disc = green[STROKE[0], STROKE[1]], np.median(green[DISC[0], DISC[1]])
    if (leg < .5 and disc <= 150 and np.median(stroke) >= disc + 35 and np.sort(stroke)[1] >= disc + 10
            and (green - red)[STROKE[0], STROKE[1]].mean() >= 6):
        return True
    return None


@lru_cache(maxsize=8)
def _neighbours(spec):
    """
    Returns:
        tuple[bool, bool]: If another tent may cover the leg of this one, and if one stands at the same place
    """
    mp = load_map(spec.plane)
    u, v = mp.world_to_image(*spec.pos[:2])
    # With the tents of challenges that are not in the catalogue. Two rows of 101000 lie at a round (400, 300, 200)
    beside = [mp.world_to_image(x, z) for x, z, y, ident, *_ in load_objects(spec.plane).rows('challenge')
              if ident != spec.wm_id and (x % 100 or z % 100 or y % 100)]
    beside = [(a - u, b - v) for a, b in beside]
    return (any(-9. < a < 16. and -9. < b < 18. for a, b in beside),
            any(max(abs(a), abs(b)) < 4. for a, b in beside))


def completed_marker(image, fix, spec, *, scored=False):
    """True for a checked tent, False for a clear unmarked tent, None without positive evidence.

    Scored (starred) challenges are left out unless `scored`: their tick means all three stars, while the panel counts
    them from one star on. 10104 and 20113 had none after one star, 20113 none after two, 20114 had it with three.
    """
    if ((spec.is_three_star and not scored) or spec.plane not in (100000, 101000)
            or getattr(image, 'shape', ()) != (720, 1280, 3)
            or fix is None or fix.plane != spec.plane or not fix.local or fix.position is None
            or not (fix.similarity >= .68 and fix.inlier >= .42)):
        return None
    mp = load_map(spec.plane)
    u, v = mp.world_to_image(*spec.pos[:2])
    pu, pv = mp.world_to_image(*fix.position[:2])
    dx, dy = u - pu, v - pv
    if not MIN_RADAR_RADIUS_PX <= math.hypot(dx, dy) <= RADAR_SPECS['minigame'][2]:
        return None
    x = round(MINIMAP_CENTER[0] + MINIMAP_CENTER_OFFSET[0] + dx)
    y = round(MINIMAP_CENTER[1] + MINIMAP_CENTER_OFFSET[1] + dy)
    hidden, same = _neighbours(spec)
    return None if same else _classify(image[y - 12:y + 13, x - 10:x + 11], hidden=hidden)


class MarkerConfirmation:
    """Keep one instance per site. Supply fresh, successive world HUD frames."""

    def __init__(self, spec):
        self.spec = spec
        self.previous = None

    def observe(self, image, fix, *, scored=False):
        value = completed_marker(image, fix, self.spec, scored=scored)
        previous = self.previous
        self.previous = (value, tuple(fix.position)) if value is not None else None
        if previous and value is previous[0] and math.dist(previous[1], fix.position) <= .45:
            return value
        return None


@dataclass(eq=False)
class TentObservation(MinimapTargetObservation):
    """
    The tent of a challenge on the way to it. She passes the ring where the minimap shows it (11 to 41 m) on every way
    in, also where nothing around the challenge is walkable: PL10309, finished long ago, was visited nine times from
    12-22 to 12-26, 54 minutes, for want of a place to look from.

    On 80 films (12-19 to 12-27, both servers) 1300 readings said finished and 2000 open, in the air as on foot, and
    none was wrong.
    """
    spec: object = None
    ticked: int = 0
    unticked: int = 0
    # Last picture read: the same one twice is one reading
    image: object = None

    def observe(self, image, minimap_result):
        verdict = super().observe(image, minimap_result)
        if image is not self.image:
            self.image = image
            value = completed_marker(image, minimap_result, self.spec, scored=True)
            self.ticked += value is True
            self.unticked += value is False
        return verdict

    @property
    def finished(self):
        """
        Returns:
            bool: The challenge is done, one with stars has all three and its chests are taken
        """
        return self.ticked >= TICKS_ON_WAY and not self.unticked

    @property
    def open(self):
        """
        Returns:
            bool: The tent stands there without a tick
        """
        return self.unticked >= TICKS_ON_WAY and not self.ticked


class TentsPassed:
    """
    The tents of every challenge she comes past, whatever she is on the way to. The big map draws no tents at any zoom,
    only the minimap does, 11 to 41 m around her: JP 01-01, nine challenges finished by hand were flown to one after
    the other to read that.
    """

    def __init__(self, plane):
        from tasks.explore.minigames.data import minigame_specs

        self.plane = plane
        self.specs = [spec for spec in minigame_specs(plane) if not _neighbours(spec)[1]]
        self.places = np.array([spec.pos[:2] for spec in self.specs], dtype=float).reshape(-1, 2)
        # {playable id: [pictures with a tick, without one, places with a tick]}
        self.seen = {}
        # Of the stop she is at or on the way to
        self.visited = None
        self.image = None

    def observe(self, image, fix):
        """
        Args:
            image (np.ndarray): Every picture the minimap is read from
            fix (MinimapResult):
        """
        if image is self.image or fix is None or fix.position is None or fix.plane != self.plane or not fix.local:
            return
        self.image = image
        for i in np.flatnonzero(np.hypot(*(self.places - fix.position[:2]).T) <= PASSED_METRES):
            value = completed_marker(image, fix, self.specs[i], scored=True)
            if value is None:
                continue
            seen = self.seen.setdefault(self.specs[i].id, [0, 0, []])
            seen[not value] += 1
            if value and all(math.dist(place, fix.position[:2]) >= PASSED_APART for place in seen[2]):
                seen[2].append(tuple(fix.position[:2]))

    def forget(self, playable_id):
        """A round changes what its tent shows"""
        self.seen.pop(playable_id, None)

    def finished(self):
        """
        Returns:
            list[MinigameSpec]: The challenges whose tent had the tick on every picture that was clear, from two places
        """
        return [spec for spec in self.specs if spec.id in self.seen and self._is_finished(*self.seen[spec.id])]

    @staticmethod
    def _is_finished(ticked, unticked, places):
        return ticked >= TICKS_PASSED and not unticked and len(places) >= 2


def tents_settle(ui, record):
    """
    What the tents beside the last ways told goes to the record, at the next way and at the end of a route. Not the tent
    of the stop she is at: a round changes it.
    """
    from alasio.logger import logger

    tents = getattr(ui, '_tents_passed', None)
    for spec in tents.finished() if tents is not None else ():
        tents.forget(spec.id)
        if spec.id == tents.visited:
            continue
        if record.finished_before(spec.to_route_target(), stars=3 if spec.is_three_star else None):
            logger.info(f'小游戏 {spec.id}：路过时小地图里的帐篷带着完成标记，记为已完成，不用再去 / '
                        f'Minigame T{spec.type:02d} pl={spec.id}: its tent had the tick on the way past, done without '
                        f'a visit')


def tents_passed(ui, stop, record, plane):
    """
    At the start of every way of a route, whatever it goes for: settles the tents of the last ones before the plan sends
    her there, and looks on. The tent of the stop she leaves counts from here on, where the tick of a round that was won
    and taken for lost is seen (20245, JP 01-01).
    """
    tents_settle(ui, record)
    plane = MapPlane.find(plane).id
    tents = getattr(ui, '_tents_passed', None)
    if tents is None or tents.plane != plane:
        tents = TentsPassed(plane)
    tents.forget(tents.visited)
    tents.visited = stop.target.ref if stop.target is not None and stop.target.kind == 'minigame' else None
    tents.forget(tents.visited)
    ui._tents_passed = tents
    ui.minimap.passing = tents.observe


def _step_out(ui, spec, here, preferred):
    """
    The point 18 m from the tent to read its tick from: the clearest of 8 bearings, `preferred` when it is clear.

    Live 12-19 09:35:52-36:19 12040 (run 15): the step out went 18 m north into the herd's field (17 fence posts),
    the walk back stuck at the fences and the round started away from its stop. A bearing counts when its straight
    line from `here` keeps 2 m from every fence, post and rail of the challenge and the walk grid finds no water,
    cliff or blocked cell on it.
    """
    props = [spec.object_world_pos(o)[:2] for o in spec.objects_by_spawner(6040750, 6021850, 6040801, 6040810, 6040808)]
    walk = ui.nav_walk(spec.plane) if hasattr(ui, 'nav_walk') else None

    def point(bearing):
        a = math.radians(bearing)
        return spec.pos[0] + 18. * math.sin(a), spec.pos[1] + 18. * math.cos(a)

    def clearance(end):
        dx, dz = end[0] - here[0], end[1] - here[1]
        length = max(math.hypot(dx, dz), .01)
        gaps = []
        for px, pz in props:
            t = max(0., min(1., ((px - here[0]) * dx + (pz - here[1]) * dz) / length ** 2))
            gaps.append(math.hypot(px - here[0] - t * dx, pz - here[1] - t * dz))
        if walk is not None:
            line = walk.line(here, end)
            if getattr(line, 'water', False) or getattr(line, 'steep', False) or getattr(line, 'is_blocked', False):
                return -1.
        return min(gaps, default=math.inf)

    candidates = [preferred + k * 45. for k in (0, 1, -1, 2, -2, 3, -3, 4)]
    scored = [(clearance(point(b)), -i, b) for i, b in enumerate(candidates)]
    clear = [row for row in scored if row[0] >= 2.]
    best = clear[0] if clear else max(scored)
    return (*point(best[2]), None)


def log_marker_tick(ui, spec, when, *, back=False, walk=True):
    """Log the challenge tent's tick: whether the game already counts this challenge as done.

    The 探索度 panel only has region totals; the tick tells a single challenge apart. The radar
    only shows the tent 16.5-50 px from the arrow (11.5-35 m on 新芽山谷, 13.7-41 m on 弗利斯城邦),
    so from the stop beside it the tick is unreadable: step out to 18 m first, and with
    `back` return to where we stood. Logs True / False / None (no clear view).
    """
    from alasio.base.timer import Timer
    from alasio.logger import logger

    def read():
        confirm = MarkerConfirmation(spec)
        for _ in ui.loop(skip_first=False, timeout=Timer(2.5, count=5)):
            image = ui.device.image
            value = confirm.observe(image, ui.minimap.update(image, rotation=False), scored=True)
            if value is not None:
                return value
        return None

    if _neighbours(spec)[1]:
        # 10117, 20100, 20102, 20132, 20133: nothing to walk for
        logger.info(f'T{spec.type:02d} pl={spec.id}: marker not looked at {when}, another tent at the same place')
        return None
    here = ui.minimap.position
    value = None
    if here is not None:
        gap = math.dist(here, spec.pos[:2])
        if 18. <= gap <= 30.:
            value = read()
        elif walk:
            dx, dz = (here[0] - spec.pos[0], here[1] - spec.pos[1]) if gap > .5 else (0., 1.)
            out = _step_out(ui, spec, here, math.degrees(math.atan2(dx, dz)))
            if ui._mg_move_to(spec.plane, out, threshold=2.5, allow_fly=False, timeout=12.):
                value = read()
            if back:
                # Live 12-19 20:48:27 12040: back within 1.5 m left the player 1.2 m off the stop and the precise
                # Guagua approach (0.4 m) refused. Walk back onto the spot the tick was taken from.
                ui._mg_move_to(spec.plane, (*here, None), threshold=.35, allow_fly=False, speed='walk', timeout=15.)
    logger.info(f'T{spec.type:02d} pl={spec.id}: marker done {when}: {value}')
    if value is not None:
        ui._mg_ticked = value
    return value
