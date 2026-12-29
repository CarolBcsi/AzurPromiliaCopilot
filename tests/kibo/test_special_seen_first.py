"""A special kibo that is seen in any way ends the cards and the strikes for the ordinary one beside it"""
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from tasks.kibo.farm import KiboFarmMixin
from tests.kibo.test_catch import _StubCatchUI, _StubTimer
from tests.kibo.test_farm import PLAIN, Hunt
from tests.kibo.test_farm_special import camp, main  # noqa: F401

# conftest.py has none for the tests without pictures
AHEAD = KiboFarmMixin.farm_special_ahead


@pytest.fixture
def seen(main, monkeypatch):  # noqa: F811
    monkeypatch.setattr(KiboFarmMixin, 'farm_special_ahead', AHEAD)
    monkeypatch.setattr('tasks.kibo.shiny.plate_name', lambda image, plate: '普隆')
    main.device.screenshot = lambda: main.device.image
    main.special_look_now, main.handle_special_marker = Mock(return_value=None), Mock(return_value=True)
    main.kibo_sighted_word = False
    return main


def test_a_card_for_the_plain_one(seen):
    assert seen.farm_wild_spot(camp(), goal=5) == 'missed' and seen.catch.called
    seen.handle_special_marker.assert_not_called()
    # Only for this catch, that of a special one comes by here too
    assert not seen.catch_plain


@pytest.mark.parametrize('over, result', [(True, 'missed'), (False, 'special')])
@pytest.mark.parametrize('once', [False, True])
def test_a_marker_in_sight_comes_first(seen, once, over, result):
    if once:
        # Seen for one look on the way here, it waits for another one
        seen.is_special_once = lambda: True
    else:
        seen.special_look_now.return_value = SimpleNamespace(left=False)
    seen.handle_special_marker.return_value = over
    seen.kibo_seen, seen.throws_log = True, [{'result': 'hit_failed'}]
    assert seen.farm_wild_spot(camp(), goal=5) == result
    seen.catch.assert_not_called()
    # Nothing of the catch before is told of this one
    assert not seen.kibo_seen and seen.throws_log == []


def test_the_word_above_a_plain_name(seen):
    seen.kibo_sighted_word, seen.farm_special_spot = True, Mock(return_value='special')
    assert seen.farm_wild_spot(camp(), goal=5) == 'special'
    seen.farm_special_spot.assert_called_once_with('SPECIAL', 10., word=True)
    seen.catch.assert_not_called()


@pytest.mark.parametrize('result, ended', [('special', 'missed'), ('caught', 'caught')])
def test_one_that_comes_while_the_cards_fly(seen, result, ended):
    def catch(**kwargs):
        assert seen.catch_plain
        seen.catch_special = True
        return result

    seen.catch, seen.farm_special_spot = catch, Mock(return_value='missed')
    assert seen.farm_wild_spot(camp(), goal=5) == ended and not seen.catch_plain
    seen.farm_special_spot.assert_called_once_with('SPECIAL', None, word=True)


@pytest.mark.parametrize('looks, special', [([1, 1], True), ([1, 0], False), ([0, 1], False)])
@pytest.mark.parametrize('sign', ['marker.special_markers', 'special_plate.special_plates'])
def test_the_look_before_an_aim(seen, monkeypatch, sign, looks, special):
    for name in ('marker.special_markers', 'special_plate.special_plates'):
        monkeypatch.setattr(f'tasks.kibo.{name}', lambda image, **kwargs: [])
    left = list(looks)
    monkeypatch.setattr(f'tasks.kibo.{sign}', lambda image, **kwargs: ['sign'] * left.pop(0))
    assert seen.aim_special_seen() is special


@pytest.mark.parametrize('beside', [False, True])
@pytest.mark.parametrize('name, word, handed', [
    ('小浮蝶', 'special', ('SPECIAL', True)), ('异色小浮蝶', '', ('异色小浮蝶', False)),
    ('星云伊欧', '', ('星云伊欧', False)), ('小浮蝶', 'word', None), ('小浮', '', None)])
def test_a_plate_the_looks_of_the_hunt_found(monkeypatch, name, word, handed, beside):
    # Before the first strike, or one that comes into the bout beside the plain one
    looks = [PLAIN] * 4 + [([Hunt.PLATE, Hunt.BESIDE], [])] * 5 if beside else [([Hunt.BESIDE], [])] * 5
    hunt, calls = Hunt(monkeypatch, looks), []
    for module in ('tasks.kibo.shiny', 'tasks.kibo.kibo'):
        monkeypatch.setattr(f'{module}.plate_name', lambda image, plate: name if plate is Hunt.BESIDE else '小浮蝶')
        monkeypatch.setattr(f'{module}.plate_word', lambda image, plate: word if plate is Hunt.BESIDE else '')
    kibo = hunt.kibo
    kibo.field_special_named = lambda plate, text: SimpleNamespace(
        name='SPECIAL' if word else text, bearing=10., word=bool(word))
    kibo.field_special_sure, kibo.kibo_lock_off = lambda named: named, lambda: None
    kibo.special_plate_gone = lambda *args: None
    kibo.farm_special_spot = lambda name, bearing, word: calls.append((name, word)) or 'missed'
    kibo.farm_special_look, kibo.kibo_follower_away = lambda plane: None, lambda: None
    kibo.kibo_look, kibo.kibo_approach = lambda above: 10., lambda bearing, **kw: 0
    kibo.farm_wild_spot = lambda spot, **kw: 'card'
    assert kibo.farm_hunt_spot(hunt.SPOT) == ('missed' if handed else 'card')
    assert calls == ([handed] if handed else []) and hunt.done.count('strike') == 2 * beside


def test_a_special_one_the_look_round_turned_to(monkeypatch):
    # Nothing is scanned, she does not even walk up to it
    hunt, calls = Hunt(monkeypatch, [PLAIN]), []
    kibo = hunt.kibo
    kibo.farm_special_look, kibo.kibo_follower_away = lambda plane: None, lambda: None
    kibo.kibo_look, kibo.kibo_sighted_plate, kibo.kibo_sighted_word = lambda above: 10., Hunt.PLATE, True
    kibo.kibo_is_special = lambda plate: True
    kibo.farm_special_spot = lambda *args, **kwargs: calls.append((*args, kwargs)) or 'special'
    assert kibo.farm_hunt_spot(hunt.SPOT) == 'special'
    assert calls == [('SPECIAL', 10., {'word': True})] and hunt.done == []


@pytest.mark.parametrize('over', [True, False])
def test_what_the_scan_saw(monkeypatch, over):
    # From the mount it shows farther than on foot: a card would go to the plain one
    hunt = Hunt(monkeypatch, [PLAIN], scan=False)
    kibo = hunt.kibo

    def scan():
        kibo._special_sign_at, kibo.special_sight = hunt.now, SimpleNamespace(left=False)
        return False

    kibo.special_clear_scan, kibo.handle_special_marker = scan, Mock(return_value=over)
    assert hunt.kill() == ('missed' if over else 'special') and hunt.done == []
    # A sight from before it, the scan just did not work
    kibo.special_clear_scan = lambda: False
    kibo._special_sign_at = 0.
    assert hunt.kill() == 'unsure'
    kibo.handle_special_marker.assert_called_once()


def test_no_strike_where_one_was_gone_or_left(monkeypatch):
    hunt = Hunt(monkeypatch, [PLAIN])
    hunt.kibo.is_special_here = lambda census: True
    assert hunt.kill() == 'unsure' and hunt.done == []


@pytest.mark.parametrize('plain, signs, flew, ended', [
    # Before the first card, after one that broke free, and for the catch of a special kibo itself
    (True, [True], 0, 'special'), (True, [False, True], 1, 'special'), (False, [True] * 9, 3, 'missed')])
def test_no_more_cards_once_it_is_in_sight(monkeypatch, plain, signs, flew, ended):
    monkeypatch.setattr('tasks.kibo.catch.Timer', _StubTimer)
    ui, left = _StubCatchUI(aim_rate=40., card_counts=(25, 24, 23, 22, 21)), list(signs)
    ui.aim_special_seen, ui.catch_plain = lambda: left.pop(0), plain
    assert ui.catch(card='blue', reserve=5, throws=3) == ended
    assert len(ui.throws_log) == flew and ui.catch_special is plain
    assert not ui.in_starlink
