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
        assert ui._mg_camp_pursuit.hold(ui, shelf.enemy_bars(ui.device.image)) is False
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


@pytest.mark.parametrize('bad', [
    None, 'no_distance', 'duplicated_frame', 'one', 'weak_action', 'second_row', 'wrong_action', 'wrong_position',
    'other_distance', 'wrong_pin', 'changed_pin', 'weak_pin', 'heading', 'camera', 'missing', 'lower', 'obstacle',
    'ambiguous', 'wild', 'special', 'enemy', 'lock', 'combat', 'hurt', 'drift', 'expired', 'quiet_after',
    'unconfirmed_clear', 'missing_identity',
])
def test_10194_investigate_only_the_unique_upper_row_once(monkeypatch, bad):
    from tasks.explore.minigames.runner import OCR_MG_INTERACT

    ui = _session(monkeypatch, 'quiet')
    ui.fix.position = shelf.INVESTIGATION
    ui.fix.camera = 263.1
    ui.fix.rotation = 141.
    ui.is_field_locked_on = lambda: bad == 'lock' and ui.i == 1
    ui.is_combo = lambda: bad == 'combat' and ui.i == 1
    ui.hp_ratio = lambda: .75 if bad == 'hurt' else 1.
    if bad == 'lower':
        ui.nav_height_here = lambda _: 139.63
    if bad == 'heading':
        ui.fix.rotation = 275.
    if bad == 'camera':
        ui.fix.camera = 83.
    if bad == 'missing':
        ui.fix.rotation = None
    if bad == 'wild':
        ui.field_kibo_plates = lambda: [object()] if ui.i else []
    if bad == 'special':
        ui.field_special_kibo = lambda: ('shiny',) if ui.i else None
    if bad == 'ambiguous':
        objects = {'challenge': [(248.8, -314.6, 275.8, 1200239, 6040000)],
                   'other': [(247.6, -313.7, 275.9, 10, 123)]}
        monkeypatch.setattr(shelf, 'load_objects', lambda _: SimpleNamespace(objects=objects))
    if bad == 'obstacle':
        monkeypatch.setattr(load_walk(100000), 'line', lambda *a: SimpleNamespace(water=.4))
    if bad == 'unconfirmed_clear':
        monkeypatch.setattr(shelf, '_objective', lambda *a: (1, {0}) if ui.clicks else (0, set()))
    if bad in ('missing_identity', 'enemy'):
        monkeypatch.setattr(shelf, 'enemy_bars', lambda _: [NEAR] if ui.i >= (1 if bad == 'enemy' else 2) else [])
        monkeypatch.setattr(shelf.OCR_SHELF_GUARD, 'detect_and_ocr', lambda _: [])
        ui.is_combo = lambda: ui.i >= 2
        ui.is_field_locked_on = lambda: ui.i >= 2

    def frames(**kw):
        for ui.i in range(1 if bad == 'one' else 5 if bad in ('quiet_after', 'missing_identity',
                                                                 'unconfirmed_clear') else 2):
            ui.clock += 4. if bad == 'expired' else .55
            ui.device.image[120:280, 240:420] = 45 if bad == 'duplicated_frame' else ui.i * 50
            if ui.i and bad == 'drift':
                ui.fix.position = (248.1, -313.7)
            yield None

    def rows(_):
        action = _row('调查详情' if bad == 'wrong_action' else '调查',
                      (808, 340 if bad == 'wrong_position' else 364))
        action.score = .8 if bad == 'weak_action' else .99
        if bad == 'no_distance' or (bad == 'changed_pin' and ui.i):
            return [action]
        pin = _row('113m' if bad == 'other_distance' else '109m', (954, 432 if bad == 'wrong_pin' else 535))
        pin.score = .8 if bad == 'weak_pin' else .99
        return [action, pin, _row('对话')] if bad == 'second_row' else [action, pin]

    ui.loop = frames
    monkeypatch.setattr(OCR_MG_INTERACT, 'detect_and_ocr', rows)
    assert altar._child(ui, CHILD, 0, GOALS) in (FAILED, SKIP)
    clicked = bad in (None, 'no_distance', 'quiet_after', 'unconfirmed_clear', 'missing_identity')
    assert ui.clicks == (['调查'] if clicked else [])
    assert not ui.moves and not ui.chest_count
    ui.field_fight.assert_not_called()
    ui._mg_claim_all_rewards.assert_not_called()


@pytest.mark.parametrize('bad', [None, 'one_guard', 'unknown', 'no_progress', 'one_clear', 'wild_after'])
def test_10194_investigation_still_needs_two_guard_and_two_repair_observations(monkeypatch, bad):
    from tasks.explore.minigames.runner import OCR_MG_INTERACT

    ui = _session(monkeypatch, 'quiet')
    ui.fix.position, ui.fix.rotation = shelf.INVESTIGATION, 141.
    ui.is_combo = ui.is_field_locked_on = lambda: 2 <= ui.i <= 3
    ui.field_kibo_plates = lambda: [object()] if bad == 'wild_after' and ui.i == 2 else []

    def frames(**kw):
        for ui.i in range(5 if bad == 'one_clear' else 6):
            ui.clock += .55
            ui.device.image[120:280, 240:420] = ui.i * 45
            ui.fix.camera = 263.1 if ui.i < 2 else bearing(ui.fix.position, shelf.GUARDS['厄卒']) + 3.
            yield None

    def bars(_):
        return [NEAR] if ui.i == 2 or (ui.i == 3 and bad != 'one_guard') else []

    def objectives(_):
        done = ui.i >= 4 and bad != 'no_progress'
        return [_row(title + f'{int(done and j == 0)}/1', (128, 260 + j * 26)) for j, title in enumerate(GOALS)]

    action = _row('调查', (808, 364))
    action.score = .99
    ui.loop = frames
    monkeypatch.setattr(altar.OCR_ALTAR_GOALS, 'detect_and_ocr', objectives)
    monkeypatch.setattr(OCR_MG_INTERACT, 'detect_and_ocr', lambda _: [action])
    monkeypatch.setattr(shelf, 'enemy_bars', bars)
    if bad == 'unknown':
        monkeypatch.setattr(shelf.OCR_SHELF_GUARD, 'detect_and_ocr', lambda _: [])
    result = altar._child(ui, CHILD, 0, GOALS)
    assert result == {None: DONE, 'wild_after': SKIP}.get(bad, FAILED)
    assert ui.clicks == ['调查']
    assert ui.field_fight.call_count == int(bad in (None, 'no_progress', 'one_clear'))
    assert not ui.moves and not ui.chest_count
    ui._mg_claim_all_rewards.assert_not_called()
