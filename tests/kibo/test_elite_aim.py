"""The aim at the elite of a camp in a fight, where no plate shows: live 12-28 羊面悍狼 between two 咩呜狼"""
import time
from types import SimpleNamespace
from unittest.mock import Mock

import numpy as np
import pytest

from module.config.config_file import ConfigFile
from tasks.combat.enemy import EnemyBar
from tasks.kibo import catch, collect, collector
from tasks.kibo.catch import (
    AIM_GAIN, AIM_GAIN_Y, CROSSHAIR, ELITE_BODY, ELITE_ON, ELITE_TURNS, AimStopped, KiboCatchUI)
from tasks.kibo.collect import (
    ELITE_CARDS, EMPTY_RETRY, MISSED_RETRY, MISSED_VISITS, UNCOUNTED_ELITE, UNCOUNTED_HIDDEN, KiboCollectMixin)
from tasks.kibo.farm import FarmState
from tasks.kibo.keywords import KiboSpecies
from tests.kibo.test_catch import _StubCatchUI, _StubTimer
from tests.kibo.test_collect import _Run, stop
from tests.kibo.test_collector import _Task

RED, WHITE = KiboSpecies.find('羊面悍狼').id, KiboSpecies.find('咩呜狼').id


class _Fight(KiboCatchUI):
    """An elite `x`, `y` px off the crosshair with the finger at 0, its bar 100 px wide. `other`: locked is another one,
    whatever the view"""

    def __init__(self, x, y=0, other=False):
        self.x, self.y, self.other = x, y, other
        self.hold = SimpleNamespace(offset=(0, 0), move=self.move)
        self.moves = []
        self.device = SimpleNamespace(image=np.zeros((720, 1280, 3), np.uint8))

    def move(self, offset, wait=0):
        self.hold.offset = offset
        self.moves.append(offset)

    def aim_screenshot(self):
        pass

    @property
    def off(self):
        return self.x - AIM_GAIN * self.hold.offset[0], self.y - AIM_GAIN_Y * self.hold.offset[1]

    def bars(self, image, star=False):
        assert star, 'star-link mode shows them large'
        x, y = self.off
        return [EnemyBar(round(CROSSHAIR[0] + x - 50), round(CROSSHAIR[1] + y - 100 * ELITE_BODY), 100, 5)] \
            if abs(x) < 500 else []

    def is_target_locked(self):
        return self.other or max(map(abs, self.off)) <= ELITE_ON


@pytest.fixture
def fight(monkeypatch):
    def make(*args, **kwargs):
        ui = _Fight(*args, **kwargs)
        monkeypatch.setattr(catch, 'elite_bars', ui.bars)
        return ui
    monkeypatch.setattr(catch, 'special_fight_plates', lambda image, bars: [])
    monkeypatch.setattr(catch, 'special_markers', lambda image: [])
    return make


class TestAim:
    @pytest.mark.parametrize('x, y', [(0, 0), (300, 40), (-420, -60)])
    def test_under_its_bar(self, fight, x, y):
        # A lock on the way there is on another one
        ui = fight(x, y, other=True)
        assert ui.aim_elite(ui.hold) and max(map(abs, ui.off)) <= ELITE_ON and len(ui.moves) <= 3

    def test_no_lock_under_it(self, fight):
        ui = fight(0)
        ui.is_target_locked = lambda: False
        assert not ui.aim_elite(ui.hold) and len(ui.moves) == 2

    def test_out_of_the_picture(self, fight):
        left, gone = fight(-700), fight(9999)
        assert not gone.aim_elite_find(gone.hold) and [x for x, _ in gone.moves] == list(ELITE_TURNS)
        left = fight(-700)
        assert not left.aim_elite(left.hold) and left.aim_elite_find(left.hold)

    def test_a_pointer_at_the_edge(self, fight, monkeypatch):
        """What fights her out of the picture: that side first"""
        monkeypatch.setattr(catch, 'enemy_pointers', lambda image: [(1147, 390)])
        ui = fight(700)
        assert ui.aim_elite_find(ui.hold) and ui.moves[0][0] == catch.ELITE_POINTER and len(ui.moves) <= 4

    @pytest.mark.parametrize('look', ['special_fight_plates', 'special_markers'])
    def test_a_special_kibo_beside_it(self, fight, monkeypatch, look):
        # The word over a bar, or the marker: its cards are up to its own settings
        ui = fight(0)
        monkeypatch.setattr(catch, look, lambda *args: ['SPECIAL'])
        with pytest.raises(AimStopped) as stopped:
            ui.aim_elite(ui.hold)
        assert stopped.value.hud == 'starlink'

    def test_that_ends_the_aim_without_a_card(self, fight, monkeypatch):
        ui = fight(0)
        monkeypatch.setattr(catch, 'special_fight_plates', lambda *args: ['SPECIAL'])
        ui.hold.release, ui.aim_cancel, ui.aim_frame = Mock(), Mock(), lambda what: None
        ui.aim_hold = lambda: ui.hold
        assert not ui.starlink_aim(goal=1, others=True, elite=True, adsorb=True)
        assert ui.aim_cancel.called and not ui.hold.release.called


class TestCatch:
    @pytest.mark.parametrize('still', [True, False])
    def test_after_a_card_that_came_back(self, monkeypatch, still):
        # Live 12-28 07:54: a lump locked 65 px beside the crosshair, five cards into the bush below it
        monkeypatch.setattr(catch, 'Timer', _StubTimer)
        ui, aims = _StubCatchUI(card_counts=(27,) * 6), []
        aim = ui.starlink_aim
        ui.starlink_aim = lambda **kwargs: aims.append((kwargs.get('centre', False), kwargs['offset'])) or aim(**kwargs)
        assert ui.catch(card='blue', reserve=5, throws=3, still=still) == 'missed' and len(aims) == 3
        assert not aims[0][0]
        assert (aims[1:] == [(True, (0, 0))] * 2) == still

    @pytest.mark.parametrize('counts, most, thrown', [
        # Used up each time, and all of them back
        ((27, 26, 25, 24, 23, 22), 2, 2), ((27,) * 9, 2, 5), ((27, 26, 25), 0, 0), ((27, 26, 25, 24, 23, 22), None, 5)])
    def test_no_more_than_the_cards_of_the_day(self, monkeypatch, counts, most, thrown):
        monkeypatch.setattr(catch, 'Timer', _StubTimer)
        ui = _StubCatchUI(aim_rate=30., card_counts=counts)
        ui.catch(card='blue', reserve=5, throws=5, used_most=most)
        assert len(ui.throws_log) == thrown

    def test_a_sky_that_hides_the_hud(self, monkeypatch):
        # The view is levelled before the world HUD shows: the lost drag is seen there too
        monkeypatch.setattr(catch, 'Timer', _StubTimer)
        ui, lost, seen = _StubCatchUI(), [True, False], []

        def aim(**kwargs):
            ui.aim_cancelled_x, ui.aim_up = True, 80.
            return False

        def level():
            seen.append(ui.aim_up)
            ui.aim_up = 0.
        ui.starlink_aim, ui._level_camera_pitch = aim, level
        ui.is_drag_lost = lambda before: lost.pop(0)
        ui.is_in_main = lambda: not ui.in_starlink and len(seen) == 2
        ui.ui_additional = lambda: False
        assert ui.catch(card='blue', reserve=5) == 'none' and seen == [80., 80.] and not ui.kibo_view_lost

    @pytest.mark.parametrize('lost, drags, stays', [([False], 1, False), ([True, False], 2, False),
                                                    ([True, True], 2, True)])
    def test_a_drag_that_was_lost(self, monkeypatch, lost, drags, stays):
        monkeypatch.setattr(catch, 'Timer', _StubTimer)
        ui, seen = _StubCatchUI(), []

        def aim(**kwargs):
            ui.aim_cancelled_x, ui.aim_up = True, 80.
            return False

        def level():
            seen.append(ui.aim_up)
            ui.aim_up = 0.
        ui.starlink_aim, ui._level_camera_pitch = aim, level
        ui.ui_additional = lambda: False
        ui.is_drag_lost = lambda before: lost.pop(0)
        assert ui.catch(card='blue', reserve=5) == 'none'
        assert seen == [80.] * drags and not lost and ui.kibo_view_lost == stays


@pytest.fixture
def run(tmp_path, monkeypatch):
    run, state = _Run(tmp_path, {}), FarmState()
    monkeypatch.setattr(collect, 'collect_stops', lambda *args, **kwargs: [stop('near', {RED: 1.}, (10., 0.))])
    run.state, run.kibo_collect_state = state, lambda: state
    run.farm_hidden_here = lambda spot: frozenset({RED}) if run.hidden else frozenset()
    run.farm_elites = lambda spot: {RED}
    run.hidden, run.ended = False, 'missed'

    def visit(*args, **kwargs):
        run.kibo_elite_seen, run.kibo_view_lost, run._collect_thrown = run.told
        return run.ended
    run.collect_visit, run.told = visit, (False, False, [])

    def rounds(times):
        waits = []
        for _ in range(times):
            state.ready, state.resync, run.visited = {}, {}, []
            run.kibo_collect({RED}, goal=1, planes=(101000,))
            waits.append(round(state.ready['near'] - time.time()) if run.visited else None)
        return waits
    run.rounds = rounds
    return run


class TestCount:
    def test_an_elite_seen_by_its_name(self, run):
        run.told = True, False, ['hit_failed']
        waits = run.rounds(UNCOUNTED_ELITE + MISSED_VISITS + 1)
        # The camp is back after 600 s
        assert waits == [600] * UNCOUNTED_ELITE + [MISSED_RETRY, EMPTY_RETRY, EMPTY_RETRY, None]
        assert run.collect_closed and not run.collect_again

    @pytest.mark.parametrize('ended, told', [
        ('refunded', (False, False, ['miss_refunded'] * 5)), ('missed', (False, True, []))])
    def test_a_disguised_one(self, run, ended, told):
        run.hidden, run.ended, run.told = True, ended, told
        assert run.rounds(UNCOUNTED_HIDDEN) == [MISSED_RETRY] * UNCOUNTED_HIDDEN
        assert not run.state.missed['near'] and list(run.collect_again) == ['near']
        run.rounds(1)
        assert run.state.missed['near'] == (MISSED_VISITS if ended == 'refunded' else 1)

    @pytest.mark.parametrize('hidden, ended, told', [
        # A card that hit, a camp where none disguise themselves, and one no card catches
        (True, 'missed', (False, False, ['miss_refunded', 'hit_failed'])),
        (False, 'refunded', (False, True, ['miss_refunded'] * 5)),
        (False, 'zero_rate', (True, False, []))])
    def test_the_others_count(self, run, hidden, ended, told):
        run.hidden, run.ended, run.told = hidden, ended, told
        run.rounds(1)
        assert run.state.missed['near'] and not run.state.uncounted and not run.collect_again

    def test_a_look_at_the_sky(self, run, monkeypatch):
        run.hidden, run.ended, run.told = True, 'hidden', (False, True, [])
        run.rounds(1)
        assert not run.state.hidden and run.state.uncounted == {'near': 1}

    def row(self, result, panel=None, how='elite'):
        return {'result': result, 'panel': panel, 'how': how}

    @pytest.fixture
    def cards(self, run):
        run._collect_state, run._farm_around = run.state, {RED, WHITE}
        run._catch_record.caught(WHITE)
        run.farm_elites = lambda spot: {RED}
        run.at = stop('near', {RED: 1., WHITE: 1.}, (10., 0.))
        return run

    def test_the_cards_of_a_day(self, cards):
        cards.throws_log = [self.row('hit_failed'), self.row('miss_refunded'), self.row('unknown', how='ahead'),
                            self.row('hit_failed', panel=3)]
        cards.collect_elite_cards(cards.at)
        assert cards.state.elite_cards == {RED: 2} and cards.collect_elite_left(cards.at) == ELITE_CARDS - 2
        cards.throws_log = [self.row('hit_failed')] * (ELITE_CARDS - 2)
        cards.collect_elite_cards(cards.at)
        assert cards.collect_spent() == {RED} <= cards.collect_spared()
        cards._farm_spared = cards.collect_spared()
        assert cards.collect_elite_left(cards.at) is None and not any(cards.collect_left(cards.at, 1))
        cards.kibo_elite_seen = True
        assert not cards.collect_uncounted(cards.at, cards.state, 'missed')

    def test_beside_another_new_one(self, cards):
        cards._catch_record = SimpleNamespace(count=lambda s: 0)
        cards.throws_log = [self.row('hit_failed', how='ahead'), self.row('hit_failed')]
        cards.collect_elite_cards(cards.at)
        assert cards.state.elite_cards == {RED: 1}
        cards.kibo_elite_seen = True
        cards.collect_elite_cards(cards.at)
        assert cards.state.elite_cards == {RED: 3}

    def test_closed_until_tomorrow(self, run):
        run.state.elite_cards = {RED: ELITE_CARDS}
        assert run.rounds(1) == [None] and run.collect_closed
        # Not once it is caught
        run._catch_record.caught(RED)
        assert not run.collect_spent()

    def test_an_error_has_used_its_cards(self, cards):
        cards.collect_visit = KiboCollectMixin.collect_visit.__get__(cards)

        def lost(*args, **kwargs):
            cards.throws_log = [self.row('hit_failed')]
            raise KeyError
        cards.farm_wild_spot = lost
        with pytest.raises(KeyError):
            cards.collect_visit(cards.at, card='cheapest', reserve=0, goal=1)
        assert cards.state.elite_cards == {RED: 1}

    def test_it_is_kept_for_the_day(self, tmp_path):
        file = ConfigFile('t', 'kibo_collect', folder=str(tmp_path))
        state = FarmState(file)
        state.uncounted['near'], state.elite_cards[RED] = 2, 7
        state.save()
        assert FarmState(file).uncounted == {'near': 2} and FarmState(file).elite_cards == {RED: 7}
        later = FarmState(file, now=time.time() + 86400)
        assert not later.uncounted and not later.elite_cards

    @pytest.mark.parametrize('again, minutes', [
        ({}, collector.NEXT_RUN), ({'a': 590, 'b': 4000}, 10), ({'a': -50}, 1), ({'a': 9000}, collector.NEXT_RUN)])
    def test_the_next_round(self, again, minutes):
        task = _Task()
        task.collect_again = {key: time.time() + s for key, s in again.items()}
        task.collect_schedule()
        assert task.delays == [{'minute': minutes, 'server_update': True}]
