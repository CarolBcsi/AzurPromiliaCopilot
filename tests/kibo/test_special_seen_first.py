"""A special kibo that is seen in any way ends the cards and the strikes for the ordinary one beside it"""
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from tasks.combat.field import SpecialNamed
from tasks.kibo.farm import KiboFarmMixin
from tasks.kibo.lost_cards import LostCards
from tasks.kibo.marker import SpecialMarker
from tasks.kibo.special import SpecialSight
from tasks.kibo.special_plate import SpecialPlate
from tests.kibo.test_catch import _StubCatchUI, _StubTimer
from tests.kibo.test_farm import PLAIN, Hunt
from tests.kibo.test_farm_special import camp, main  # noqa: F401


def sight(kibo, here=(0., 0.), left=False, marker=None):
    kibo.minimap.plane, kibo.minimap.position = 100000, (0., 0.)
    return SpecialSight(marker, 100000, here, 0., left=left)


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
        seen.catch_special, seen.catch_special_looks = True, 2
        return result

    seen.catch, seen.farm_special_spot = catch, Mock(return_value='missed')
    assert seen.farm_wild_spot(camp(), goal=5) == ended and not seen.catch_plain
    seen.farm_special_spot.assert_called_once_with('SPECIAL', None, word=True)
    # Its marker in sight leads to it
    seen.special_look_now.side_effect = [None, SimpleNamespace()]
    assert seen.farm_wild_spot(camp(), goal=5) == ended
    seen.handle_special_marker.assert_called_once()
    seen.farm_special_spot.assert_called_once()


@pytest.fixture
def kept(monkeypatch):
    files = []
    monkeypatch.setattr('tasks.kibo.catch.save_frame', lambda image, folder, name, **kwargs: files.append(
        (folder, name, kwargs)))
    return files


@pytest.fixture
def signs(seen, monkeypatch):
    """signs(kind, looks): what every look sees from here on"""
    def signs(sign, looks):
        for name in ('marker.special_markers', 'special_plate.special_plates'):
            monkeypatch.setattr(f'tasks.kibo.{name}', lambda image, **kwargs: [])
        monkeypatch.setattr(f'tasks.kibo.{sign}', lambda image, **kwargs: ['sign'] * looks.pop(0))

    seen.aim_hud = lambda: 'starlink'
    return signs


@pytest.mark.parametrize('looks, special', [([1, 1], 2), ([1, 0], 1), ([0, 1], 1), ([0, 0], 0)])
@pytest.mark.parametrize('sign, name', [('marker.special_markers', 'marker'), ('special_plate.special_plates', 'word')])
def test_the_look_before_an_aim(seen, signs, kept, sign, name, looks, special):
    signs(sign, list(looks))
    seen.device.frame_time = 7.
    assert seen.aim_special_seen() == special
    # Both pictures are kept if one of them shows it
    files = [f'look_{number}_{name if look else "nothing"}_0ms' for number, look in enumerate(looks, start=1)]
    assert [file for _, file, _ in kept] == files * bool(special)
    assert all(folder == 'card_look' and how == {'keep': 40, 'quick': True} for folder, _, how in kept)


def test_the_look_that_missed_it_is_kept_too(seen, signs, kept):
    signs('special_plate.special_plates', [0, 0, 0, 0, 0, 1, 1, 0])
    seen.device.frame_time = 0.

    def screenshot():
        seen.device.frame_time += .25

    seen.device.screenshot = screenshot
    found = []
    for _ in range(3):
        found.append(seen.aim_special_seen())
        # The aim in between
        seen.device.frame_time += 5
    assert found == [0, 0, 1]
    names = ['before_1_nothing_5250ms', 'before_2_nothing_5000ms', 'look_1_nothing_0ms', 'look_2_word_250ms']
    assert [file for _, file, _ in kept] == names
    # Once
    assert seen.aim_special_seen() == 1 and len(kept) == 6


@pytest.mark.parametrize('hud', ['world', ''])
@pytest.mark.parametrize('first, special', [(0, None), (1, 1)])
def test_the_buttons_of_the_world_hud_are_no_word(seen, signs, kept, first, special, hud):
    # Out of star-link mode between the two
    looks = [first, 1]
    signs('special_plate.special_plates', looks)
    seen.aim_hud = lambda: hud
    assert seen.aim_special_seen() == special and len(looks) == 1 and len(kept) == first
    assert seen.aim_knocked is (hud == 'world')


@pytest.mark.parametrize('bright, special', [(1, 1), (9, None)])
def test_a_bright_picture_between_the_two(seen, signs, kept, bright, special):
    # Neither the button nor the card shows on it: the look goes on with the next picture that has them
    signs('special_plate.special_plates', [0, 1])
    del seen.aim_hud
    hidden = [True] * bright
    seen.is_starlink_open, seen.is_in_main = lambda: not (hidden and hidden.pop()), lambda: False
    seen.loop = lambda **kwargs: range(3)
    assert seen.aim_special_seen() == special


@pytest.mark.parametrize('knocked', [False, True])
def test_a_look_without_an_answer_judges_no_throw_twice(monkeypatch, knocked):
    # The first card is used up, then star-link mode is gone in the look before the second one
    monkeypatch.setattr('tasks.kibo.catch.Timer', _StubTimer)
    lost = LostCards(None, readonly=True)
    monkeypatch.setattr(LostCards, 'for_config', classmethod(lambda cls, config: lost))
    ui, left = _StubCatchUI(aim_rate=40., card_counts=(25, 24, 24, 24)), [0, None, 0, 0]

    def look():
        ui.aim_knocked = knocked
        return left.pop(0)

    ui.aim_special_seen, ui.catch_plain, ui.knocked_out = look, True, 0
    assert ui.catch(card='blue', reserve=5, throws=3) == 'missed'
    assert [row['result'] for row in ui.throws_log] == ['hit_failed'] and len(left) == 2
    assert lost.rows['cards'] == (1, .4) and not ui.in_starlink
    assert ui.knocked_out == knocked and not ui.catch_special


def once(seen, looks=1, result='special'):
    def catch(**kwargs):
        seen.catch_special, seen.catch_special_looks = True, looks
        return result

    seen.catch, seen.minimap.plane, seen.minimap.position = catch, 100000, (0., 0.)
    seen.kibo_unread_at = 0.


@pytest.mark.parametrize('result, ended', [('special', 'missed'), ('caught', 'caught')])
def test_a_sign_on_one_picture_starts_no_search(seen, monkeypatch, result, ended):
    from tasks.kibo import special
    once(seen, result=result)
    seen._farm_stats, spot = Mock(), Mock(return_value='missed')
    monkeypatch.setattr(seen, 'farm_special_spot', spot)
    assert seen.farm_plain_catch() == ended
    # No place is marked, the camps around stay open. Only the strikes wait a moment
    assert not spot.called and not special._PLATE_GONE and not seen._farm_stats.shiny.called
    assert seen.kibo_unread_at and not seen.catch_plain


def test_a_sign_on_one_picture_twice(seen, monkeypatch):
    now, spot = [1000.], Mock(return_value='missed')
    monkeypatch.setattr('tasks.kibo.farm.time.time', lambda: now[0])
    monkeypatch.setattr(seen, 'farm_special_spot', spot)
    once(seen)
    assert seen.farm_plain_catch() == 'missed' and not spot.called
    # Somewhere else, on another map or long after it is a first one again
    for place, plane, later in ((40., 0.), 100000, 10), ((40., 0.), 100001, 10), ((40., 0.), 100001, 400):
        seen.minimap.position, seen.minimap.plane = place, plane
        now[0] += later
        assert seen.farm_plain_catch() == 'missed' and not spot.called
    now[0] += 45
    assert seen.farm_plain_catch() == 'missed'
    spot.assert_called_once_with('SPECIAL', None, word=True)
    # And from there on anew
    assert seen.farm_plain_catch() == 'missed' and spot.call_count == 1


def test_a_sign_on_one_picture_that_shows_again(seen, monkeypatch):
    once(seen)
    spot = Mock()
    monkeypatch.setattr(seen, 'farm_special_spot', spot)
    seen.special_look_now.side_effect = [None, SimpleNamespace(left=False)]
    assert seen.farm_plain_catch() == 'missed'
    seen.handle_special_marker.assert_called_once()
    assert not spot.called and seen._farm_sign_once is None


@pytest.mark.parametrize('beside', [False, True])
@pytest.mark.parametrize('name, word, handed', [
    ('小浮蝶', 'special', ('SPECIAL', True)), ('异色小浮蝶', '', ('异色小浮蝶', False)),
    ('星云伊欧', '', ('星云伊欧', False)), ('小浮蝶', 'word', None), ('小浮', '', None)])
def test_a_plate_the_looks_of_the_hunt_found(monkeypatch, name, word, handed, beside):
    # Before the first strike, or one that comes into the bout beside the plain one
    looks = [PLAIN] * 8 + [([Hunt.PLATE, Hunt.BESIDE], [])] * 5 if beside else [([Hunt.BESIDE], [])] * 5
    hunt, calls = Hunt(monkeypatch, looks), []
    for module in ('tasks.kibo.shiny', 'tasks.kibo.kibo'):
        monkeypatch.setattr(f'{module}.plate_name', lambda image, plate: name if plate is Hunt.BESIDE else '小浮蝶')
        monkeypatch.setattr(f'{module}.plate_word', lambda image, plate: word if plate is Hunt.BESIDE else '')
    kibo = hunt.kibo
    kibo.field_special_named = lambda plate, text: SimpleNamespace(
        name='SPECIAL' if word else text, bearing=10., word=bool(word))
    kibo.field_special_sure, kibo.kibo_lock_off = lambda named: named, lambda: None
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
        kibo.special_sight = sight(kibo)
        return False

    kibo.special_clear_scan, kibo.handle_special_marker = scan, Mock(return_value=over)
    assert hunt.kill() == ('missed' if over else 'special') and hunt.done == []
    # The scan just did not work. What is still known is one that was left, or one far away
    kibo.special_clear_scan = lambda: False
    for known in (None, sight(kibo, left=True), sight(kibo, here=(80., 0.))):
        kibo.special_sight = known
        assert hunt.kill() == 'unsure'
    kibo.handle_special_marker.assert_called_once()


def test_a_marker_of_one_look_in_the_bout(monkeypatch):
    # The fight hides it on every look after that one: no card for the plain one all the same
    hunt, looks = Hunt(monkeypatch, [PLAIN] * 13), []
    kibo = hunt.kibo

    def special():
        looks.append(1)
        if len(looks) == 8:
            kibo.special_sight = sight(kibo)
            return 'marker', 0., 0., 0
        return None

    def react():
        kibo.special_sight = None
        return True

    kibo.field_special_kibo, kibo.handle_special_marker = special, Mock(side_effect=react)
    kibo.farm_special_look, kibo.kibo_follower_away = lambda plane: None, lambda: None
    kibo.kibo_look, kibo.kibo_approach = lambda above: 10., lambda bearing, **kw: 0
    kibo.farm_wild_spot = Mock()
    assert kibo.farm_hunt_spot(hunt.SPOT) == 'missed' and 'strike' in hunt.done
    kibo.handle_special_marker.assert_called_once()
    kibo.farm_wild_spot.assert_not_called()


def test_a_mark_of_the_big_map_stops_the_strikes_only(monkeypatch):
    hunt = Hunt(monkeypatch, [PLAIN])
    hunt.kibo.field_special_kibo = lambda: ('special_kibo', 0., 0., 0)
    assert hunt.kill() == 'unsure' and hunt.done == []


def test_a_plate_of_the_visit_before_is_forgotten(monkeypatch):
    hunt = Hunt(monkeypatch, [PLAIN])
    hunt.kibo._farm_plate_special, hunt.kibo.kibo_unread_at = (Hunt.BESIDE, '异色小浮蝶'), hunt.now
    hunt.kibo.farm_kill_special = Mock()
    assert hunt.kill() == 'unsure' and not hunt.kibo.farm_kill_special.called


@pytest.mark.parametrize('by_look', [False, True])
def test_the_same_word_starts_one_search(seen, by_look):
    # Behind a rock: gone without a proof. 45 s later she is here again
    word = SpecialPlate((640, 200), 50, 'SPECIAL')
    seen.minimap.plane, seen.minimap.position = 100000, (0., 0.)
    if by_look:
        def look():
            seen.special_sight = sight(seen, marker=word)
            return seen.special_sight

        seen.special_look_now = look
    else:
        seen.kibo_sighted_word = True
    assert [seen.farm_wild_spot(camp(), goal=5) for _ in range(3)] == ['missed', 'special', 'special']
    seen.handle_special_marker.assert_called_once()
    seen.catch.assert_not_called()
    # A marker is one to go to
    seen.kibo_sighted_word, seen.special_look_now = False, Mock(return_value=None)
    seen.special_sight = sight(seen, marker=SpecialMarker((640, 200), 20))
    assert seen.farm_wild_spot(camp(), goal=5) == 'missed' and seen.handle_special_marker.call_count == 2


@pytest.mark.parametrize('named, handled, result', [
    (None, 0, 'special'), (SpecialNamed('星云伊欧', False), 1, 'missed'), (SpecialNamed('SPECIAL', True), 0, 'missed')])
def test_a_rare_one_in_a_fight(seen, monkeypatch, named, handled, result):
    # The look round read its name while another kibo attacks: that hides whether it has a marker
    monkeypatch.setattr('tasks.kibo.shiny.plate_name', lambda image, plate: '星云伊欧')
    seen.is_special_hidden, seen.field_special_sure = lambda: True, Mock(return_value=named)
    seen.handle_rare_plate = Mock(return_value=True)
    assert seen.farm_wild_spot(camp(), goal=5) == result
    assert seen.handle_rare_plate.call_count == handled and not seen.catch.called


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


@pytest.mark.parametrize('signs, aims, ended', [
    ([0, 0, 2], 2, 'special'), ([0, 1], 1, 'special'), ([0, 0, 0], 3, 'none'),
    # Star-link mode was gone on its second picture, before the aim and before it is repeated
    ([None], 0, 'none'), ([0, None], 1, 'none')])
def test_the_look_before_an_aim_that_is_repeated(monkeypatch, signs, aims, ended):
    monkeypatch.setattr('tasks.kibo.catch.Timer', _StubTimer)
    ui, left, done = _StubCatchUI(aim_rate=40., card_counts=(25, 24, 23)), list(signs), []

    def aim(**kwargs):
        done.append(1)
        ui.aim_ended = True
        return False

    ui.starlink_aim, ui.aim_again_ready = aim, lambda: True
    ui.aim_special_seen, ui.catch_plain = lambda: left.pop(0), True
    assert ui.catch(card='blue', reserve=5, throws=3) == ended
    assert len(done) == aims and not left and ui.catch_special is (ended == 'special')
