"""Follow the light sprite in the world view when there is no timed challenge header."""
import math
import time

import cv2
import numpy as np
from alasio.base.timer import Timer
from alasio.logger import logger

from module.base.lang import game_lang
from tasks.chest.indicator import chest_indicators, indicator_position
from tasks.explore.minigames.cage_route import _samples
from tasks.explore.minigames.data import minigame_spec
from tasks.explore.minigames.wind_contact import _fresh, _quiet, entry_risk
from tasks.map.control.joystick import walk_pulse
from tasks.map.control.waypoint import GotoController, MotionModel
from tasks.map.resource.resource import angle_diff, bearing
from tasks.map.route.navmesh import WATER_TAG
from tasks.map.route.target import select_targets

SITES = (10114, 20215, 20219)


def _columns(image):
    """Blue light above a flower. Reject broad sky and the shorter blue crystals at PL20219."""
    if getattr(image, 'shape', None) != (720, 1280, 3):
        return []
    r, g, b = cv2.split(image[55:450, 235:1045].astype(np.int16))
    bright = (b >= 162) & (b - r >= 58) & (b - g >= 25) & (g - r >= 6)
    contrast = b[:, 25:-25] - np.maximum(b[:, :-50], b[:, 50:]) >= 39
    core = (bright[:, 25:-25] & contrast).astype(np.uint8)
    votes = cv2.boxFilter(core, cv2.CV_32F, (3, 72), normalize=False, borderType=cv2.BORDER_CONSTANT)
    _, _, stats, _ = cv2.connectedComponentsWithStats((votes >= 147).astype(np.uint8))
    found = []
    for x, y, w, h, area in stats[1:].tolist():
        if not (1 <= w <= 24 and h >= 50 and h >= 4 * w and area >= 100):
            continue
        x, y = x + w // 2 + 260, y + h + 82
        # The first flower at PL20215 had small moving yellow-green lights
        # beside its beam for two frames. Later the blue column alone remains.
        cr, cg, cb = cv2.split(image[y-67:y+70, x-62:x+62].astype(np.int16))
        leaves = (cg - cr > 25) & (cg - cb >= -12) & (cg >= 95)
        if np.count_nonzero(leaves) < 280:
            continue
        sparks = (cr > 160) & (cg > 213) & (cb < 178) & (cg - cb >= 65) & (cg - cr >= 5)
        yellow = (cr >= 196) & (cg >= 210) & (cb < 198) & (cg - cb >= 39) & (cr - cb >= 36)
        found.append((x, y, np.count_nonzero(sparks) >= 20 and np.count_nonzero(yellow) >= 16))
    return found


def _screen_x(fix, point):
    angle = angle_diff(bearing(fix.position, point), fix.camera + GotoController.CONE_OFFSET)
    if abs(angle) > 40.:
        return None
    # PL20215: first flower 5.53 m away, 23 degrees off centre, column at x=795.
    theta, gap = math.radians(angle), math.dist(fix.position, point[:2])
    return 640. + 675. * gap * math.sin(theta) / (5.25 + gap * math.cos(theta))


def _surface(mesh, p, site):
    triangles = [t for t in mesh.candidates(p) if mesh.contains(t, p)]
    if not triangles:
        if site == 10114:
            from tasks.explore.minigames.wind_path import rock_surface

            return rock_surface(mesh, p, site)
        return None
    levels = [float(mesh.height(t, p)) for t in triangles]
    if not all(map(math.isfinite, levels)) or max(levels) - min(levels) > .75:
        return None
    if any(mesh.tags[t] == WATER_TAG for t in triangles):
        # The player and first flower at PL20219 are both on the same shallow shelf.
        if site != 20219 or not all(222.5 <= y <= 224. for y in levels):
            return None
    return levels[0]


def _lane(ui, spec, walk, a, b):
    line = walk.line(a, b)
    if (line.is_blocked or line.steep or (line.water and spec.id != 20219)
            or not ui.nav_flight_clear_of_gates(spec.plane, a, b)):
        return False
    last = None
    for p in (a, *_samples(a, b, .35)):
        y = _surface(walk.mesh, p, spec.id)
        if y is None or (last is not None and abs(y - last) > .45) or ui.nav_gate_at(spec.plane, p):
            return False
        last = y
    return True


def _rows(image):
    from tasks.explore.minigames.runner import OCR_MG_INTERACT

    return [r for r in OCR_MG_INTERACT.detect_and_ocr(image)
            if 750 <= r.center[0] <= 940 and 286 <= r.center[1] <= 442]


class Melody:
    """CN guide 6902 asks the player to walk through the sprite's stops in order."""

    def __init__(self, ui, spec, walk, path):
        self.ui, self.spec, self.walk, self.path = ui, spec, walk, path
        self.last = None
        self.health = 0.
        self.deadline = time.monotonic() + 24.
        self.origin = None
        self.clicked = None

    def _has_badge(self, image):
        from tasks.explore.minigames.wind_chime import _sprite_badge

        return _sprite_badge(image)

    def _camera(self, image, fix):
        return fix

    def _frame(self):
        ui = self.ui
        if (time.monotonic() >= self.deadline or not _quiet(ui) or ui.joystick.is_down
                or ui.is_world_dead() or ui.nav_interrupted()):
            return None
        hp = ui.hp_ratio()
        if not .45 < hp <= 1. or hp < self.health:
            return None
        self.health = hp
        image = ui.device.image
        fix = ui.minimap.update(image, rotation=False)
        p = fix.position
        if (not fix.local or fix.plane != self.spec.plane or p is None or not all(map(math.isfinite, p))
                or not (fix.similarity >= .68 and fix.inlier >= .42)
                or ui.nav_gate_at(self.spec.plane, p) or entry_risk(ui)):
            return None
        floor = _surface(self.walk.mesh, p, self.spec.id)
        tracked = ui.nav_height_here(p)
        if floor is None or (tracked is not None and not abs(floor - tracked) <= 1.5):
            return None
        fix = self._camera(image, fix)
        if fix is None or fix.camera is None or not math.isfinite(fix.camera):
            return False
        view = _fresh(image, self.last)
        if view is None:
            return False
        self.last = view
        return fix

    def _settled(self, anchor, radius, *, face=None):
        prior = None
        turns = 0
        last_error = None
        for _ in self.ui.loop(skip_first=False, timeout=Timer(15. if face else 5., count=3)):
            fix = self._frame()
            if fix is None:
                return None
            if fix is False:
                continue
            if math.dist(fix.position, anchor) > radius:
                return None
            if (not prior or math.dist(prior.position, fix.position) > .22
                    or abs(angle_diff(prior.camera, fix.camera)) > 8.):
                prior = fix
                continue
            if face is None:
                return fix
            # On J all three initial views pointed 127-160 degrees away
            # from the first flower. Turn before the sprite leaves the sign.
            error = angle_diff(bearing(fix.position, face), fix.camera + GotoController.CONE_OFFSET)
            if abs(error) <= 27.:
                return fix
            if turns >= 4 or (last_error is not None and abs(error) >= last_error - 5.):
                return None
            aim = error
            if (self.spec.id == 10114 and self.origin is None and face == self.path[0] and turns == 1
                    and math.dist(fix.position, self.spec.pos[:2]) <= .55 and -46. <= error <= -38.):
                # At 03:34:48 centring the plant at 312° put the yellow road under
                # the lock icon. Keep the plant to the left, then require the same
                # quiet HUD and measured 27° field of view on two new frames.
                aim += 18.
            self.ui.joystick.camera_turn(max(-82., min(82., .78 * aim)))
            turns += 1
            last_error, prior = abs(error), None
        return None

    def investigate(self, origin):
        """Re-read the exact row after the pan. Never click the stale pre-turn rectangle."""
        first = self.path[0]
        if not self._settled(origin, .45, face=first):
            return False
        previous = None
        for _ in self.ui.loop(skip_first=False, timeout=Timer(5., count=3)):
            fix = self._frame()
            if fix is None:
                return False
            if fix is False:
                continue
            image = self.ui.device.image
            if (math.dist(fix.position, origin) > .45 or math.dist(fix.position, self.spec.pos[:2]) > 2.5
                    or _screen_x(fix, first) is None or _columns(image)):
                return False
            rows = _rows(image)
            if image is not self.ui.device.image or time.monotonic() >= self.deadline:
                return False
            if not rows or not self._has_badge(image):
                previous = None
                continue
            if (len(rows) != 1 or rows[0].ocr_text != '调查' or not rows[0].score >= .9
                    or not math.dist(rows[0].center, (809, 364)) <= 12.):
                return False
            if (previous and math.dist(previous[0].position, fix.position) <= .25
                    and abs(angle_diff(previous[0].camera, fix.camera)) <= 8.
                    and math.dist(previous[1], rows[0].center) <= 6.):
                self.origin = fix.position
                self.clicked = time.monotonic()
                logger.info(f'T06 pl={self.spec.id}: 调查 facing the first flower at {first[:2]}')
                self.ui.device.click(rows[0].button)
                return True
            previous = fix, rows[0].center
        return False

    def _lit(self, anchor, index):
        from tasks.explore.minigames.wind_dusk import dusk_flower, follows
        from tasks.explore.minigames.wind_notes import (
            between_leaves, hidden_bloom, paired_notes, played_and_next, rose_together,
        )

        flower = self.path[index]
        previous = sounded = None
        began = time.monotonic()
        late = None
        shadow = None
        rising = None
        for _ in self.ui.loop(skip_first=False, timeout=Timer(10., count=3)):
            earlier, rising = rising, None
            shade, shadow = shadow, None
            observed = time.monotonic()
            fix = self._frame()
            if fix is None:
                return None
            if fix is False:
                continue
            late = None
            if math.dist(fix.position, anchor) > .45:
                return None
            image = self.ui.device.image
            x = _screen_x(fix, flower)
            if x is None or self._has_badge(image):
                previous = sounded = None
                continue
            columns = _columns(image)
            if not columns and not index and self.spec.id == 20219 and previous and game_lang() == 'cn':
                from tasks.explore.minigames.wind_shore import fading_first

                if 0. < observed - previous[2] <= 1.6:
                    fading = fading_first(image, fix, x, previous)
                    if fading:
                        columns = [fading]
            # At 12:25:42 the sprite was already showing flower 2. At 12:25:48
            # the player touched flower 1 and purple notes rose over it. The
            # demonstration was long gone by the time the camera faced flower 2.
            if (not columns and self.spec.id == 10114 and index > 0
                    and math.dist(fix.position, self.path[index - 1][:2]) <= .95
                    and 4.5 <= math.dist(fix.position, flower[:2]) <= 10.5):
                previous = None
                if (game_lang() == 'cn' and index in (1, 2) and self.spec == minigame_spec(10114)
                        and fix.similarity >= .9 and fix.inlier >= .55):
                    pair = paired_notes(image, x, index)
                    if pair:
                        if _rows(image) or time.monotonic() >= self.deadline or image is not self.ui.device.image:
                            return None
                        if (earlier and .16 <= observed-earlier[0] <= 1.35
                                and math.dist(earlier[1].position, fix.position) <= .2
                                and abs(angle_diff(earlier[1].camera, fix.camera)) <= 4.
                                and rose_together(earlier[2], pair)):
                            logger.info(f'T06 pl=10114: rising pair at flower {index}, next plant at {pair.next_plant}')
                            return fix
                        rising = observed, fix, pair
                result = played_and_next(image, x)
                if (not result and index == 1 and 335. <= fix.camera <= 342.
                        and math.dist(fix.position, (5.08, 717.26)) <= .28):
                    result = hidden_bloom(image, x)
                if not result:
                    result = between_leaves(image, x)
                if not result:
                    sounded = None
                    if index == 2:
                        dim = dusk_flower(self.spec, fix, image, x)
                        if dim:
                            if _rows(image) or time.monotonic() >= self.deadline:
                                return None
                            if follows(shade, observed, fix, dim):
                                logger.info(f'T06 pl=10114: confirmed dim third beam at {dim[:2]}')
                                return fix
                            shadow = observed, fix, dim
                    continue
                if _rows(image):
                    return None
                if (sounded and math.dist(fix.position, sounded[0].position) <= .2
                        and abs(angle_diff(fix.camera, sounded[0].camera)) <= 6.
                        and (not result.occluded or .15 <= observed - sounded[2] <= 1.65)
                        and result.follows(sounded[1])):
                    logger.info(f'T06 pl=10114: notes at flower {index}, next plant at {result.next_plant}')
                    return fix
                sounded = fix, result, observed
                continue
            sounded = None
            if len(columns) != 1 or abs(columns[0][0] - x) > 92.:
                previous = None
                continue
            if _rows(image):
                return None
            beam = columns[0]
            if (previous and math.dist(previous[0].position, fix.position) <= .25
                    and abs(angle_diff(previous[0].camera, fix.camera)) <= 14.
                    and math.dist(previous[1][:2], beam[:2]) <= 20.
                    and (index or previous[1][2] or beam[2])):
                return fix
            # PL10114 13:35:26. The first lit frame arrived just as the
            # observation ended. Only this beam can get one more check.
            if (not previous and index and self.spec.id == 10114 and game_lang() == 'cn'
                    and observed - began >= 8. and beam[2] and abs(beam[0] - x) <= 48.
                    and math.dist(fix.position, self.path[index - 1][:2]) <= .95
                    and 4.5 <= math.dist(fix.position, flower[:2]) <= 10.5):
                u, v = beam[:2]
                late = observed, fix, beam, image[v-67:v+70, u-62:u+62].copy()
            previous = fix, beam, observed
        if late is not None:
            return self._confirm_late_beam(anchor, index, *late)
        return None

    def _confirm_late_beam(self, anchor, index, observed, previous, beam, patch):
        """Stay at the last flower. Re-encoding a frozen beam or changing only the background is insufficient."""
        until = min(self.deadline, observed + 2.)
        left = until - time.monotonic()
        if left <= 0.:
            return None
        for _ in self.ui.loop(skip_first=False, timeout=Timer(left)):
            fix = self._frame()
            if fix is None or time.monotonic() >= until:
                return None
            if fix is False:
                continue
            image = self.ui.device.image
            flower = self.path[index]
            x = _screen_x(fix, flower)
            if (x is None or self._has_badge(image) or math.dist(fix.position, anchor) > .45
                    or math.dist(fix.position, previous.position) > .2
                    or abs(angle_diff(previous.camera, fix.camera)) > 6.
                    or math.dist(fix.position, self.path[index - 1][:2]) > .95
                    or not 4.5 <= math.dist(fix.position, flower[:2]) <= 10.5):
                return None
            columns = _columns(image)
            if (len(columns) != 1 or abs(columns[0][0] - x) > 48.
                    or math.dist(beam[:2], columns[0][:2]) > 20.):
                return None
            u, v = beam[:2]
            changed = cv2.absdiff(image[v-67:v+70, u-62:u+62], patch).max(axis=2)
            if np.count_nonzero(changed > 24) < 32:
                continue
            if _rows(image) or time.monotonic() >= until:
                return None
            logger.info(f'T06 pl=10114: confirmed late light at flower {index + 1}')
            return fix
        return None

    def _approach(self, fix, point):
        """One lit stop only. Do not infer the next one from crossing a line."""
        ui, spec, walk = self.ui, self.spec, self.walk
        if spec.id == 10114 and point in self.path[7:9]:
            from tasks.explore.minigames.wind_path import approach_rock

            return approach_rock(self, fix, point)
        floor = _surface(walk.mesh, point[:2], spec.id)
        if floor is None or not abs(floor - point[2]) <= 1.25:
            return None
        for _ in range(20):
            p = fix.position
            gap = math.dist(p, point[:2])
            if gap <= .95:
                return fix
            if not _lane(ui, spec, walk, p, point[:2]) or time.monotonic() >= self.deadline:
                return None
            travel = min(1.6, gap - .45)
            if (spec.id == 10114 and game_lang() == 'cn' and point in self.path[1:7] and 5. <= gap <= 10.5
                    and spec == minigame_spec(10114) and fix.similarity >= .9 and fix.inlier >= .6):
                from tasks.explore.minigames.wind_dusk import long_step

                if long_step(ui, spec, walk, p, point[:2]):
                    travel = 2.8
                if time.monotonic() >= self.deadline:
                    return None
            heading = angle_diff(bearing(p, point), fix.camera + GotoController.CONE_OFFSET)
            walk_pulse(ui.device, heading, round(1000 * travel / MotionModel.WALK_SPEED))
            fresh = self._settled(p, travel * 1.45 + .3)
            if (not fresh or math.dist(fresh.position, point[:2]) > gap - .12
                    or not _lane(ui, spec, walk, p, fresh.position)):
                return None
            fix = fresh
            ui.nav_height_track(fix.position)
        return None

    def _chest(self, anchor):
        """The 22 m chest at PL20219 was already present before investigation."""
        from tasks.explore.minigames.wind_chime import _reward

        chest, = self.spec.objects_by_spawner(50030)
        target = self.spec.object_world_pos(chest)
        if not self._settled(anchor, .45, face=target):
            return False
        previous = None
        for _ in self.ui.loop(skip_first=False, timeout=Timer(7., count=3)):
            fix = self._frame()
            if fix is None:
                return False
            if fix is False:
                continue
            if math.dist(fix.position, anchor) > .45:
                return False
            icons = chest_indicators(self.ui)
            if len(icons) != 1 or icons[0].side:
                previous = None
                continue
            pos = indicator_position(icons[0], fix.position, fix.camera + GotoController.CONE_OFFSET)
            if not pos or math.dist(pos, target[:2]) > 1.5:
                return False
            if previous and math.dist(previous, pos) <= .65:
                if self._approach(fix, target) is None:
                    return False
                return _reward(self.ui, self.spec)
            previous = pos
        return False

    def follow(self):
        if self.clicked is None or time.monotonic() - self.clicked > 3.:
            return False
        self.deadline = self.clicked + 300.
        self.clicked = None
        anchor = self.origin
        for index, flower in enumerate(self.path):
            if index and not self._settled(anchor, .45, face=flower):
                return False
            fix = self._lit(anchor, index)
            if not fix and index:
                # The stops are the flc objects in idx order (lit stops 1-2 at 02:24-02:25 matched it).
                # At 03:05:23 the camera reached flower 2 after its short beam had already gone,
                # leaving a small blue glint on the plant. Once a stop was touched, the order
                # itself is the answer. Only a quiet, steady view at the last stop may continue.
                fix = self._settled(anchor, .45, face=flower)
                if fix and _rows(self.ui.device.image):
                    fix = None
                if fix:
                    logger.info(f'T06 pl={self.spec.id}: no beam seen at flower {index + 1}, '
                                f'following the board order from {anchor}')
            if not fix:
                logger.info(f'T06 pl={self.spec.id}: no verified light at flower {index + 1}')
                return False
            # On PL20215 the first flower is only 0.34 m from wild group 6245.
            targets = select_targets(self.spec.plane, categories=['enemy_fixed', 'enemy_random', 'boss', 'kibo'])
            if any(math.dist(o.position, flower[:2]) < 4. for o in targets):
                logger.info(f'T06 pl={self.spec.id}: wild spawn at flower {index + 1}')
                return False
            arrived = self._approach(fix, flower)
            if not arrived:
                return False
            anchor = arrived.position
            logger.info(f'T06 pl={self.spec.id}: reached lit flower {index + 1}/{len(self.path)} at {anchor}')
        return self._chest(anchor)


def prepare(ui, spec, start, origin, path):
    """The sprite, flowers, melody and chest must all belong to this board."""
    if spec.id == 20219 and game_lang() == 'cn':
        from tasks.explore.minigames.wind_shore import prepare_shore

        return prepare_shore(ui, spec, start, origin, path)
    if spec.id == 10191 and game_lang() == 'cn':
        from tasks.explore.minigames.wind_ledge import prepare_ledge

        return prepare_ledge(ui, spec, start, origin, path)
    if (game_lang() != 'cn' or spec.id not in SITES or spec != minigame_spec(spec.id)
            or spec.pos != start or not path or len(spec.objects_by_spawner(50030)) != 1
            or [spec.object_world_pos(o) for o in spec.objects_by_tag('flc')] != path
            or [spec.object_world_pos(o) for o in spec.objects_by_tag('qikbo')] != [start]):
        return None
    walk = ui.nav_walk(spec.plane)
    mesh = getattr(walk, 'mesh', None)
    if mesh is None or mesh.vertex_y is None or mesh.tags is None:
        return None
    y = _surface(mesh, origin, spec.id)
    if y is None or not abs(y - start[2]) <= 1.25 or not _lane(ui, spec, walk, origin, path[0][:2]):
        return None
    melody = Melody(ui, spec, walk, path)
    return melody if melody.investigate(origin) else None
