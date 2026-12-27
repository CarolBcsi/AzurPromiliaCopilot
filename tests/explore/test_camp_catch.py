"""CN guarded chests of passive wild kibo: 星结 the guards, never an attack, and log what the chest does."""
import time
from types import SimpleNamespace
from unittest.mock import Mock

import numpy as np
import pytest

from tasks.explore.minigames import camp_catch, camp_roster, camps
from tasks.explore.minigames.camp_catch import ChestState, catch_camp_guards
from tasks.explore.minigames.camp_labels import CONFIRMED, EMPTY, PENDING, UNKNOWN, Reading, plate_part
from tasks.explore.minigames.data import minigame_spec
from tasks.kibo.catch import KIBO_OVER, wild_fly_sweep
from tasks.kibo.keywords import KiboSpecies
from tasks.kibo.plate import KiboPlate
from tasks.map.world.world import DONE, FAILED, SKIP

RAMS = Reading(CONFIRMED, ((500038, 22, 869, 165, 21), (500039, 23, 520, 177, 14)))
SEALED = ChestState(0, 1, True)
OPEN = ChestState(1, 1, False)


@pytest.fixture(autouse=True)
def cn(monkeypatch):
    monkeypatch.setattr(camps, 'game_lang', lambda: 'cn')


def _camp(monkeypatch, pl=10311, readings=(), results=(), special=None, chest=None):
    """
    Args:
        readings: What read_guards returns, one after the other, then EMPTY
        results: What catch() returns, one after the other
        special: special_near() of each approach, None for none
        chest: callable(caught) -> ChestState
    """
    spec = minigame_spec(pl)
    roster = camp_roster.camp_roster(spec)
    reward = spec.object_world_pos(spec.objects_by_spawner(50030)[0])
    guard = spec.object_world_pos(spec.objects_by_spawner(99010, 99016)[0])
    ui = SimpleNamespace(caught=0, chest_count=0)
    ui.config = SimpleNamespace(
        cross_get=lambda task, group, arg, default: {('KiboCatch', 'CardReserve'): 5}[task, arg])
    ui.device = SimpleNamespace(image=np.zeros((720, 1280, 3), np.uint8))
    ui.is_in_main = lambda: True
    ui.appear = lambda *a, **k: False
    ui.is_field_combat = ui.is_combo = ui.is_auto_fighting = lambda: False
    ui.minimap = SimpleNamespace(update=lambda *a, **k: SimpleNamespace(
        position=reward[:2], similarity=.95, inlier=.7))
    ui.joystick = SimpleNamespace(camera_turn=Mock())
    ui.camera_set = Mock()
    ui._mg_settle = Mock()
    ui._mg_move_to = Mock()
    ui.follower_state = Mock(return_value='out')
    ui.follower_set = Mock(return_value=True)
    queue = list(results)

    def catch(**kwargs):
        result = queue.pop(0)
        ui.caught += result == 'caught'
        return result

    ui.catch = Mock(side_effect=catch)
    state = chest or (lambda caught: SEALED)
    ui.interact_rows = lambda keyword: [object()] * state(ui.caught).rows
    ui.interact_until_gone = Mock(return_value=True)
    ui.field_fight = Mock()
    seen = list(readings)
    monkeypatch.setattr(camp_catch, 'read_guards', lambda ui, reader: seen.pop(0) if seen else Reading(EMPTY))
    specials = list(special) if special else []
    monkeypatch.setattr(camp_catch, 'special_near', Mock(side_effect=lambda *a: specials.pop(0) if specials else None))
    monkeypatch.setattr(camp_catch, 'chest_state', lambda ui: state(ui.caught))
    monkeypatch.setattr(camps, 'enemy_bars', lambda image: [])
    monkeypatch.setattr(camp_catch, 'enemy_bars', lambda image: [])
    return ui, spec, roster, reward, guard


def _run(ui, spec, roster, reward, guard):
    return catch_camp_guards(ui, spec, roster, reward, guard, time.monotonic() + 170.)


def test_three_catches_then_an_open_chest_is_done_with_the_cheapest_card_above_the_reserve(monkeypatch):
    camp = _camp(monkeypatch, readings=[RAMS] * 6, results=['caught'] * 3,
                 chest=lambda caught: OPEN if caught == 3 else SEALED)
    ui = camp[0]
    assert _run(*camp) == DONE
    assert ui.catch.call_count == 3 and ui.chest_count == 1
    for call in ui.catch.call_args_list:
        assert call.kwargs == {'card': 'cheapest', 'reserve': 5, 'throws': 3, 'step_up': False,
                               'wanted': (KiboSpecies.find('尾火羊'), KiboSpecies.find('炎灼角羊'))}
    # The census and the big map before every approach, never a fight.
    assert camp_catch.special_near.call_count == 3
    ui.field_fight.assert_not_called()
    # The follower walked off before the first throw and came back after.
    assert [call.args for call in ui.follower_set.call_args_list] == [(False,), (True,)]


def test_sealed_chest_after_the_whole_group_is_caught_stops_the_catch_path(monkeypatch):
    camp = _camp(monkeypatch, readings=[RAMS] * 6, results=['caught'] * 3)
    ui = camp[0]
    assert _run(*camp) == FAILED
    assert ui.catch.call_count == 3 and ui.chest_count == 0
    # Looked around twice for the rest before deciding the group was gone.
    assert ui.joystick.camera_turn.call_count == 2
    assert 'still sealed' in ui._mg_camp_catch_stop
    # The next camp of the run neither throws nor fights.
    other = _camp(monkeypatch, pl=20288, readings=[RAMS] * 2, results=['caught'])
    other[0]._mg_camp_catch_stop = ui._mg_camp_catch_stop
    assert _run(*other) == FAILED
    other[0].catch.assert_not_called()
    other[0].field_fight.assert_not_called()


def test_a_sealed_chest_with_part_of_the_group_caught_does_not_stop_the_path(monkeypatch):
    camp = _camp(monkeypatch, readings=[RAMS] * 2, results=['caught'])
    ui = camp[0]
    assert _run(*camp) == FAILED
    assert not getattr(ui, '_mg_camp_catch_stop', None)


@pytest.mark.parametrize('result', ['no_card', 'box_full', 'card_unreadable'])
def test_no_card_above_the_reserve_or_a_full_box_stops_and_reports(monkeypatch, result):
    camp = _camp(monkeypatch, readings=[RAMS] * 4, results=[result])
    ui = camp[0]
    assert _run(*camp) == FAILED
    assert ui.catch.call_count == 1 and ui._mg_camp_catch_stop == camp_catch.STOPS[result]


@pytest.mark.parametrize('result', KIBO_OVER)
def test_a_guard_no_card_catches_ends_the_visit(monkeypatch, result):
    camp = _camp(monkeypatch, readings=[RAMS] * 4, results=[result] * 4)
    ui = camp[0]
    assert _run(*camp) == FAILED
    # The next camp may have others
    assert ui.catch.call_count == 1 and not getattr(ui, '_mg_camp_catch_stop', None)


def test_special_kibo_near_the_camp_ends_the_visit_before_a_throw(monkeypatch):
    camp = _camp(monkeypatch, readings=[RAMS] * 4, results=['caught'], special=['special_kibo marker within 40 m'])
    assert _run(*camp) == SKIP
    camp[0].catch.assert_not_called()


def test_a_special_kibo_seen_at_the_second_approach_still_ends_the_visit(monkeypatch):
    camp = _camp(monkeypatch, readings=[RAMS] * 4, results=['caught', 'caught'],
                 special=[None, 'special kibo in the census near the camp'])
    assert _run(*camp) == SKIP
    assert camp[0].catch.call_count == 1


@pytest.mark.parametrize('reading', [Reading(UNKNOWN), Reading(PENDING, RAMS.guards)])
def test_an_unknown_tag_or_a_single_sighting_is_no_throw(monkeypatch, reading):
    camp = _camp(monkeypatch, readings=[reading])
    assert _run(*camp) == SKIP
    camp[0].catch.assert_not_called()
    camp_catch.special_near.assert_not_called()


def test_tags_must_be_confirmed_again_after_the_big_map(monkeypatch):
    camp = _camp(monkeypatch, readings=[RAMS, Reading(UNKNOWN)])
    assert _run(*camp) == SKIP
    camp[0].catch.assert_not_called()


def test_no_guard_in_view_leaves_the_ordinary_approach_to_go_on(monkeypatch):
    camp = _camp(monkeypatch)
    assert _run(*camp) is None
    camp[0].catch.assert_not_called()
    camp[0].follower_set.assert_not_called()
    camp_catch.special_near.assert_not_called()


def test_a_fight_or_a_popup_is_no_place_for_star_link(monkeypatch):
    camp = _camp(monkeypatch, readings=[RAMS] * 2, results=['caught'])
    ui = camp[0]
    ui.is_field_combat = lambda: True
    assert _run(*camp) == SKIP
    ui.catch.assert_not_called()
    ui.field_fight.assert_not_called()


def test_plateless_guards_are_swept_for_by_their_rate(monkeypatch):
    # PL20281: 啵啵丁 has no card icon on its plate.
    camp = _camp(monkeypatch, pl=20281, readings=[Reading(CONFIRMED, ((500357, 40, 600, 200, 16),))] * 2,
                 results=['caught'], chest=lambda caught: OPEN if caught else SEALED)
    assert _run(*camp) == DONE
    assert camp[0].catch.call_args.kwargs == {'card': 'cheapest', 'reserve': 5, 'throws': 3, 'step_up': False,
                                              'wanted': (KiboSpecies.find('啵啵丁'),),
                                              'sweep': wild_fly_sweep, 'use_plates': False}


def test_the_sweep_goes_for_every_guard_of_the_camp_whichever_tags_were_read(monkeypatch):
    # Only one of the two species read
    camp = _camp(monkeypatch, readings=[Reading(CONFIRMED, RAMS.guards[:1])] * 2, results=['caught'],
                 chest=lambda caught: OPEN if caught else SEALED)
    assert _run(*camp) == DONE
    assert [kibo.id for kibo in camp[0].catch.call_args.kwargs['wanted']] == [500038, 500039]
    # And none is missing in the tables at any camp
    rosters = [camp_roster.camp_roster(minigame_spec(pl)) for pl in camp_roster._BY_ID]
    assert all(set(roster.species) <= set(KiboSpecies.instances) for roster in rosters if roster and roster.catchable)


def test_only_the_fourteen_passive_camps_left_take_the_catch_path(monkeypatch):
    passive = [pl for pl in (10168, 10311, 20281, 20283, 20286, 20288, 20289, 20290, 20291, 20297, 20298, 20307,
                             20313, 20315, 20316) if camp_roster.camp_roster(minigame_spec(pl)).passive]
    assert len(passive) == 14 and 20286 not in passive
    # Members of each group as in world_enemy_group.enemyList: 长尾啾 comes in a pair.
    assert {pl: camp_roster.camp_roster(minigame_spec(pl)).members for pl in passive if pl in (20291, 10311)} == {
        20291: 2, 10311: 3}
    # Monster camps and the bat camp with a chasing member keep their fights.
    for pl in (10234, 20286, 20300):
        assert not camp_roster.camp_roster(minigame_spec(pl)).passive


@pytest.mark.parametrize('catch', [False, True])
@pytest.mark.parametrize('pl', [10311, 20288, 20286, 10234, 20300])
def test_clear_camp_hands_kibo_camps_to_the_defeat_path_and_the_catch_path_only_when_on(monkeypatch, pl, catch):
    from tasks.explore.minigames import camp_defeat

    spec = minigame_spec(pl)
    ui = SimpleNamespace(_mg_dismount=Mock())
    seen = []
    monkeypatch.setattr(camp_catch, 'CATCH_GUARDS', catch)
    monkeypatch.setattr(camp_catch, 'catch_camp_guards',
                        lambda ui, spec, roster, reward, guard, deadline: seen.append(('catch', roster.kind)) or SKIP)
    monkeypatch.setattr(camp_defeat, 'defeat_camp_guards',
                        lambda ui, spec, roster, reward, guard, deadline: seen.append(('defeat', roster.kind)) or SKIP)
    monkeypatch.setattr(camps, '_arrival_bars', lambda *a: False)
    monkeypatch.setattr(camps, '_observe', lambda *a, **k: (FAILED, None))
    outcome = camps.clear_camp(ui, spec)
    kind = camp_roster.camp_roster(spec).kind
    if pl in (10234, 20300):
        assert seen == [] and outcome == FAILED
    elif catch:
        assert seen == [('catch', kind)]
    else:
        assert seen == [('defeat', kind)] and outcome == SKIP


def test_20286_chaser_that_attacks_first_is_left_to_the_fight(monkeypatch):
    camp = _camp(monkeypatch, pl=20286, readings=[RAMS] * 2, results=['caught'])
    ui = camp[0]
    ui.is_field_combat = lambda: True
    assert _run(*camp) is None
    ui.catch.assert_not_called()
    # A passive camp in the same state is left alone.
    camp = _camp(monkeypatch, pl=20288, readings=[RAMS] * 2, results=['caught'])
    camp[0].is_field_combat = lambda: True
    assert _run(*camp) == SKIP


class _Census:
    rows = []

    def __init__(self, file):
        self.saved = False

    def add(self, plane, kind, position, now=None, ref=0):
        _Census.rows.append((plane, kind, tuple(position)))

    def save(self):
        _Census.rows.append('saved')


def _bigmap(monkeypatch, markers=(), census=None, opens=True, covered=True, located=True):
    """
    Args:
        located (bool): If the map was seen to its end
    """
    from tasks.stroll import census as module

    _Census.rows = []
    monkeypatch.setattr(module, 'Census', _Census)
    ui = SimpleNamespace(config='camp_test', ui_goto_main=Mock())
    ui.field_special_kibo = lambda: census
    ui.bigmap_plane_set = Mock(return_value=opens)
    # That of an earlier visit of the map is still there if this one was not located
    ui.view = SimpleNamespace(contains=lambda x, z, area: covered)
    ui.bigmap_markers_all = Mock(return_value=(list(markers), located))
    return ui


def _marker(kind, position):
    return SimpleNamespace(kind=SimpleNamespace(id=kind), position=position)


def test_special_marker_on_the_big_map_near_the_guards_is_recorded_and_ends_the_visit(monkeypatch):
    spec = minigame_spec(20288)
    guard = spec.object_world_pos(spec.objects_by_spawner(99010)[0])
    near, far = (guard[0] + 25., guard[1]), (guard[0] + 60., guard[1])
    ui = _bigmap(monkeypatch, [_marker(92, near), _marker(97, far), _marker(1, guard[:2])])
    assert camp_catch.special_near(ui, spec, guard) == 'special_kibo marker within 40 m'
    assert _Census.rows == [(101000, 'special_kibo', near), (101000, 'rare_kibo', far), 'saved']
    ui.ui_goto_main.assert_called()
    # A rare kibo 60 m away is recorded, the camp is still free.
    ui = _bigmap(monkeypatch, [_marker(97, far)])
    assert camp_catch.special_near(ui, spec, guard) is None


def test_the_look_for_a_special_kibo_compares_only_what_may_be_one_with_every_icon(monkeypatch):
    """
    JP 12-27 08:25:55 PL10307: 37 s on the big map, 7 to 10 s for each picture with every marker compared. A search for
    the kibo markers finds the same ones (tests/map/test_markers.py), .4 s a picture
    """
    from tasks.map.keywords import MapMarkerType
    from tasks.stroll.census import KIBO_KINDS

    spec = minigame_spec(20288)
    ui = _bigmap(monkeypatch)
    assert camp_catch.special_near(ui, spec, spec.object_world_pos(spec.objects_by_spawner(99010)[0])) is None
    finder = ui.bigmap_markers_all.call_args.args[0]
    kinds = [MapMarkerType.find(kind) for kind in KIBO_KINDS]
    assert {icon.file for icon in finder.wanted} == {file for kind in kinds for file in kind.icon_files if file}
    # Named by the best of all types
    assert len(finder.icons) > 20 * len(finder.wanted)


@pytest.mark.parametrize('case', ['census', 'closed', 'uncovered', 'unlocated'])
def test_a_census_row_or_a_big_map_that_does_not_show_the_camp_ends_the_visit(monkeypatch, case):
    spec = minigame_spec(20288)
    guard = spec.object_world_pos(spec.objects_by_spawner(99010)[0])
    ui = _bigmap(monkeypatch, [_marker(92, (guard[0] + 60., guard[1]))], opens=case != 'closed',
                 census=('special_kibo', 1., 2., 0) if case == 'census' else None, covered=case != 'uncovered',
                 located=case != 'unlocated')
    assert camp_catch.special_near(ui, spec, guard)
    # One that was seen is recorded, also by a look that was not finished
    assert len(_Census.rows) == (2 if case in ('uncovered', 'unlocated') else 0)
    if case == 'census':
        ui.bigmap_plane_set.assert_not_called()


class _Reader:
    """Gives the readings one after the other, `reads` is where it looked"""

    def __init__(self, *readings):
        self.readings = list(readings)
        self.reads = []
        self.previous = None

    def reset(self, guards=()):
        self.previous = guards or None

    def observe(self, image, parts=()):
        reading = self.readings.pop(0)
        self.reads.append(list(parts))
        self.previous = reading.guards or None
        return reading


@pytest.fixture
def field(monkeypatch):
    """A ui on the main page, with .plates in view and .word above them"""
    ui = SimpleNamespace(device=SimpleNamespace(image=None), is_in_main=lambda: True, appear=lambda *a, **k: False,
                         is_field_combat=lambda: False, is_combo=lambda: False, is_auto_fighting=lambda: False,
                         loop=lambda **kw: range(6), plates=[], word='', _mg_settle=Mock())
    ui.joystick = SimpleNamespace(camera_turn=Mock(return_value=True))
    ui.field_kibo_plates = ui.field_plates_shown = lambda: ui.plates
    monkeypatch.setattr(camp_catch, 'enemy_bars', lambda image: [])
    monkeypatch.setattr(camp_catch, 'plate_word', lambda image, plate: ui.word)
    monkeypatch.setattr(camp_catch, 'plate_scale', lambda image, plate: plate.scale)
    return ui


PENDING_RAMS = Reading(PENDING, RAMS.guards)


def test_read_guards_needs_a_tag_for_every_plate_and_two_empty_views(field):
    ui = field
    assert camp_catch.read_guards(ui, _Reader(PENDING_RAMS, RAMS)) == RAMS
    assert camp_catch.read_guards(ui, _Reader(Reading(EMPTY), Reading(EMPTY))).status == EMPTY
    # PL10311: the icon of the Lv.22 plate right of its tag. A plate elsewhere has no tag: not a known guard.
    ui.plates = [KiboPlate((930, 176), .8)]
    assert camp_catch.read_guards(ui, _Reader(PENDING_RAMS, RAMS)) == RAMS
    # The name of a guard, and SPECIAL above it or something that may be it: a 闪光 one has the plain name
    for ui.word in ('special', 'word'):
        assert camp_catch.read_guards(ui, _Reader(*[RAMS] * 6)).status == UNKNOWN
    ui.word = ''
    ui.plates.append(KiboPlate((300, 500), .8))
    assert camp_catch.read_guards(ui, _Reader(*[RAMS] * 6)).status == UNKNOWN


def test_the_second_look_reads_only_the_plates(field):
    field.plates = [KiboPlate((930, 176), .8, scale=1.4), KiboPlate((560, 185), .8, scale=1.)]
    reader = _Reader(PENDING_RAMS, RAMS)
    assert camp_catch.read_guards(field, reader) == RAMS
    # First the whole field, then around each plate, also the one that is no guard's
    assert reader.reads == [[], [plate_part((930, 176), 1.4), plate_part((560, 185), 1.)]]
    # Of guards that were in view since they were confirmed one more look is the second one
    reader = _Reader(RAMS)
    assert camp_catch.read_guards(field, reader, known=RAMS.guards) == RAMS
    assert len(reader.reads) == 1 and len(reader.reads[0]) == 2
    # No plate is found, the whole field is read
    field.plates = []
    reader = _Reader(RAMS)
    assert camp_catch.read_guards(field, reader, known=RAMS.guards) == RAMS and reader.reads == [[]]


@pytest.mark.parametrize('tags', [
    # The part beside the guard gave nothing, or a level without a name
    ((869, 165, 21),), ((869, 165, 21), (260, 495, 17))])
def test_a_plate_that_names_nobody_beside_the_guard_is_read_with_the_whole_field(field, tags):
    """
    audit 12-27: with a guard read, the other plate was left out by the gate of a running challenge, and the one look at
    the parts confirmed. It may be a special kibo that crosses his way
    """
    field.plates = [KiboPlate((930, 176), .8, scale=1.4), KiboPlate((310, 505), .8, scale=1.)]
    # What the gate leaves of them
    field.field_kibo_plates = lambda: field.plates[:1]
    one = Reading(CONFIRMED, RAMS.guards[:1], tags)
    reader = _Reader(one, Reading(PENDING, one.guards), Reading(EMPTY), Reading(EMPTY))
    assert camp_catch.read_guards(field, reader, known=RAMS.guards).status == EMPTY
    assert len(reader.reads[0]) == 2 and reader.reads[1:] == [[]] * 3
    # Read on the whole field twice it passes as before: a glow taken for a plate blocks nobody
    reader = _Reader(one, Reading(PENDING, one.guards), one)
    assert camp_catch.read_guards(field, reader, known=RAMS.guards) == one
    assert len(reader.reads[0]) == 2 and reader.reads[1:] == [[], []]
    # As the second look of a reading that began with the whole field
    reader = _Reader(Reading(PENDING, one.guards), one, Reading(PENDING, one.guards), one)
    assert camp_catch.read_guards(field, reader) == one
    assert [len(read) for read in reader.reads] == [0, 2, 0, 0]


def test_a_guard_seen_once_is_somebody(field):
    field._mg_nobody = None
    assert camp_catch.read_guards(field, _Reader(PENDING_RAMS, Reading(EMPTY), Reading(EMPTY))).status == EMPTY
    assert field._mg_nobody is False
    field._mg_nobody = None
    camp_catch.read_guards(field, _Reader(Reading(EMPTY), Reading(EMPTY)))
    assert field._mg_nobody is None


def test_a_plate_behind_the_buttons_is_turned_to(field):
    # JP 12-27 08:27:46 PL10307: the guard's plate at x 1090, behind the buttons, was read again for 14 s
    hidden = Reading(UNKNOWN, tags=((1040, 100, 19),))
    reader = _Reader(hidden, PENDING_RAMS, RAMS)
    assert camp_catch.read_guards(field, reader) == RAMS
    field.joystick.camera_turn.assert_called_once()
    assert field.joystick.camera_turn.call_args.args[0] > 30.
    # One that no view shows ends the reading
    field.joystick.camera_turn.reset_mock()
    assert camp_catch.read_guards(field, _Reader(*[hidden] * 6)).status == UNKNOWN
    assert field.joystick.camera_turn.call_count == camp_catch.UNREAD_TURNS


@pytest.mark.parametrize('special', [False, True])
def test_20307_arrival_lets_its_deer_plates_through_to_the_catch_path(monkeypatch, special):
    from tasks.explore.minigames import camp_chest

    spec = minigame_spec(20307)
    ui = SimpleNamespace(device=SimpleNamespace(image=np.zeros((720, 1280, 3), np.uint8)), is_in_main=lambda: True,
                         appear=lambda *a, **k: False, _mg_is_challenge_hud=lambda: False, is_mounted=lambda: False,
                         is_flying=lambda: False, _mg_dismount=Mock(), field_kibo_plates=lambda: [object()],
                         field_special_kibo=lambda: ('special_kibo', 0., 0., 0) if special else None)
    monkeypatch.setattr(camp_chest, '_saddle_colour', lambda image: 'white')
    reward = spec.object_world_pos(spec.objects_by_spawner(50030)[0])
    # 棕木鹿 plates at the chest: the catch path reads them. A special kibo near still ends the arrival.
    assert camp_chest.prepare_camp_arrival(ui, spec, reward, catchable=True) == (SKIP if special else None)
    assert camp_chest.prepare_camp_arrival(ui, spec, reward) == SKIP


def test_unreadable_far_tags_take_a_walk_towards_the_passive_spawn_first(monkeypatch):
    # PL20313 16:59: 啵啵丁 read as 吸版丁 from 20 m. Its spawn is 4.9 m from the chest.
    tags = Reading(CONFIRMED, ((500357, 56, 620, 255, 21),))
    camp = _camp(monkeypatch, pl=20313, readings=[Reading(UNKNOWN), tags, tags], results=['caught'],
                 chest=lambda caught: OPEN if caught else SEALED)
    ui, spec, _, _, guard = camp
    assert _run(*camp) == DONE
    ui._mg_move_to.assert_called_once_with(spec.plane, guard, threshold=camp_catch.CLOSE_ENOUGH, speed='walk',
                                           allow_fly=False, timeout=10.)
    # Two walks at most, then the unknown tag ends the visit.
    camp = _camp(monkeypatch, pl=20313, readings=[Reading(UNKNOWN)] * 3, results=['caught'])
    assert _run(*camp) == SKIP
    assert camp[0]._mg_move_to.call_count == 2 and not camp[0].catch.called
