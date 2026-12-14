"""PL10194: a bright parent heading, a minimap XY or an unnamed bar cannot identify a guard."""
from dataclasses import replace
from types import SimpleNamespace
from unittest.mock import Mock

import numpy as np
import pytest

from tasks.combat.enemy import EnemyBar
from tasks.explore.minigames import altar, altar_shelf as shelf
from tasks.explore.minigames.data import minigame_spec
from tasks.explore.minigames.solvers_extra import child_playable_spec
from tasks.map.resource.resource import bearing
from tasks.map.route.walk import load_walk
from tasks.map.world.world import DONE, FAILED, SKIP
from tests.explore.test_minigame_altar import _row, _ui

PARENT = minigame_spec(10194)
CHILD = child_playable_spec(PARENT, 10216)
GOALS = altar.repair_goals(PARENT)
HERE = (250., -314.)
NEAR = EnemyBar(590, 270, 100, 6)


def _session(monkeypatch, case, *, name='厄卒', before=0):
    ui = _ui(CHILD)
    ui.device.image = np.full((720, 1280, 3), 75, np.uint8)
    ui.device.screenshot_interval_set = Mock()
    ui._mg_camp_pursuit = None
    ui.control_release = Mock()
    ui.nav_walk = lambda plane: load_walk(plane)
    ui.nav_gate_at = lambda *a: case == 'gate'
    ui.nav_flight_clear_of_gates = lambda *a: case != 'wall'
    ui.nav_height_here = lambda p: None if case == 'unknown' else 139.42 if case == 'lower' else 275.87
    ui.is_hp_bar = lambda: True
    ui.hp_ratio = lambda: .2 if case == 'low_hp' else 1.
    ui.is_flying = ui.is_mounted = lambda: case == 'mount'
    ui.is_auto_fighting = lambda: False
    ui.is_combo = lambda: ui.i < 2 and case not in ('quiet', 'bar_only')
    ui.is_field_locked_on = lambda: case != 'no_lock'
    ui.field_special_kibo = lambda: ('shiny',) if case == 'special' and ui.i else None
    ui.field_kibo_plates = lambda: [object()] if case == 'wild' or (case == 'late_plate' and ui.i == 1) else []
    ui.match_white = lambda *a, **k: case == 'bright'
    ui.appear = lambda a, **kw: (a == shelf.MG_SUBMAP_CHALLENGE_CHECK and case != 'bright') or (
        a == shelf.POPUP_CONFIRM and case == 'dialog') or (a == shelf.MG_STRONGHOLD_TREASURE and case == 'nest')
    ui.i = 0
    ui.clock = 0.
    ui.fix = SimpleNamespace(plane=100000, position=HERE, similarity=.93, inlier=.82, local=True,
                             camera=bearing(HERE, shelf.GUARDS[name]) + 3.)
    ui.minimap.update = lambda *a, **kw: ui.fix
    ui.in_action = False

    def frames(**kw):
        for ui.i in range(1 if case == 'single' else 4):
            ui.clock += .6
            ui.device.image[120:280, 240:420] = 15 if case == 'frozen' else ui.i * 55
            if case == 'drift' and ui.i:
                ui.fix.position = (250.5, -314.)
            if case == 'lost':
                ui.fix.local = False
            if case == 'wrong_plane':
                ui.fix.plane = 101000
            if case == 'weak':
                ui.fix.inlier = .3
            if case == 'wrong_angle':
                ui.fix.camera = 290.
            if case == 'at_parent':
                ui.fix.position = (274.09, -317.95)
            if case == 'missing_camera':
                ui.fix.camera = None
            yield None

    def objectives(_):
        completed = case in ('success', 'bright') and ui.i >= 2
        rows = [_row(title + f'{int(completed if not j else before == 2)}/1', (128, 260 + j * 26))
                for j, title in enumerate(GOALS)]
        if case == 'aggregate':
            return [_row('修复石柱0/3')]
        if case == 'combined':
            return [rows[0], _row('完成列序石柱修复石柱0/2')]
        if case == 'misplaced':
            rows[1].center = (128, 313)
        if case == 'regressed':
            rows[2].ocr_text = GOALS[2] + '1/1'
        return rows

    def bars(_):
        if ui.i >= 2 or case in ('quiet', 'combo_only'):
            return []
        if case == 'multiple':
            return [NEAR, EnemyBar(700, 300, 75, 4)]
        if case == 'far':
            return [NEAR._replace(h=2)]
        if case == 'overhead':
            return [NEAR._replace(y=58)]
        return [NEAR]

    def label(_):
        if case == 'no_name' or (case == 'late_name' and ui.in_action):
            return []
        value = {'special_name': 'Lv.65星彩谜狼', 'ordinary': 'Lv.65白狼', 'unknown_name': 'Lv.65',
                 'other_guard': 'Lv.65谜狼', 'missing_level': name}.get(case, 'Lv.65' + name)
        row = _row(value, (481, 256) if case == 'wrong_label' else (628, 256))
        row.score = .8 if case == 'low_name' else .99
        return [row] * (2 if case == 'two_names' else 1)

    def fight(**kw):
        assert kw == {'provoke': False, 'timeout': 7., 'shiny_action': 'abort'}
        ui.in_action = True
        if case == 'late_wild':
            ui.field_kibo_plates = lambda: [object()]
        assert ui._mg_camp_pursuit.hold(ui, bars(None)) is False
        return 'avoid' if case == 'avoid' else 'win'

    ui.loop = frames
    ui.field_fight.side_effect = fight
    monkeypatch.setattr(altar, 'game_lang', lambda: 'cn')
    monkeypatch.setattr(shelf, 'game_lang', lambda: 'cn')
    monkeypatch.setattr(shelf, 'time', SimpleNamespace(monotonic=lambda: ui.clock))
    monkeypatch.setattr(shelf, 'enemy_bars', bars)
    monkeypatch.setattr(shelf, 'boss_hp_ratio', lambda _: .5 if case == 'boss' else None)
    monkeypatch.setattr(shelf, 'boss_active_layer_ratio', lambda _: None)
    monkeypatch.setattr(shelf, '_close_plate', lambda _: case == 'close_plate')
    monkeypatch.setattr(altar.OCR_ALTAR_GOALS, 'detect_and_ocr', objectives)
    monkeypatch.setattr(shelf.OCR_SHELF_GUARD, 'detect_and_ocr', label)
    return ui


@pytest.mark.parametrize('bad', [
    'one', 'single', 'frozen', 'lost', 'wrong_plane', 'lower', 'unknown', 'weak', 'low_hp', 'gate', 'wall',
    'quiet', 'combo_only', 'bar_only', 'no_lock', 'nearby', 'wild', 'late_plate', 'special', 'close_plate',
    'at_parent', 'multiple', 'far', 'overhead', 'boss', 'mount', 'dialog', 'nest', 'aggregate', 'combined',
    'misplaced', 'regressed', 'wrong_angle', 'missing_camera', 'drift', 'wrong_label', 'two_names', 'low_name',
    'no_name', 'special_name', 'ordinary', 'unknown_name', 'other_guard', 'missing_level',
])
def test_10216_unidentified_views_never_search_or_fight(monkeypatch, bad):
    ui = _session(monkeypatch, bad)
    if bad == 'one':
        monkeypatch.setattr(shelf.OCR_SHELF_GUARD, 'detect_and_ocr', lambda _: [])
    if bad == 'nearby':
        ui._mg_camp_pursuit = object()
    assert altar._child(ui, CHILD, 0, GOALS) in (FAILED, SKIP)
    ui.field_fight.assert_not_called()
    ui._mg_claim_all_rewards.assert_not_called()
    assert not ui.moves and not ui.clicks


@pytest.mark.parametrize('name', ['厄卒', '谜狼'])
@pytest.mark.parametrize('case,expected', [
    ('success', DONE), ('bright', DONE), ('quiet_after_win', FAILED), ('late_wild', SKIP),
    ('late_name', FAILED), ('avoid', SKIP),
])
def test_10216_short_passive_contact_still_requires_the_guard_objective(monkeypatch, name, case, expected):
    ui = _session(monkeypatch, case, name=name)
    assert altar._child(ui, CHILD, 0, GOALS) == expected
    ui.field_fight.assert_called_once_with(provoke=False, timeout=7., shiny_action='abort')
    if case in ('late_name', 'late_wild'):
        ui.control_release.assert_called_once()
        ui.device.screenshot_interval_set.assert_called_once()
    assert ui._mg_camp_pursuit is None
    assert not ui.clicks and not ui.moves and not ui.chest_count


@pytest.mark.parametrize('bad', ['other', 'missing', 'changed', 'ambiguous', 'jp', None])
def test_10216_requires_exact_child_and_both_rotary_identities_on_resume(monkeypatch, bad):
    ui = _session(monkeypatch, 'success', before=2)
    child = CHILD
    if bad == 'other':
        child = child_playable_spec(PARENT, 10217)
    elif bad == 'missing':
        child = replace(CHILD, objects=CHILD.objects[:-1])
    elif bad == 'changed':
        child = replace(CHILD, plane=101000)
    elif bad == 'jp':
        monkeypatch.setattr(shelf, 'game_lang', lambda: 'jp')
    result = shelf.shelf_guard(ui, child, 1 if bad == 'ambiguous' else 2, GOALS)
    assert result == (DONE if bad is None else FAILED)
    assert ui.field_fight.call_count == int(bad is None)
