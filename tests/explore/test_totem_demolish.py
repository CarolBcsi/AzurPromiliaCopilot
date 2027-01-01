"""T16: the tower of an earlier round comes down when three stars are open and none of its chests is left."""
from types import SimpleNamespace
from unittest.mock import MagicMock

import numpy as np
import pytest

from assets.base.popup.asset import POPUP_CONFIRM
from module.config.config_file import ConfigFile
from tasks.explore.minigames import marker
from tasks.explore.minigames import totem_demolish as dem
from tasks.explore.minigames.data import minigame_spec
from tasks.explore.minigames.runner import OCR_MG_DIALOG, OCR_MG_INTERACT
from tasks.map.route.record import RouteRecord


def _record(tmp_path, pid, status='done', **rewards):
    record = RouteRecord(ConfigFile('t', 'route', folder=str(tmp_path)))
    entry = {'status': status, 'time': 1, 'until': None, 'fails': 0}
    if rewards:
        entry['rewards'] = rewards
    record.entries[minigame_spec(pid).to_route_target().key] = entry
    return record


@pytest.fixture
def site(tmp_path, monkeypatch):
    """10224 with a tower of an earlier round and the place round it"""
    spec = minigame_spec(10224)
    ui = MagicMock()
    ui._active_route_record, ui.folder = _record(tmp_path, 10224, status='failed'), tmp_path
    ui._mg_ticked = None
    # What stands there, what the tent shows and how often the chests were opened
    ui.tower, ui.closed, ui.tick, ui.collected = True, [], False, 0

    def collect(*args, **kwargs):
        ui.collected += 1
        ui.closed = ui.closed and [c for c in ui.closed if c == 'stuck']

    def demolish(*args):
        ui.tower = False
        return True

    ui._t16_start.side_effect = lambda *a: not ui.tower
    monkeypatch.setattr(dem, 'standing_tower', lambda _: (ui.tower, False))
    monkeypatch.setattr(dem, 'closed_chests', lambda *a: ui.closed)
    monkeypatch.setattr(dem, 'collect_result', collect)
    monkeypatch.setattr(dem, 'demolish', demolish)
    monkeypatch.setattr(marker, 'log_marker_tick', lambda *a, **k: ui.tick)
    return ui, spec


def clear(ui, spec):
    return dem.clear_tower(ui, spec, (0., 0., 0.))


def test_a_tower_that_stands_does_not_close_the_challenge_for_good(site):
    # 10224 and 10219, every visit from 12-15 to 12-25: "tower stays, no finished round with opened chests on record".
    # A player who built it by hand has no record at all
    ui, spec = site
    assert clear(ui, spec) and not ui.tower
    # Its chests are walked to once, their row does not show from everywhere (10223, 4 m off)
    assert ui.collected == 1
    ui.tower = True
    assert clear(ui, spec) and ui.collected == 1


def test_closed_chests_are_opened_before_the_tower_goes(site):
    ui, spec = site
    dem.mark_chests_checked(ui, spec)
    ui.closed = ['chest']
    assert clear(ui, spec) and ui.collected == 1


@pytest.mark.parametrize('case', ['stuck', 'no_look', 'ticked', 'no_tick', 'gold', 'gold_round', 'no_places'])
def test_a_tower_stays(site, monkeypatch, case):
    ui, spec = site
    if case in ('stuck', 'no_look'):
        # A chest that did not open, and no steady look at the place
        ui.closed = ['stuck'] if case == 'stuck' else None
    elif case in ('ticked', 'no_tick'):
        ui.tick = True if case == 'ticked' else None
    elif case == 'gold':
        ui._active_route_record = _record(ui.folder, 10224, gold=True)
    elif case == 'gold_round':
        dem.remember_stack(ui, spec, 11, opened=3)
    else:
        # The story one has no chests in the data
        spec = minigame_spec(62071)
    assert not clear(ui, spec) and ui.tower


@pytest.mark.parametrize('pictures, goes', [((0, 2), True), ((0, 1), False), ((1, 5), False), ((3, 0), False)])
def test_the_tent_seen_on_the_way_here_is_enough(site, pictures, goes):
    # 10223 12-27 14:30:09: the look from beside the tower gave nothing, so it stayed. 6 s later the tent read open
    ui, spec = site
    ui.tick = None
    ui._minimap_target_obs = way = marker.TentObservation(target_key=spec.to_route_target().key, spec=spec)
    way.ticked, way.unticked = pictures
    assert clear(ui, spec) is goes and ui.tower is not goes
    # Not the tent of the stop before
    ui.tower, way.target_key = True, 'minigame:1'
    assert not clear(ui, spec)


def test_a_new_round_has_new_chests(tmp_path):
    ui = SimpleNamespace(_active_route_record=_record(tmp_path, 10224))
    spec = minigame_spec(10224)
    dem.mark_chests_checked(ui, spec)
    dem.remember_stack(ui, spec, 8)
    assert not dem.chests_checked(ui, spec)
    # Opened when it ended
    dem.remember_stack(ui, spec, 7, opened=1)
    assert dem.chests_checked(ui, spec)
    assert dem._stack_file(ui._active_route_record).load()['best'] == {'10224': 8}


def test_a_round_begins_with_the_offset_of_the_last_one(tmp_path):
    """JP 01-01 15:50: +.32 found at the seventh throw, 8 of the 10 after it stacked. Gold takes 14 of 17"""
    from tasks.explore.minigames.totem import LeadSearch

    ui = SimpleNamespace(_active_route_record=_record(tmp_path, 10223))
    spec = minigame_spec(10223)
    assert dem.known_offset(ui, spec) == 0. == dem.known_offset(SimpleNamespace(), spec)
    lead = LeadSearch(dem.known_offset(ui, spec))
    used = []
    for text in ('00000',) * 8 + ('00001', '00002', '00003', '00004', '00005', '00006', '00007', '00007'):
        used.append(lead.offset)
        lead.observe(text)
    assert used[6:] == [.32] * 10 and lead.best() == .32
    dem.remember_offset(ui, spec, lead.best())
    dem.remember_stack(ui, spec, 8)
    assert dem.known_offset(ui, spec) == .32 == dem.known_offset(ui, minigame_spec(10224))
    # Searched around it if it is no good any more, and kept as long as nothing better is found
    lead = LeadSearch(.32)
    lead.observe('00000')
    assert lead.offset == pytest.approx(.4) and lead.best() is None
    dem.remember_offset(ui, spec, None)
    assert dem.known_offset(ui, spec) == .32


def _row(text, y=364):
    return SimpleNamespace(ocr_text=text, center=(808, y), score=1., button=text)


@pytest.mark.parametrize('case', ['ok', 'chest', 'chests', 'single', 'unknown_dialog', 'titled_dialog', 'jp_dialog',
                                  'stays'])
def test_demolish_taps_the_sole_row_twice_read_and_needs_the_build_row_back(monkeypatch, case):
    ui = MagicMock()
    ui.device.image = np.zeros((720, 1280, 3), np.uint8)
    ui.is_in_main.return_value = True
    ui.is_field_combat.return_value = False
    titles = {'titled_dialog': '拆除祖赞卡之梯', 'jp_dialog': 'ソザンカのはしごを撤去'}
    state = SimpleNamespace(dialog=case == 'unknown_dialog' or case in titles)
    ui.appear.side_effect = lambda button, **kw: button == POPUP_CONFIRM and state.dialog and ui.device.click.called
    ui.appear_then_click.side_effect = lambda *a, **kw: setattr(state, 'dialog', False) or True
    ui.loop.side_effect = lambda **kw: iter(range(1 if case == 'single' else 5))
    monkeypatch.setattr(dem, '_entry', lambda *a: (None, None))

    def rows(_):
        if not ui.device.click.called:
            chest = {'chest': '宝箱', 'chests': '2宝箱'}.get(case)
            return [_row(dem.DEMOLISH)] + ([_row(chest, 412)] if chest else [])
        return [_row(dem.DEMOLISH if case == 'stays' else dem.BUILD)]

    monkeypatch.setattr(OCR_MG_INTERACT, 'detect_and_ocr', rows)
    title = titles.get(case, '重置进度')
    monkeypatch.setattr(OCR_MG_DIALOG, 'detect_and_ocr', lambda _: [SimpleNamespace(ocr_text=title, center=(640, 250))])
    assert dem.demolish(ui, minigame_spec(10224)) is (case == 'ok' or case in titles)
    if case in ('chest', 'chests', 'single'):
        ui.device.click.assert_not_called()
    else:
        ui.device.click.assert_called_once_with(dem.DEMOLISH)
    if case == 'unknown_dialog':
        ui.appear_then_click.assert_not_called()
        ui.device.key_back.assert_called_once()
    if case in titles:
        ui.appear_then_click.assert_called_once_with(POPUP_CONFIRM, interval=2.)


@pytest.mark.parametrize('cleared', [True, False])
def test_stack_solver_starts_only_at_a_free_pedestal(monkeypatch, cleared):
    from tasks.explore.minigames import totem
    from tasks.explore.minigames.runner import WorldMinigames
    from tasks.map.world.world import FAILED

    ui = MagicMock()
    ui._t16_start.return_value = False
    monkeypatch.setattr(dem, 'clear_tower', lambda *a: cleared)
    look = MagicMock(return_value=None)
    monkeypatch.setattr(totem, 'inspect_totem', look)
    assert WorldMinigames.solve_t16_zuzanka_stack(ui, minigame_spec(10224)) == FAILED
    assert look.called == cleared


@pytest.mark.parametrize('after, down', [([], True), ([dem.DEMOLISH], False)])
def test_a_tower_is_down_with_no_row_where_she_stands(monkeypatch, after, down):
    """JP 01-01 15:47, 10223: it came down behind her back, and the 15 s for the build row ran out"""
    ui = MagicMock()
    ui.is_in_main.return_value, ui.is_field_combat.return_value = True, False
    ui.appear.return_value = False
    ui.loop.side_effect = lambda **kw: iter(range(30))
    monkeypatch.setattr(OCR_MG_INTERACT, 'detect_and_ocr', lambda _: [
        _row(text) for text in (after if ui.device.click.called else [dem.DEMOLISH])])
    assert dem.demolish(ui, minigame_spec(10223)) is down
    ui.device.click.assert_called_once_with(dem.DEMOLISH)
