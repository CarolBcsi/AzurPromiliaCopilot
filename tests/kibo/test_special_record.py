"""
The place of a special kibo that was seen and not caught. Live 12-24: seen 23:08, the walk ended as stuck at 23:14, the
game was started again at 23:19, and nothing knew of it. It still stood there at 23:42.
"""
import time

import pytest

from module.config.config import Config
from module.exception import GameStuckError, RequestHumanTakeover
from tasks.kibo import special
from tasks.kibo.marker import SpecialMarker
from tasks.kibo.special import SpecialSight
from tasks.kibo.special_catch import SpecialKiboCatch, SpecialSeen
from tasks.kibo.special_record import PLACE_SECONDS, PLACE_TRIES, PLACE_WAIT, SpecialPlaces
from tasks.map.world.world import World
from tests.kibo.test_special import Catcher, Device, tracker

VALLEY = 100000
SPOT = (710., -128.)


class File:
    """ConfigFile in memory"""

    def __init__(self):
        self.data = None

    def exists(self):
        return self.data is not None

    def load(self):
        return self.data

    def save(self, data):
        self.data = data


@pytest.fixture
def file(monkeypatch):
    kept = File()
    monkeypatch.setattr(SpecialPlaces, 'for_config', classmethod(lambda cls, config: cls(kept)))
    monkeypatch.setattr(special, '_LEFT', [])
    return kept


@pytest.fixture
def config():
    return Config('template')


def write(file, now=None, tries=0, position=SPOT):
    places = SpecialPlaces(file)
    row = places.add(VALLEY, position, now=now)
    row['tries'] = tries
    places.save(now=now)
    return row


class TestPlaces:
    def test_kept_over_a_restart(self, file):
        write(file, now=1000.)
        row = SpecialPlaces(file).due(now=1000. + PLACE_WAIT)
        assert (row['plane'], row['x'], row['z'], row['tries']) == (VALLEY, *SPOT, 0)
        # How long one stays nobody knows, a day at most counts
        assert SpecialPlaces(file).due(now=1000. + PLACE_SECONDS) is None

    def test_a_limited_number_of_tries(self, file):
        write(file, now=1000.)
        now, tries = 1000., 0
        while (row := (places := SpecialPlaces(file)).due(now=now)) is not None:
            places.count(row, now=now)
            places.save(now=now)
            assert SpecialPlaces(file).due(now=now + PLACE_WAIT - 1) is None
            now, tries = now + PLACE_WAIT, tries + 1
        assert tries == PLACE_TRIES

    def test_the_same_one_seen_again(self, file):
        # It walks: no new tries for it, its new place
        write(file, now=1000., tries=2)
        places = SpecialPlaces(file)
        assert places.add(VALLEY, (SPOT[0] + 40, SPOT[1]), now=1500.)['tries'] == 2 and len(places.places) == 1
        assert places.add(VALLEY, (SPOT[0] + 200, SPOT[1]), now=1500.)['tries'] == 0 and len(places.places) == 2
        # The day after it is another one
        assert places.add(VALLEY, (SPOT[0] + 40, SPOT[1]), now=1500. + PLACE_SECONDS)['tries'] == 0

    def test_its_height_stays(self, file):
        places = SpecialPlaces(file)
        assert places.add(VALLEY, SPOT)['y'] is None
        assert places.add(VALLEY, SPOT, y=304.86)['y'] == 304.9
        assert places.add(VALLEY, SPOT)['y'] == 304.9
        places.save()
        assert SpecialPlaces(file).places[0]['y'] == 304.9

    def test_out_of_reach_one_more_try(self, file):
        places = SpecialPlaces(file)
        row = places.add(VALLEY, SPOT)
        places.count(row, now=time.time() - PLACE_WAIT)
        places.last_try(row)
        assert places.due() is row
        places.count(row, now=time.time() - PLACE_WAIT)
        assert places.due() is None
        places.last_try(row)
        assert row['tries'] == PLACE_TRIES

    def test_place_unknown(self, file):
        assert SpecialPlaces(file).add(VALLEY, None) is None and SpecialPlaces(file).add(0, SPOT) is None

    def test_the_template_is_not_written(self, config):
        places = SpecialPlaces.for_config(config)
        assert places.readonly and not places.places


class TestGoBack:
    @pytest.fixture
    def world(self, config, monkeypatch):
        main = World(config, device=Device())
        main.__dict__['minimap'] = tracker()
        main.ran = []
        monkeypatch.setattr(SpecialKiboCatch, 'special_back', lambda self, row: main.ran.append(row) or 'left')
        monkeypatch.setattr(World.__mro__[1], 'teleport', lambda self, node: main.ran.append('teleport') or True,
                            raising=False)
        return main

    def test_once_per_task(self, file, world):
        write(file)
        world.special_go_back()
        world.special_go_back()
        assert [(row['x'], row['z']) for row in world.ran] == [SPOT]

    def test_nothing_is_known(self, file, world):
        world.special_go_back()
        assert not world.ran

    @pytest.mark.parametrize('choice', ['notify', 'wait'])
    def test_only_where_the_player_wants_it_caught(self, file, config, world, choice):
        write(file)
        config.SpecialKibo.OffColor = config.SpecialKibo.Flash = config.SpecialKibo.StarColor = choice
        world.special_go_back()
        assert not world.ran

    def test_not_from_a_challenge(self, file, world):
        write(file)
        with world.special_watch_off():
            world.special_go_back()
        assert not world.ran

    def test_the_reaction_does_not_send_itself(self, file, config):
        write(file)
        main = Catcher(config)
        main.special_back = lambda row: pytest.fail('back from within')
        main.special_go_back()


class TestBack:
    """SpecialKiboCatch.special_back"""

    @pytest.fixture
    def main(self, file, config, monkeypatch):
        main = Catcher(config, name='星彩椒鸡', results=['caught'])
        main.ways, main.ran = [], []
        main.kibo_goto = lambda plane, place, **kwargs: main.ways.append(place)
        main.special_run = lambda sight, counted=False: main.ran.append((sight, counted)) or 'caught'
        return main

    SIGHT = SpecialSight(SpecialMarker((640, 300), 30), VALLEY, SPOT, 0.)

    def test_seen_on_the_way(self, file, main):
        def goto(plane, place, **kwargs):
            assert main.SPECIAL_WATCH
            raise SpecialSeen(self.SIGHT)

        main.kibo_goto = goto
        special.special_left_add(VALLEY, SPOT)
        assert main.special_back(write(file)) == 'caught' and main.ran == [(self.SIGHT, True)]
        assert SpecialPlaces(file).places[0]['tries'] == 1 and not main.SPECIAL_WATCH
        # One that was left a while ago is tried again
        assert not special.is_special_left(VALLEY, SPOT)

    @pytest.mark.parametrize('result', ['left', 'caught'])
    def test_the_limits_of_the_player_count_once(self, file, main, result):
        """The walks of the same task see it again: as many cards once more, if it was not left"""
        main.special_check = lambda sight: self.SIGHT
        main.special_run = lambda sight, counted=False: setattr(main, '_special_at', (800., -128.)) or result
        assert main.special_back(write(file)) == result
        for place in (SPOT, (800., -128.)):
            assert special.is_special_left(VALLEY, place) == (result == 'left')

    @pytest.mark.parametrize('there, kept', [(False, True), (True, False)])
    def test_not_seen(self, file, main, there, kept):
        def check(sight):
            assert sight.position == SPOT
            main._special_not_there = there

        main.special_check = check
        assert main.special_back(write(file)) == ('left' if kept else 'gone')
        assert len(SpecialPlaces(file).places) == kept and not main.ran

    @pytest.mark.parametrize('off, ways', [(10., 1), (80., 2)])
    def test_no_way_to_its_layer(self, file, main, off, ways):
        """On its map or not: once more to that place, on whatever ground"""
        def goto(plane, place, height=None, **kwargs):
            main.ways.append(height)
            main.minimap.plane, main.minimap.position = VALLEY, (SPOT[0] + off, SPOT[1])

        main.kibo_goto, main.special_check = goto, lambda sight: None
        main.special_layer_start = lambda plane, place, height, metres: (metres, True)
        main.special_back({**write(file), 'y': 304.})
        assert main.ways == [304., None][:ways]

    def test_an_error_on_the_way_is_a_try(self, file, main):
        def goto(plane, place, **kwargs):
            raise GameStuckError('Wait too long')

        main.kibo_goto = goto
        with pytest.raises(GameStuckError):
            main.special_back(write(file))
        assert SpecialPlaces(file).places[0]['tries'] == 1 and not main.SPECIAL_WATCH


class TestRun:
    def run(self, file, config, results=('caught',), name='星彩椒鸡', approach=None, special_at=(130., 120.)):
        main = Catcher(config, name=name, results=results)
        near = main.special_approach

        def way(position=None, around=False):
            # Written down before the way: whatever happens on it
            assert [row['tries'] for row in SpecialPlaces(file).places] == [1]
            main._special_at = special_at
            return near(position, around) if approach is None else approach()

        main.special_approach = way
        return main

    def test_caught(self, file, config):
        assert self.run(file, config).special_run() == 'caught'
        assert SpecialPlaces(file).places == []

    def test_a_failed_task_does_not_end_it(self, file, config):
        def stuck():
            raise GameStuckError('Wait too long')

        with pytest.raises(GameStuckError):
            self.run(file, config, approach=stuck).special_run()
        row, = SpecialPlaces(file).places
        # Where it was found to be, not where she was
        assert (row['x'], row['z'], row['tries']) == (130., 120., 1)

    @pytest.mark.parametrize('floats, tries', [(True, 2), (False, 1)])
    def test_its_layer_is_kept(self, file, config, floats, tries):
        main = self.run(file, config)
        main.special_catch = lambda marker, kind: 'knocked'
        way = main.special_approach

        def layer(position=None, around=False):
            main._special_y, main._special_floats = 304.9, floats
            return way(position, around)

        main.special_approach = layer
        assert main.special_run() == 'left'
        row, = SpecialPlaces(file).places
        assert (row['y'], row['tries']) == (304.9, tries)

    def test_no_card_is_no_better_the_next_time(self, file, config):
        assert self.run(file, config, results=['no_card']).special_run() == 'left'
        assert SpecialPlaces(file).places == []

    def test_the_player_takes_over(self, file, config):
        config.SpecialKibo.StarColor = 'wait'
        with pytest.raises(RequestHumanTakeover):
            self.run(file, config).special_run()
        assert SpecialPlaces(file).places == []

    def test_gone_from_its_known_place(self, file, config):
        main = self.run(file, config, approach=lambda: None)
        main.special_gone = lambda: True
        assert main.special_run() == 'left' and SpecialPlaces(file).places == []

    def test_only_a_message(self, file, config):
        config.SpecialKibo.OffColor = config.SpecialKibo.Flash = config.SpecialKibo.StarColor = 'notify'
        main = Catcher(config)
        main.special_face = lambda: None
        assert main.special_run() == 'left' and SpecialPlaces(file).places == []
