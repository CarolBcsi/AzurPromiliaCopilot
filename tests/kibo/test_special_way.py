"""
The own kibo is away before the first step of any way to a special kibo, and no way comes nearer to it than its end.
12-26 07:10:20: 34 m asked for, landed 6 m from a 星彩 elite, and the own kibo was put away 25 s later.
"""
from types import SimpleNamespace

import pytest

from tasks.kibo import special
from tasks.kibo.kibo import FOLLOWER_READ
from tasks.kibo.special_catch import CATCH_METRES, CHECK_METRES, SpecialKiboCatch
from tasks.kibo.special_record import elite_at
from tasks.kibo.special_way import ELITE_LANDING, ELITE_METRES, FOLLOWER_METRES
from tasks.map.bigmap.bigmap import BigMap
from tasks.map.control.control import MapControl
from tasks.map.control.state import NavState
from tasks.map.control.waypoint import KeepOff, Waypoint
from tasks.map.world.world import World
from tests.kibo.test_special_approach import Place, on_the_minimap  # noqa: F401

# 蓝羽西格尼, as the row of 12-26 had its place, and a kibo with nobody near
ELITE, ROW, ALONE = (19.61, 308.78), (19.3, 311.9), (300., 700.)


class Way(Place):
    """
    Args:
        states (list[str]): What the button of the own kibo shows in turn, the last one stays. 'out' ends with a tap
        obeys (int): Taps until it goes, None: never
    """
    def __init__(self, states=('out',), obeys=1, kibo=(*ALONE, 0.)):
        super().__init__(kibo)
        self.states, self.obeys, self.log = list(states), obeys, []
        self.kibo_follower_was_out = None
        self.special_way_begin()

    def follower_state(self):
        return self.states.pop(0) if len(self.states) > 1 else self.states[0]

    def follower_may_come(self):
        return True

    kibo_follower_away = SpecialKiboCatch.kibo_follower_away
    goto = SpecialKiboCatch.goto
    world_goto = SpecialKiboCatch.world_goto


@pytest.fixture(autouse=True)
def walks(monkeypatch, on_the_minimap):  # noqa: F811
    """The walk itself: written down with what the button would have shown, and the distance it keeps"""
    monkeypatch.setattr(special, '_FOLLOWER_DUE', [])

    def goto(self, *waypoints):
        self.log.append((self.states[0], waypoints[-1].keep_off))
        return ['arrive'] * len(waypoints)

    def follower_set(self, out):
        self.log.append('out' if out else 'away')
        if not out and self.obeys is not None:
            self.obeys -= 1
            if self.obeys <= 0:
                self.states = ['away']

    def teleport(self, teleport):
        self.log.append('teleport')
        self.states, self.obeys = ['out'], 1
        return True

    monkeypatch.setattr(MapControl, 'goto', goto)
    monkeypatch.setattr(NavState, 'follower_set', follower_set)
    monkeypatch.setattr(BigMap, 'teleport', teleport)


class TestOwnKibo:
    END = Waypoint(ALONE, threshold=2.)

    def test_away_before_the_first_step(self):
        main = Way()
        assert main.goto((1., 1.), self.END) == ['arrive'] * 2
        assert main.log == ['away', ('away', None)] and main.kibo_follower_was_out
        # Not looked for again
        assert main.goto(self.END) == ['arrive'] and main.log[2:] == [('away', None)]

    def test_a_teleport_brings_it_out(self):
        main = Way(['away'])
        main.goto(self.END)
        main.teleport(None)
        main.goto(self.END)
        assert main.log == [('away', None), 'teleport', 'away', ('away', None)]

    def test_so_does_a_revive(self, monkeypatch):
        monkeypatch.setattr(World, 'handle_world_dead', lambda self: True)
        main = Way(['away'])
        main.goto(self.END)
        assert main.handle_world_dead()
        # Not to be read over a bright scene: that it was away before says nothing now
        main.states = ['', '', '', 'out']
        main.goto(self.END)
        assert main.log[1:] == ['away', ('away', None)]

    def test_it_does_not_go_away(self):
        main = Way(obeys=None)
        main._special_at = ALONE
        assert main.goto((1., 1.), self.END) == ['arrive', 'follower']
        steps = [step for step in main.log if step != 'away']
        assert steps == [('out', KeepOff(ALONE, FOLLOWER_METRES, FOLLOWER_METRES + 3., or_land=False))]

    def test_it_goes_away_farther_on(self):
        main = Way(obeys=5)
        main._special_at = ALONE
        assert main.goto((1., 1.), self.END) == ['arrive'] * 2
        (first, far), (then, near) = [step for step in main.log if step != 'away']
        assert (first, far.metres, then, near) == ('out', FOLLOWER_METRES, 'away', None)

    def test_the_way_ends_before(self, monkeypatch):
        monkeypatch.setattr(MapControl, 'goto', lambda self, *waypoints: ['stuck'])
        assert Way(obeys=None).goto(self.END) == ['stuck']

    def test_unread_for_a_moment(self):
        main = Way(['away'])
        main.goto(self.END)
        main.states = ['']
        assert main.goto(self.END) == ['arrive'] and not main.turns

    def test_it_came_out_again(self):
        """After a catch it is let out, and the next place to go to is a walk away. Its button is not readable then"""
        main = Way(['away'])
        main.goto(self.END)
        main.follower_set(True)
        main.states = ['', '', '', 'out']
        main.goto(self.END)
        assert main.log == [('away', None), 'out', 'away', ('away', None)]

    def test_read_by_another_task(self):
        """The farm puts it away as well: this player has that button"""
        main = Way(['out'])
        main.kibo_follower_away()
        main.states, main.obeys = [''], None
        assert Way(['']).goto(self.END) == ['follower']

    def test_a_player_without_that_button(self):
        """As before: one look more, not no special kibo at all"""
        main = Way([''])
        assert main.goto(self.END) == ['arrive'] and main.goto(self.END) == ['arrive']
        assert main.log == [('', None)] * 2 and len(main.turns) == 3
        # It was read an hour ago: it is there
        FOLLOWER_READ[:] = [True]
        assert Way(['']).goto(self.END) == ['follower']

    def test_the_walks_of_a_search_are_as_they_were(self):
        """KiboRare has the ways of a catch and looks for its own ones: not known where, nor if there is one"""
        main = Way()
        main.special_follower_back(over=False)
        main.goto(Waypoint(ALONE, threshold=90.))
        assert main.log == [('out', None)]

    @pytest.mark.parametrize('name', ['_special_flees', '_rare'])
    def test_out_of_a_fight_and_for_a_rare_one_it_goes_at_once(self, name):
        main = Way()
        setattr(main, name, True)
        main.goto(Waypoint(ALONE, threshold=50.))
        assert main.log == [('out', None)]

    def test_nothing_is_thrown_beside_it(self, monkeypatch):
        main, reports = Way(obeys=None), []
        main.special_report = lambda status, kind, action, plane=None: reports.append(action[0])
        main.special_place_keep = main.special_catch = lambda *args, **kwargs: None
        main.special_approach = lambda *args, **kwargs: pytest.fail('went to it')
        monkeypatch.setattr('tasks.kibo.special_catch.kibo_box_is_full', lambda config: False)
        assert main.special_run() == 'left' and main._special_end == 'follower' and '收不回来' in reports[-1]


class TestWayBack:
    """special_back_way() with the ways of World, whatever they start with"""
    @pytest.mark.parametrize('start, steps', [
        ('walk', ['away']), ('teleport', ['teleport', 'away'])])
    def test_away_before_the_first_step(self, monkeypatch, start, steps):
        main = Way()
        main.at = main.minimap.position = (87., 316.8)
        path = SimpleNamespace(reason='', points=[(60., 310.), ROW])

        def world_start(plane, position, here, **kwargs):
            if start == 'teleport':
                main.teleport(None)
            return SimpleNamespace(kind=start, path=path, teleport=SimpleNamespace(landing=(87., 316.8)))

        plane = SimpleNamespace(id=101000)
        monkeypatch.setattr(World, 'world_position', lambda self, **kwargs: (plane, self.at))
        monkeypatch.setattr(World, 'world_is_held', lambda self: False)
        main.world_start, main.special_check = world_start, lambda sight: None
        assert main.special_back_way(dict(plane=101000, x=ROW[0], z=ROW[1], y=257.)) is None
        assert main.log[:-1] == steps
        state, keep = main.log[-1]
        assert state == 'away' and keep.position == ELITE and keep.metres >= ELITE_METRES
        assert keep.landing >= ELITE_LANDING and not keep.or_land

    @pytest.mark.parametrize('found, hidden, comes', [
        (None, False, 'out'), (None, True, None), ('marker', False, None)])
    def test_out_again_after_a_look_that_found_nothing(self, monkeypatch, found, hidden, comes):
        """One seen for one look on a walk of another task"""
        main = Way()
        main.at = main.minimap.position = (100., 100.)
        sight = special.SpecialSight(None, 101000, (100., 100.), None, on_minimap=(100., 160.))
        looks = [None, sight if found else None]

        def look():
            if len(looks) == 1:
                main.is_special_hidden = lambda: hidden
            return looks.pop(0)

        def arrive(self, *waypoints):
            main.at = main.minimap.position = (100., 115.)
            return ['arrive']

        main.special_check_look = look
        main.kibo_goto = lambda plane, place, **kwargs: main.goto(Waypoint(place, threshold=CHECK_METRES))
        monkeypatch.setattr(MapControl, 'goto', arrive)
        assert main.special_check(sight) is (sight if found else None)
        assert main.log == ['away', *([comes] if comes else [])]
        # Else after the next teleport, or by the one that catches it
        assert bool(special._FOLLOWER_DUE) == (comes is None)


class TestDistance:
    @pytest.mark.parametrize('threshold, keep', [
        (2., None), (5., None), (CATCH_METRES, 10.), (17., 17.), (CHECK_METRES, 50.)])
    def test_the_end_of_the_way_counts_for_all_of_it(self, threshold, keep):
        main = Way(['away'])
        main.goto(Waypoint(ALONE, threshold=threshold))
        assert main.log[-1][1] == (None if keep is None else KeepOff(ALONE, keep, keep + 3.))

    @pytest.mark.parametrize('at', ['_special_at', '_special_to', 'kibo'])
    @pytest.mark.parametrize('threshold', [3., CATCH_METRES, CHECK_METRES])
    def test_the_place_of_an_elite(self, at, threshold):
        main = Way(['away'])
        if at != 'kibo':
            setattr(main, at, ROW)
        main.goto(Waypoint(ROW, threshold=threshold))
        assert main.log[-1][1] == KeepOff(
            ELITE, max(threshold, ELITE_METRES), max(threshold, ELITE_LANDING), or_land=False)
        if at == 'kibo':
            # Only the end of the way tells it
            return
        # To another side of it
        main.goto(Waypoint((60., 308.8), threshold=3.))
        assert main.log[-1][1] == KeepOff(ELITE, ELITE_METRES, ELITE_LANDING, or_land=False)

    @pytest.mark.parametrize('plane, place, name', [
        (101000, ROW, '蓝羽西格尼'), (100000, ROW, None), (101000, (19.6, 325.), None), (101000, None, None)])
    def test_who_stands_there(self, plane, place, name):
        boss = elite_at(plane, place)
        assert (boss.cn if boss else None) == name
