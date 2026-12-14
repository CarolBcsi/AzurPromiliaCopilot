"""Verify an enlarged, top-clipped tent before looking towards the first wind chime."""
import math
import time

import cv2
import numpy as np

from assets.base.popup.asset import GET_REWARD
from assets.explore.totem_entry.asset import MG_MEADOW_TENT
from module.base.button import get_button
from module.base.lang import game_lang
from tasks.explore.minigames.data import minigame_spec
from tasks.explore.minigames.wind_contact import _fresh, _quiet, entry_risk
from tasks.map.resource.resource import angle_diff


def _ink(rgb):
    r, g, b = cv2.split(rgb)
    red = (r > 141) & (cv2.subtract(r, g) > 47) & (cv2.subtract(r, b) > 44)
    return red.astype(np.uint8), (rgb.min(axis=2) > 180).astype(np.uint8)


def high_badge(image):
    """Match the visible fabric, the curved white base and its central cutout."""
    if getattr(image, 'shape', None) != (720, 1280, 3) or image.dtype != np.uint8:
        return None
    glyph = get_button(MG_MEADOW_TENT).templates[0].image
    if glyph.shape != (58, 57, 3):
        return None
    # 00:54:51: when the sprite was behind the camera the tent reached
    # the top edge. Its lower 40 template rows remained entirely visible.
    tile = cv2.resize(glyph, (102, 104))[32:]
    region = image[:130, 360:920]
    scores = cv2.matchTemplate(cv2.cvtColor(region, cv2.COLOR_RGB2GRAY),
                               cv2.cvtColor(tile, cv2.COLOR_RGB2GRAY), cv2.TM_CCOEFF_NORMED)
    peaks = (scores >= .87) & (scores == cv2.dilate(scores, np.ones((13, 17), np.uint8)))
    if peaks.sum() != 1:
        return None
    u, v = cv2.minMaxLoc(scores)[3]
    patch = region[v:v+72, u:u+102]
    x, y = 360 + u + 51, v + 72
    if not (430 <= x <= 850 and 85 <= y <= 115):
        return None
    for ink, reference, threshold in zip(_ink(patch), _ink(tile), (.74, .85)):
        if not cv2.matchTemplate(ink, reference, cv2.TM_CCOEFF_NORMED)[0, 0] >= threshold:
            return None
    red, white = _ink(image[:y+49, x-64:x+65])
    base = white[y:]
    if (red[:20].sum() < 500 or red[y:].sum() > 25
            or not 750 <= base[:10].sum() <= 1160 or not 1010 <= base[10:22].sum() <= 1390
            or not 550 <= base[22:34].sum() <= 835 or not 160 <= base[34:46].sum() <= 330
            or base[22:32, 61:68].sum() > 25 or base[21:32, 49:57].sum() < 72 or base[21:32, 73:81].sum() < 72):
        return None
    return x, y


def high_pair(ui, spec, start, previous, fix, image, badge, now):
    """Only permit the existing melody preparation. It must re-read after turning."""
    from tasks.explore.minigames.wind_chime import flowers
    from tasks.explore.minigames.wind_melody import _columns, _lane, _surface

    if (not previous or spec.id not in (10114, 20215, 20219) or game_lang() != 'cn'
            or spec.type != 6 or spec != minigame_spec(spec.id) or spec.pos != start
            or [spec.object_world_pos(o) for o in spec.objects_by_spawner(6021220)] != [start]
            or ui._has_nav_context() is not True or ui.device.image is not image or not _quiet(ui)
            or ui.appear(GET_REWARD) or ui.is_world_dead() or ui.nav_interrupted()
            or ui.joystick.is_down or not .98 <= ui.hp_ratio() <= 1. or entry_risk(ui)):
        return False
    stamp, prior, point, sample = previous
    if (not 0. < now - stamp <= 2. or not badge or math.dist(badge, point) > 5.
            or _fresh(image, sample) is None or _columns(image)):
        return False
    path = flowers(spec)
    walk = ui.nav_walk(spec.plane)
    mesh = getattr(walk, 'mesh', None)
    if not path or mesh is None or mesh.tags is None or mesh.vertex_y is None:
        return False
    for frame in (prior, fix):
        p = frame.position
        if (not frame.local or frame.plane != spec.plane or p is None or frame.camera is None
                or not all(map(math.isfinite, (*p, frame.camera)))
                or not (frame.similarity >= .85 and frame.inlier >= .60)
                or not .75 <= math.dist(p, start[:2]) <= 2.5):
            return False
        ground = _surface(mesh, p, spec.id)
        tracked = ui.nav_height_here(p)
        if (ground is None or tracked is None or not abs(ground-tracked) <= 1.
                or not abs(ground-start[2]) <= 1.25 or not _lane(ui, spec, walk, p, path[0][:2])):
            return False
    return (math.dist(prior.position, fix.position) <= .2 and abs(angle_diff(prior.camera, fix.camera)) <= 5.
            and time.monotonic()-now <= 1.25 and image is ui.device.image)
