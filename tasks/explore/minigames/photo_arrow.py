"""Recheck the yellow player arrow at PL10149 after the short facing correction."""
import math
from collections import Counter
from copy import copy
from functools import lru_cache
from weakref import ref

import cv2
import numpy as np
from alasio.base.timer import Timer

from assets.base.popup.asset import POPUP_CONFIRM
from module.base.lang import game_lang
from tasks.combat.enemy import enemy_bars
from tasks.explore.minigames.cage_route import _samples
from tasks.explore.minigames.camps import _close_plate, _protected
from tasks.explore.minigames.data import minigame_spec
from tasks.map.resource.resource import angle_diff, bearing
from tasks.map.route.navmesh import WATER_TAG


def _yellow(image):
    red, green, blue = cv2.split(image.astype(np.float32))
    gold = np.maximum(0., red - blue - 60.) * (red > 210)
    warm = np.maximum(0., red - green) * (red > 192) * (red - blue > 35)
    return np.stack((gold, warm))


@lru_cache(maxsize=1)
def _profiles(source):
    """Reuse the tracker's own rotations. Cache only the normalized sprite channels."""
    fields = np.stack([_yellow(rgb) * mask for rgb, mask in source().arrow_templates], axis=1).reshape(2, 360, -1)
    return fields / np.maximum(np.linalg.norm(fields, axis=2, keepdims=True), 1e-6)


def _arrow(tracker, image):
    """Fit the two colour profiles independently, without using the expected bearing in the search."""
    if (getattr(image, 'shape', None) != (720, 1280, 3) or tracker.ARROW_CENTER != (132, 113)
            or tracker.ARROW_SIZE != 25 or tracker.ARROW_SEARCH != 2 or tracker.map is None):
        return None
    x, y = tracker.ARROW_CENTER
    fields = _yellow(image[y-14:y+15, x-14:x+15])
    if not 30 <= np.count_nonzero(fields[0]) <= 70:
        return None
    views = np.lib.stride_tricks.sliding_window_view(fields, (25, 25), axis=(1, 2)).reshape(2, 25, -1)
    views = views / np.maximum(np.linalg.norm(views, axis=2, keepdims=True), 1e-6)
    # The 5 x 5 offset search has the same extent as update_rotation.
    # Check all directions, including possible matches facing away.
    profiles = _profiles(ref(tracker))
    scores = np.einsum('ijk,ilk->ijl', views, profiles)
    first, second = (np.unravel_index(channel.argmax(), channel.shape) for channel in scores)
    if first[0] != second[0] or abs(angle_diff(float(first[1]), float(second[1]))) > 8.:
        return None
    combined = scores.mean(axis=0)
    offset, angle = np.unravel_index(combined.argmax(), combined.shape)
    if offset != first[0] or min(scores[:, offset, angle]) < .66:
        return None
    peak = float(combined[offset, angle])
    degrees = (np.arange(360) - int(angle) + 180) % 360 - 180
    best = combined.max(axis=0)
    if (peak < .73 or peak - best[abs(degrees) > 45].max() < .06
            or peak - best[abs(degrees) > 15].max() < .04):
        return None
    weights = np.maximum(0., best - (peak - .03))
    mean = float(np.average(degrees, weights=weights))
    if np.average((degrees - mean) ** 2, weights=weights) > 25.:
        return None
    return tracker.map.screen_to_bearing((float(angle) + mean) % 360.)


def _disk(mesh, centre, height):
    """Prove a .7 m disk lies inside one continuous dry surface, including between sampled rays."""
    radius = .7
    triangles = mesh.candidates(centre, radius=radius)
    if not triangles or len(triangles) > 2 or not any(mesh.contains(t, centre) for t in triangles):
        return False
    edges = Counter()
    for triangle in triangles:
        if mesh.tags[triangle] == WATER_TAG:
            return False
        vertices = mesh.triangles[triangle]
        for i in range(3):
            edges[tuple(sorted((vertices[i], vertices[(i+1) % 3])))] += 1
        # The maximum change in a plane's height on a disk equals
        # the length of its horizontal gradient times the radius.
        level = mesh.height(triangle, centre)
        gradient = math.hypot(mesh.height(triangle, (centre[0] + 1., centre[1])) - level,
                              mesh.height(triangle, (centre[0], centre[1] + 1.)) - level)
        if not abs(level - height) + gradient * radius < 1.:
            return False
    if len(triangles) == 2 and list(edges.values()).count(2) != 1:
        return False
    for (a, b), count in edges.items():
        if count == 2:
            continue
        start, end = mesh.vertices[a], mesh.vertices[b]
        edge = end - start
        t = np.clip(np.dot(centre - start, edge) / max(np.dot(edge, edge), 1e-9), 0., 1.)
        if math.dist(centre, start + t * edge) < radius:
            return False
    return True


def _connected(ui, mesh, origin, here, height):
    from tasks.explore.minigames.photo import _only_layer

    walk = ui.nav_walk(100000)
    if not walk or walk.mesh is not mesh or not ui.nav_flight_clear_of_gates(100000, origin, here):
        return False
    line = walk.line(origin, here)
    if line.water or line.steep or line.is_blocked or not _disk(mesh, here, height):
        return False
    return all(not ui.nav_gate_at(100000, p) and _only_layer(mesh, p, height)
               for p in (origin, *_samples(origin, here, .1)))


def _pose(ui, mesh, previous, current, height, heading, limit):
    if (not current or not current.local or current.plane != 100000 or current.position is None
            or current.camera is None or not (current.similarity >= .9 and current.inlier >= .5)
            or not all(map(math.isfinite, (*current.position, current.camera)))
            or math.dist(previous.position, current.position) > limit
            or abs(angle_diff(heading, current.camera)) > 5.
            or not _connected(ui, mesh, previous.position, current.position, height)):
        return None
    image = ui.device.image
    if (getattr(image, 'shape', None) != (720, 1280, 3)
            or not ui.is_in_main() or ui.is_field_combat() or ui.is_combo() or ui.is_auto_fighting()
            or ui.appear(POPUP_CONFIRM) or ui.is_mounted() or ui.is_flying() or enemy_bars(image)
            or not ui.is_hp_bar() or not .45 < ui.hp_ratio() <= 1. or _protected(ui) or _close_plate(image)):
        return None
    rotation = _arrow(ui.minimap, image)
    if (rotation is None or not math.isfinite(rotation) or abs(angle_diff(heading, rotation)) > 6.
            or abs(angle_diff(previous.rotation, rotation)) < 12.
            or (current.rotation is not None and not abs(angle_diff(rotation, current.rotation)) <= 5.)):
        return None
    return rotation


def confirm_facing(ui, spec, mesh, launch_height, previous, turned, heading):
    """Return a new corroborated fix after the 80 ms pulse, or None without any movement."""
    if (game_lang() != 'cn' or spec.id != 10149 or spec != minigame_spec(10149) or spec.plane != 100000
            or spec.forbid_fly or not previous or not previous.local or previous.plane != spec.plane
            or previous.position is None or previous.rotation is None or previous.camera is None
            or not (previous.similarity >= .9 and previous.inlier >= .5)
            or not all(map(math.isfinite, (*previous.position, previous.rotation, previous.camera, heading)))
            or not 214.9 <= launch_height <= 215.2 or math.dist(previous.position, (620.06, -257.29)) > .4
            or abs(angle_diff(bearing(previous.position, spec.pos), heading)) > 1.
            or abs(angle_diff(heading, previous.camera)) > 5. or abs(angle_diff(heading, previous.rotation)) <= 6.
            or not turned or turned.rotation is not None or mesh is None or mesh.tags is None or mesh.vertex_y is None
            or not _disk(mesh, previous.position, launch_height)):
        return None
    first = _pose(ui, mesh, previous, turned, launch_height, heading, .5)
    if first is None:
        return None
    before = ui.device.image[120:540:8, 240:1060:8].copy()
    for _ in ui.loop(skip_first=False, timeout=Timer(2., count=2)):
        current = ui.minimap.update(ui.device.image, rotation=True)
        second = _pose(ui, mesh, previous, current, launch_height, heading, .55)
        if (second is None or abs(angle_diff(first, second)) > 3.
                or math.dist(turned.position, current.position) > .12
                or abs(angle_diff(turned.camera, current.camera)) > 3.):
            return None
        sample = ui.device.image[120:540:8, 240:1060:8]
        if np.count_nonzero(cv2.absdiff(before, sample).max(axis=2) > 20) < 8:
            continue
        verified = copy(current)
        verified.rotation = second
        return verified
    return None
