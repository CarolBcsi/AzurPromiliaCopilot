"""T24: independently verify both the yellow glyph and the partly hidden mound."""
import math
from dataclasses import replace
from types import SimpleNamespace
from unittest.mock import Mock

import cv2
import numpy as np
import pytest

from assets.explore.mole.asset import MG_MOLE_MOUND, MG_MOLE_QUESTION
from module.base.button import get_button
from tasks.explore.minigames import mole, mole_garden as garden
from tasks.explore.minigames.data import minigame_spec
from tasks.map.world.world import DONE
from tests.explore.test_minigame_mole import _playback

VIEWS = {
    20015: ((478.61, 633.72), 267.3, 17., 3),
    20016: ((129.54, 572.53), 77.2, 87., 5),
}


def _scene(pid):
    spec = minigame_spec(pid)
    holes = [spec.object_world_pos(o) for o in spec.objects_by_spawner(6040770)]
    position, camera, rotation, _ = VIEWS[pid]
    fix = SimpleNamespace(plane=spec.plane, position=position, local=True, camera=camera,
                          similarity=.947, inlier=.58, rotation=rotation)
    return spec, holes, fix


def _place(image, tile, centre, scale):
    x, y = centre
    patch = cv2.resize(tile, None, fx=scale, fy=scale)
    h, w = patch.shape[:2]
    image[y-h//2:y-h//2+h, x-w//2:x-w//2+w] = patch


def _image(pid, offset=0, *, body=True, mark=True):
    # Compose with the checked-in templates only. No account frames.
    a = np.full((720, 1280, 3), (72, 109, 66), np.uint8)
    faces = get_button(MG_MOLE_MOUND).templates
    if body and pid == 20016:
        _place(a, faces[2].image, (688, 440), 1.7)
        a[385:500, 620:676] = (68, 80, 111)  # partial occlusion
    elif body:
        shadow = a.copy()
        _place(a, faces[3].image, (545, 395), 1.41)
        _place(shadow, faces[2].image, (545, 395), 1.21)
        # Reproduce the sunlit central texture and daytime contour.
        luma = cv2.cvtColor(a, cv2.COLOR_RGB2GRAY).astype(np.float32)
        rg = shadow[:, :, 0].astype(np.float32) - shadow[:, :, 1]
        a = np.clip(np.stack((luma + .7 * rg, luma - .3 * rg, luma - .3 * rg), axis=2), 0, 255).astype(np.uint8)
    if mark:
        centre = (723 + offset, 365) if pid == 20016 else (574 + offset, 346)
        _place(a, get_button(MG_MOLE_QUESTION).templates[0].image, centre, 1.4 if pid == 20016 else .95)
    return a


@pytest.mark.parametrize('pid', VIEWS)
@pytest.mark.parametrize('lighting', ['day', 'shade', 'sun'])
def test_measured_view_has_one_visible_hole_under_local_light_changes(pid, lighting):
    spec, holes, fix = _scene(pid)
    image = _image(pid)
    if lighting == 'shade':
        image = cv2.convertScaleAbs(image, alpha=.94)
    if lighting == 'sun':
        image = cv2.convertScaleAbs(image, beta=6)
    point = holes[VIEWS[pid][3]]
    target = garden.garden_target(image, fix, holes, spec)
    assert target == (math.dist(point[:2], fix.position), point)
    if lighting == 'day':
        assert not mole.mole_targets(image)
        assert mole._visible_hole(image, fix, holes, spec) == target


@pytest.mark.parametrize('pid', VIEWS)
@pytest.mark.parametrize('bad', [
    'jp', 'other', 'stale', 'extra', 'wrong_plane', 'no_fix', 'global', 'weak', 'yaw', 'nan', 'heading',
    'position', 'body_only', 'question_only', 'grass', 'grey_glyph', 'sand_texture', 'shift', 'flat', 'crop',
])
def test_one_mark_or_a_plausible_map_bearing_is_never_sufficient(pid, bad, monkeypatch):
    spec, holes, fix = _scene(pid)
    image = _image(pid, 19 if bad == 'shift' else 0, body=bad != 'question_only', mark=bad != 'body_only')
    if bad == 'jp':
        monkeypatch.setattr(garden, 'game_lang', lambda: 'jp')
    if bad == 'other':
        spec = minigame_spec(12055)
    if bad == 'stale':
        spec = replace(spec, objects=spec.objects[:-1])
    if bad == 'extra':
        holes.append(holes[-1])
    if bad == 'wrong_plane':
        fix.plane = 100000
    if bad == 'no_fix':
        fix.position = None
    if bad == 'global':
        fix.local = False
    if bad == 'weak':
        fix.inlier = .3
    if bad == 'yaw':
        fix.camera = 48.7
    if bad == 'nan':
        fix.camera = math.nan
    if bad == 'heading':
        fix.camera = None
    if bad == 'position':
        fix.position = (fix.position[0] + 1., fix.position[1])
    if bad == 'grass':
        image[393:480, 505:760] = (56, 144, 82)
    if bad == 'grey_glyph':
        image[318:380] = cv2.cvtColor(image[318:380], cv2.COLOR_RGB2GRAY)[:, :, None]
    if bad == 'sand_texture':
        image[318:380] = (176, 140, 66)
        _place(image, get_button(MG_MOLE_QUESTION).templates[-1].image, (571, 319), .9)
    if bad == 'flat':
        image[:] = (254, 195, 55)
    if bad == 'crop':
        image = image[:-1]
    assert garden.garden_target(image, fix, holes, spec) is None


@pytest.mark.parametrize('pid', VIEWS)
@pytest.mark.parametrize('case', [
    'live', 'single', 'frozen', 'clock_only', 'compression', 'late', 'plate', 'special', 'enemy',
    'lock', 'flying', 'mount', 'combat', 'missing_counter', 'wrong_facing', 'missing_glyph',
])
def test_only_fresh_safe_pairs_reach_the_existing_distance_and_facing_checks(monkeypatch, pid, case):
    detect = mole._visible_hole
    ui, _, _, _ = _playback(monkeypatch, [])
    monkeypatch.setattr(mole, '_visible_hole', detect)
    spec, holes, fix = _scene(pid)
    first, second = _image(pid), _image(pid, 4)
    if case in ('clock_only', 'frozen', 'compression'):
        second = first.copy()
        if case == 'clock_only':
            second[36:75, 564:717] = 241
        if case == 'compression':
            second = cv2.convertScaleAbs(second, beta=2)
    if case == 'missing_glyph':
        second = _image(pid, mark=False)
    if case == 'wrong_facing':
        fix.rotation = 173.
    ui.minimap.update = lambda *a, **k: fix
    now = SimpleNamespace(stamp=0.)
    monkeypatch.setattr(mole, 'time', SimpleNamespace(monotonic=lambda: now.stamp))
    monkeypatch.setattr(mole, 'enemy_bars', lambda image: [object()] if image is second and case == 'enemy' else [])
    ui.field_kibo_plates = lambda: [object()] if ui.device.image is second and case == 'plate' else []
    ui.field_special_kibo = lambda: 'special' if ui.device.image is second and case == 'special' else None
    ui.is_field_locked_on = lambda: ui.device.image is second and case == 'lock'
    ui.is_flying = lambda: ui.device.image is second and case == 'flying'
    ui.is_mounted = lambda: ui.device.image is second and case == 'mount'
    ui.is_field_combat = lambda: ui.device.image is second and case == 'combat'
    monkeypatch.setattr('tasks.explore.minigames.mole_sand.review_sand_view', Mock(return_value=False))
    goal = int(spec.parsed_params()['tier3'])
    monkeypatch.setattr(mole.OCR_MOLE_GOAL, 'ocr_single_line',
                        lambda im: (0, 0, 0) if im is second and case == 'missing_counter' else (0, goal, goal))

    def frames(**kw):
        ui.score = 0
        ui.device.image = first
        yield None
        if case != 'single':
            now.stamp = 2.2 if case == 'late' else 1.1
            ui.device.image = second
            yield None

    ui.loop = frames
    assert mole._play(ui, spec, holes) != DONE
    if case == 'live' and pid == 20016:
        ui.field_attack.assert_called_once_with(taps=1)
    else:
        ui.field_attack.assert_not_called()
    if (case == 'live' and pid == 20015) or case == 'wrong_facing':
        mole.walk_pulse.assert_called_once()
    else:
        mole.walk_pulse.assert_not_called()
    ui.device.click.assert_not_called()
