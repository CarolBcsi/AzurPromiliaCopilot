"""Plates inside a running T03 / T29 challenge: its own enemies, other kibo, or nothing readable."""
import itertools
from types import SimpleNamespace
from unittest.mock import Mock

import numpy as np
import pytest

from tasks.explore.minigames import camps, challenge_plates, runner
from tasks.explore.minigames.camp_labels import Label, plate_part
from tasks.explore.minigames.challenge_plates import (
    CLEAR, PAUSE, STOP, TAG_DX, TAG_DY, PlateGate, challenge_gate, group_species)
from tasks.explore.minigames.data import minigame_spec
from tasks.explore.minigames.runner import WorldMinigames
from tasks.kibo.plate import KiboPlate
from tasks.map.world.world import SKIP

# A 火花雀 plate of PL11020's group 5359: Lv.12 at (700, 180), 16 px high, its card icon at (746, 188).
SPARROW = Label(12, '火花雀', 700, 180, 18), KiboPlate((746, 188), .8)
# Another kibo, 小夜蝠 of PL11017 15:36, standing next to the fight.
BAT = Label(31, '小夜蝠', 700, 180, 18), KiboPlate((746, 188), .8)
# PL20128 06:24:57: the icon left of a 凶兽's bare `Lv.61`.
BEAST = Label(61, '', 640, 250, 14), KiboPlate((626, 257), .70)


def _ui(monkeypatch, labels=(), plates=(), special=None, close=False):
    ui = WorldMinigames.__new__(WorldMinigames)
    ui.device = SimpleNamespace(image=np.zeros((720, 1280, 3), np.uint8))
    ui.field_special_kibo = lambda: special
    ui.raw = list(plates)
    monkeypatch.setattr(challenge_plates, 'read_labels', Mock(side_effect=lambda image, area=None: list(labels)))
    monkeypatch.setattr(camps, '_close_ring', lambda image: close)
    from tasks.combat.field import FieldCombat

    monkeypatch.setattr(FieldCombat, 'field_kibo_plates', lambda self: list(self.raw))
    return ui


def test_group_species_from_the_tables():
    assert group_species(minigame_spec(11020)) == (500156, 500157)
    assert group_species(minigame_spec(20093)) == (500064, 500353, 500065)
    assert group_species(minigame_spec(10311)) == (500038, 500039)
    # 凶兽 of the purification waves are monsters: their bars carry no name.
    assert group_species(minigame_spec(20128)) == ()


def test_a_plate_before_the_objective_keeps_the_guard_and_one_reading_waits(monkeypatch):
    ui = _ui(monkeypatch, [SPARROW[0]], [SPARROW[1]])
    gate = PlateGate(minigame_spec(11020))
    assert gate.verdict(ui) == STOP
    gate.hud(True)
    assert gate.verdict(ui) == PAUSE
    gate.hud(False)
    assert gate.verdict(ui) == STOP
    challenge_plates.read_labels.assert_not_called()


@pytest.mark.parametrize('pl,tags,verdict', [
    (11020, [SPARROW], CLEAR),
    (11020, [BAT], PAUSE),
    (20128, [BEAST], CLEAR),
    (20128, [SPARROW], PAUSE),
    # A plate whose tag was not read does not block.
    (11020, [(None, SPARROW[1])], CLEAR),
])
def test_after_two_readings_of_the_objective_the_tags_decide(monkeypatch, pl, tags, verdict):
    labels = [label for label, _ in tags if label is not None]
    ui = _ui(monkeypatch, labels, [plate for _, plate in tags])
    with challenge_gate(ui, minigame_spec(pl)) as gate:
        gate.hud(True)
        gate.hud(True)
        assert gate.confirmed
        assert gate.verdict(ui) == verdict
        # FieldCombat and every plate check of the camps see only the plates of other kibo.
        assert ui.field_kibo_plates() == ([] if verdict == CLEAR else [tags[0][1]])
        # One OCR reading per screenshot and plate, only around it
        assert challenge_plates.read_labels.call_count == 1
        x1, y1, x2, y2 = challenge_plates.read_labels.call_args.args[1]
        icon = tags[0][1].icon
        assert x1 < icon[0] < x2 and y1 < icon[1] < y2 and (x2 - x1) * (y2 - y1) < 110000
    assert challenge_plates.active_gate() is None and ui._mg_plate_gate is None
    assert ui.field_kibo_plates() == [plate for _, plate in tags]


@pytest.mark.parametrize('star, own', [
    # On the body under that plate; on what stands beside it, or is nearer; the button is off
    ((740, 260), True), ((900, 260), False), ((740, 600), False), (None, True)])
def test_the_star_over_another_kibo_is_no_enemy_of_the_challenge(monkeypatch, star, own):
    """The plate next to the crosshair is one of the group, and the lock is on a kibo whose plate is not found"""
    ui = _ui(monkeypatch, [], [SPARROW[1]])
    monkeypatch.setattr(challenge_plates, 'plate_reading', lambda image, plate, names: (500156, '', ''))
    monkeypatch.setattr(runner, 'lock_star', lambda image: star)
    with challenge_gate(ui, minigame_spec(11020)) as gate:
        gate.confirmed = True
        # The plate pauses nothing either way
        assert ui.field_kibo_plates() == []
        assert ui._field_own is own and ui._field_lock_other is not own
        ui.raw = []
        assert ui.field_kibo_plates() == [] and not ui._field_lock_other


@pytest.mark.parametrize('scale', [1., 1.5, 2.3, 0.])
def test_the_part_around_a_plate_holds_its_tag(scale):
    """Every tag that _tags() takes for the plate's, up to 17 px per scale and 35 px if the size is not known"""
    x1, y1, x2, y2 = plate_part((640, 300), scale)
    h = 17 * scale or 35
    assert x1 <= 640 - TAG_DX[1] * h and x2 >= 640 - TAG_DX[0] * h + 3 * h
    # The name starts within .35 heights under the level and is as high
    assert y1 <= 300 - TAG_DY[1] * h and y2 >= 300 + 2.4 * h
    assert plate_part((5, 5), scale)[:2] == (0, 0) and plate_part((1270, 715), scale)[2:] == (1280, 720)


def test_special_kibo_always_stops(monkeypatch):
    ui = _ui(monkeypatch, [SPARROW[0]], [SPARROW[1]], special=('special_kibo', 1., 2., 0))
    gate = PlateGate(minigame_spec(11020))
    gate.hud(True)
    gate.hud(True)
    assert gate.verdict(ui) == STOP


@pytest.mark.parametrize('name,verdict', [('火花雀', CLEAR), ('小夜蝠', PAUSE), ('', CLEAR)])
def test_close_plate_counts_only_with_another_kibo_named(monkeypatch, name, verdict):
    ui = _ui(monkeypatch, [Label(12, name, 600, 200, 35)], close=True)
    with challenge_gate(ui, minigame_spec(11020)) as gate:
        image = ui.device.image
        assert camps._close_plate(image) is True
        gate.hud(True)
        gate.hud(True)
        assert gate.verdict(ui) == verdict
        assert camps._close_plate(image) is (verdict != CLEAR)


@pytest.mark.parametrize('seen', ['bar', 'level', 'nothing'])
def test_t03_wave_with_its_own_beasts_around_goes_on(monkeypatch, seen):
    # PL20128 06:24:57: 0/3, Lv.61 凶兽 fighting around the character, a 0.70 icon match beside a bare level.
    spec = minigame_spec(20128)
    ui = _ui(monkeypatch, [BEAST[0]], [BEAST[1]])

    def frames(**kw):
        for i in range(8):
            # A new screenshot each time: after a pause the wave needs fresh frames
            ui.device.image = np.full((720, 1280, 3), i * 20, np.uint8)
            yield i

    ui.loop = frames
    ui.is_in_main = lambda: True
    ui.appear = lambda button, **kw: button is camps.MG_SUBMAP_CHALLENGE_CHECK
    # The first look on JP, 01-01 12:37:58: nothing struck yet, the bar under the buttons, the Lv.61 read
    ui.is_combo = lambda: seen == 'bar'
    ui.is_auto_fighting = lambda: False
    monkeypatch.setattr(camps, 'enemy_bars', lambda image: [1] * (seen == 'bar'))
    monkeypatch.setattr(camps, 'kibo_level_plates', lambda image, **kw: [
        KiboPlate((600, 300), .8, level=True)] * (seen == 'level'))
    monkeypatch.setattr(camps, '_close_plate', lambda image: False)
    monkeypatch.setattr(camps, '_purification_guard', lambda ui, *a: SKIP if ui.field_kibo_plates() else None)
    monkeypatch.setattr(camps.OCR_WAVE_CURRENT, 'ocr_single_line', lambda image: '0')
    monkeypatch.setattr(camps.OCR_WAVE_TOTAL, 'ocr_single_line', lambda image: '3')
    with challenge_gate(ui, spec):
        assert camps._observe(ui, 3) == ({'bar': ('combat', 0), 'level': ('quiet', 0)}.get(seen, (SKIP, None)))
    # Without the objective the same plate still keeps the guard.
    ui.appear = lambda button, **kw: False
    with challenge_gate(ui, spec):
        assert camps._observe(ui, 3) == (SKIP, None)


@pytest.mark.parametrize('tag,result', [(SPARROW[0], 'fight'), (BAT[0], SKIP), (None, 'fight')])
def test_t29_group_member_plate_during_its_attack_is_no_reason_to_leave(monkeypatch, tag, result):
    # PL11020 05:06: two 焰火雀 attacking, the group's own 火花雀 beside them with its plate, 0/1 under a wing.
    from tasks.explore.minigames import stronghold

    monkeypatch.setattr(stronghold, 'game_lang', lambda: 'cn')
    spec = minigame_spec(11020)
    ui = _ui(monkeypatch, [tag] if tag else [], [SPARROW[1]])
    ui.is_in_main = lambda: True
    ui.appear = lambda button, **kw: button is not stronghold.POPUP_CONFIRM
    ui.is_combo = lambda: True
    ui.is_auto_fighting = lambda: False
    monkeypatch.setattr(stronghold, 'enemy_bars', lambda image: [1])
    monkeypatch.setattr(camps, '_close_plate', lambda image: False)
    seen = []

    def objectives(*args):
        seen.append(ui.field_kibo_plates())
        raise StopIteration('fight')

    def frames(**kw):
        for i in range(8):
            ui.device.image = np.full((720, 1280, 3), i * 20, np.uint8)
            yield i

    ui.loop = frames
    monkeypatch.setattr(stronghold, '_objectives', objectives)
    monkeypatch.setattr(stronghold, 'upper_arrival', lambda *a: True, raising=False)
    ui._mg_dismount = Mock()
    try:
        outcome = stronghold.clear_stronghold(ui, spec)
    except StopIteration:
        outcome = 'fight'
    assert outcome == result
    if result == 'fight':
        # The objective is read with the member's plate out of every check.
        assert seen == [[]]


def test_a_garbled_name_under_a_small_tag_does_not_pause(monkeypatch):
    # PL11020 14:01:04: the group's own 火花雀 under a 10 px Lv.12 read as another name and the visit was left.
    small = Label(12, '火花省', 540, 210, 10), KiboPlate((567, 213), .70)
    ui = _ui(monkeypatch, [small[0]], [small[1]])
    with challenge_gate(ui, minigame_spec(11020)) as gate:
        gate.hud(True)
        gate.hud(True)
        assert gate.verdict(ui) == CLEAR


@pytest.mark.parametrize('confirmed,tag,result', [
    (True, SPARROW, 'fight'),
    # 23:51:07: on arrival, before the objective shows, only the group's own plates: no reason to leave
    (False, SPARROW, 'fight'),
    # Before the objective, another kibo's plate still keeps the guard
    (False, BAT, SKIP),
    # 20091, 01-01 13:43:41: one look without a name a second before the objective
    (False, None, 'fight'),
])
def test_t29_confirmed_objective_judges_plates_even_on_a_frame_without_a_bar(monkeypatch, confirmed, tag, result):
    # PL11020 14:01:04: mid-fight, the bird's bar unread on that frame, the plate guard left at once.
    assert _nest_visit(monkeypatch, confirmed, tag) == result


@pytest.mark.parametrize('unknown, outcome, told', [
    # Gone for a picture in between: counted from the beginning
    ((0, 1, 3, 4, 6), 'fight', ['in 2 looks', 'in 2 looks', 'in 1 looks']),
    ((0, 1, 3, 4, 5), SKIP, ['in 2 looks', 'after 3 looks'])])
def test_t29_plates_without_a_name_are_waited_for_each_time_anew(monkeypatch, unknown, outcome, told):
    log = []
    from tasks.explore.minigames import stronghold
    monkeypatch.setattr(stronghold.logger, 'info', log.append)
    assert _nest_visit(monkeypatch, False, None, unknown, shown=7) == outcome
    log = [line for line in log if 'stood still' in line or 'leaving' in line]
    assert len(log) == len(told) and all(text in line for text, line in zip(told, log)), log


def _nest_visit(monkeypatch, confirmed, tag, unknown=(0,), shown=0):
    """
    Args:
        tag: Label and plate on every picture, None for a plate without a name on those of `unknown`
        shown (int): First picture with the objective

    Returns:
        'fight' once the objective is read, or the outcome of the visit
    """
    from tasks.explore.minigames import stronghold

    monkeypatch.setattr(stronghold, 'game_lang', lambda: 'cn')
    spec = minigame_spec(11020)
    ui = _ui(monkeypatch, [tag[0]] if tag else [], [(tag or BAT)[1]])
    plates = ui.field_kibo_plates
    ui.field_kibo_plates = lambda: plates() if tag or ui.device.image.max() // 20 in unknown else []
    ui.is_in_main = lambda: True
    ui.appear = lambda button, **kw: button is not stronghold.POPUP_CONFIRM
    ui.is_combo = ui.is_auto_fighting = lambda: False
    monkeypatch.setattr(stronghold, 'enemy_bars', lambda image: [])
    clock = itertools.count(0., 2.)
    monkeypatch.setattr(stronghold, 'time', SimpleNamespace(monotonic=lambda: next(clock)))
    monkeypatch.setattr(camps, '_close_plate', lambda image: False)

    def objectives(*args):
        if ui.device.image.max() // 20 >= shown:
            raise StopIteration('fight')

    def frames(**kw):
        for i in range(shown + 4):
            ui.device.image = np.full((720, 1280, 3), i * 20, np.uint8)
            yield i

    ui.loop = frames
    ui._mg_dismount = Mock()
    monkeypatch.setattr(stronghold, '_objectives', objectives)
    real_gate = challenge_plates.challenge_gate

    def gate(ui_, spec_):
        cm = real_gate(ui_, spec_)

        class Wrapped:
            def __enter__(self):
                g = cm.__enter__()
                g.confirmed = confirmed
                return g

            def __exit__(self, *exc):
                return cm.__exit__(*exc)

        return Wrapped()

    monkeypatch.setattr(challenge_plates, 'challenge_gate', gate)
    try:
        return stronghold.clear_stronghold(ui, spec)
    except StopIteration:
        return 'fight'


def test_a_group_name_cut_short_is_still_the_group(monkeypatch):
    # PL11020 16:37:22: 火花雀 under a 17 px Lv.12 read as 火花, three pauses and the visit was left.
    cut = Label(12, '火花', 513, 67, 17), KiboPlate((550, 68), .74)
    ui = _ui(monkeypatch, [cut[0]], [cut[1]])
    with challenge_gate(ui, minigame_spec(11020)) as gate:
        gate.hud(True)
        gate.hud(True)
        assert gate.verdict(ui) == CLEAR
        assert gate.resolves('火花') and gate.resolves('火花雀') and not gate.resolves('小夜蝠')
        # A part of another species' name is no part of the group's
        assert not gate.resolves('夜蝠')
