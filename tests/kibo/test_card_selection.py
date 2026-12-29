"""A lost tray must not masquerade as confirmed card exhaustion."""
import itertools
import time
from types import SimpleNamespace
from unittest.mock import Mock, patch

import numpy as np
import pytest

from tasks.combat.boss_catch import BossCatchOutcome
from tasks.combat.world_fight import WorldFight, WorldFightOver
from tasks.explore.collectibles import WorldCollectibles
from tasks.kibo import catch, farm, kibo
from tasks.kibo.catch import CardSlot, KiboCatchUI
from tasks.kibo.farm import FarmSpot
from tasks.kibo.kibo import KiboCatch
from tasks.map.route.planner import RouteStop
from tasks.map.world.world import SKIP
from tasks.world.keywords import WorldBoss
from tests.combat.test_boss_catch import StubBossCatch
from tests.kibo.test_catch import _StubCatchUI, _StubTimer
from tests.kibo.test_farm import StubFarmKibo
from tests.kibo.test_kibo import StubKibo


class _Frames(_StubTimer):
    def __init__(self, limit, count=0):
        # Asked more often than `count`, like the real one
        super().__init__(count + 1 if limit in (1., 9) else limit, count=count)


class _Column(_StubCatchUI):
    starlink_card_set = KiboCatchUI.starlink_card_set

    def __init__(self, frames):
        super().__init__()
        self.frames = list(frames)
        self.reads = 0
        self.looks = 0
        self._stock.known = True
        self._stock.update_slots = Mock(return_value={})
        self.device = Mock()
        self.interval_reset = Mock()

    def starlink_look(self):
        self.looks += 1

    def starlink_cards(self):
        self.reads += 1
        return self.frames.pop(0) if len(self.frames) > 1 else self.frames[0]

    def get_interval_timer(self, *args, **kwargs):
        return SimpleNamespace(reached=lambda: True)


def _slots(*entries):
    return [CardSlot(i, family, count, selected, f'card_{i}') for i, (family, count, selected) in enumerate(entries)]


@pytest.fixture(autouse=True)
def clock(monkeypatch):
    monkeypatch.setattr(catch, 'Timer', _Frames)


@pytest.mark.parametrize('step_up', [0, 1])
def test_one_partial_read_then_fifteen_empty_frames_never_calls_a_fallback(step_up):
    # 06:49:09.794, followed by fifteen empty frames through 06:49:18.691.
    column = _slots(('purple', 116, True), ('purple', 6, False), ('gold', 4, False))
    ui = _Column([column] + [[]] * 15)
    assert ui.catch(card='cheapest', reserve=5, card_min_index=step_up) == 'card_unreadable'
    assert ui.reads == 16 and ui.exit_calls == 1
    # The bar of a boss is looked at on each of them
    assert ui.looks >= 16
    assert not ui.throws_log and not ui.aim_offsets and not ui._stock.saved
    ui.device.click.assert_not_called()
    ui._stock.update_slots.assert_not_called()


@pytest.mark.parametrize('frames', [
    [[]],
    [_slots(('blue', 7, False))],
    [_slots(('blue', 0, True))],
    [_slots(('', 28, True))],
    [_slots(('unknown', 28, True))],
    [_slots(('green', 6, True), ('blue', 7, True))],
    [_slots(('green', 5, True))] * 2 + [[]],
    [_slots(('purple', 5, True)), _slots(('purple', 4, True))] * 9,
])
def test_ambiguous_moving_or_unreadable_column_cannot_establish_a_shortage(frames):
    ui = _Column(frames)
    assert ui.catch(reserve=5) == 'card_unreadable'
    assert not ui.throws_log and not ui._stock.saved
    ui._stock.update_slots.assert_not_called()
    ui.device.click.assert_not_called()


@pytest.mark.parametrize('remaining', [
    _slots(('green', 3, False)),
    _slots(('green', 3, True)),
    _slots(('green', 3, True), ('chromatic', 59, False)),
])
def test_disappearing_clicked_slot_is_not_proof_of_selection_or_a_shortage(remaining):
    before = _slots(('green', 3, True), ('blue', 7, False))
    ui = _Column([before, before, remaining])
    assert ui.catch(reserve=5) == 'card_unreadable'
    ui.device.click.assert_called_once_with('card_1')
    assert not ui.aim_offsets and not ui.throws_log and not ui._stock.saved


def test_confirmed_reserve_still_returns_no_card_and_excludes_chromatic():
    ui = _Column([_slots(('green', 5, True), ('blue', 3, False), ('chromatic', 59, False))])
    assert ui.catch(reserve=5) == 'no_card'
    assert ui.reads == 3 and ui._stock.saved == 1
    assert not ui.throws_log
    ui.device.click.assert_not_called()


def test_count_misread_in_the_click_frame_still_confirms_the_slot():
    # Live 12-17 01:49: the white card read 17 in the frame of the click, 7 after; waiting for 17 timed out
    clicked = _slots(('white', 17, False), ('green', 92, True), ('green', 37, False), ('blue', 39, False),
                     ('blue', 220, False))
    selected = _slots(('white', 7, True), ('green', 92, False), ('green', 37, False), ('blue', 39, False),
                      ('blue', 220, False))
    ui = _Column([clicked, selected, selected, selected])
    slot = ui.starlink_card_set(card='cheapest', reserve=5)
    assert (slot.index, slot.family, slot.count) == (0, 'white', 7)
    ui.device.click.assert_called_once_with('card_0')


@pytest.mark.parametrize('count', [None, 0])
def test_selection_lost_after_a_throw_stops_without_another_attempt(count):
    ui = _StubCatchUI(aim_rate=42., card_counts=(7, count))
    assert ui.catch(reserve=5, throws=4) == 'card_unreadable'
    assert len(ui.throws_log) == 1 and ui.throws_log[0]['result'] == 'unknown'
    assert ui._stock.counts[1000083] == 7


@pytest.mark.parametrize('result', ['card_unreadable', 'no_card'])
def test_codex_stops_without_visiting_the_next_spot_and_only_real_shortage_queues_home(result, monkeypatch):
    ui = StubKibo(results=[result, 'caught'])
    ui.kibo_log = Mock()
    ui.ui_goto_main = Mock()
    ui.kibo_plans = Mock(return_value=['leg', 'leg'])
    ui.route_run = Mock(side_effect=lambda plan, visit, **kw: visit(RouteStop((0., 0.), 'kibo')))
    monkeypatch.setattr(ui.config, 'task_call', Mock())
    monkeypatch.setattr(ui.config, 'task_delay', Mock())
    monkeypatch.setattr(ui.config, 'cross_get', Mock(return_value=True))
    monkeypatch.setattr(kibo.CardStockRecord, 'for_config', Mock())
    assert ui.kibo_hunt(1, record=Mock()) == 0
    assert ui.catches == ui.route_run.call_count == 1
    ui._kibo_post_run(0, 1)
    if result == 'no_card':
        assert ui.kibo_no_card and not ui.kibo_card_unreadable
        ui.config.task_call.assert_called_once_with('HomeProduce', force_call=False)
        ui.config.task_delay.assert_called_once_with(server_update=True)
    else:
        assert not ui.kibo_no_card and ui.kibo_card_unreadable
        ui.config.task_call.assert_not_called()
        ui.config.task_delay.assert_called_once_with(minute=kibo.RETRY_HOURS * 60, server_update=True)


@pytest.mark.parametrize('late', [True, False])
def test_a_late_picture_is_no_visit_to_an_empty_spot(late, monkeypatch):
    ui, spot = StubKibo(sight_default=None), Mock()
    ui.kibo_log = Mock()
    ui.kibo_unsure = lambda: False
    looks = [late, False]

    def catch(**kwargs):
        # The first look is late, the one the other way round is in time
        ui.aim_late |= looks.pop(0)
        return 'none'
    monkeypatch.setattr(ui, 'catch', catch)
    monkeypatch.setattr(ui, '_kibo_catch_plateless', lambda **kw: KiboCatch._kibo_catch_plateless(ui, **kw))
    monkeypatch.setattr(ui.joystick, 'camera_turn_rest', lambda *args: None)
    monkeypatch.setattr(ui, '_kibo_spot_has_aggro_bar', lambda: True)
    monkeypatch.setattr(ui, 'field_tap', lambda *args: None)
    monkeypatch.setattr(ui.device, 'screenshot', lambda: ui.device.image)
    ui.kibo_try_here(spot)
    assert not looks
    assert ui.kibo_log.visit.call_args_list == ([] if late else [((spot, False),)])


@pytest.mark.parametrize('kind', ['boss', 'fight'])
def test_unreadable_aborts_the_whole_planner_queue_without_switching_spots(kind, tmp_path, monkeypatch):
    ui = StubFarmKibo(tmp_path, outcomes=[BossCatchOutcome('card_unreadable')], wild_results=['card_unreadable'])
    ui.config.KiboCatch.Mode = 'planner'
    entry = dict(species='森彩灵蝶', count=2, family=True, method='auto', boss_id=0)
    monkeypatch.setattr(kibo, 'load_planner_catch_queue', lambda _: [entry, entry])
    boss = WorldBoss.find('WorldBoss_1001004')
    spots = [FarmSpot('camp', 'fight', None, 100000, (0., 0.))]
    if kind == 'boss':
        spots.insert(0, FarmSpot('boss', 'boss', None, 100000, (0., 0.), boss=boss))
    resolved = Mock(return_value=spots)
    monkeypatch.setattr(farm, 'resolve_farm_spots', resolved)
    monkeypatch.setattr(ui.config, 'task_call', Mock())
    monkeypatch.setattr(ui.config, 'task_delay', Mock())
    ui.run()
    assert resolved.call_count == 1 and ui.kibo_card_unreadable and not ui.kibo_no_card
    assert len(ui.boss_calls) == int(kind == 'boss') and len(ui.wild_calls) == int(kind == 'fight')
    ui.config.task_call.assert_not_called()
    ui.config.task_delay.assert_called_once_with(minute=kibo.RETRY_HOURS * 60, server_update=True)


@pytest.mark.parametrize('prior_shortage', [False, True])
def test_prior_catches_and_confirmed_boss_shortages_remain_independent(prior_shortage, monkeypatch):
    ui = StubKibo()
    ui.ui_goto_main = Mock()
    ui.kibo_card_unreadable = True
    ui.kibo_boss_no_card = prior_shortage
    monkeypatch.setattr(ui.config, 'task_call', Mock())
    monkeypatch.setattr(ui.config, 'task_delay', Mock())
    monkeypatch.setattr(ui.config, 'cross_get', Mock(return_value=True))
    monkeypatch.setattr(kibo.CardStockRecord, 'for_config', Mock(side_effect=AssertionError('No unverified stock')))
    ui._kibo_post_run(1, 3)
    tasks = [c.args[0] for c in ui.config.task_call.call_args_list]
    assert tasks == ['DailyQuest', 'BattlePass'] + (['HomeProduce'] if prior_shortage else [])
    ui.config.task_delay.assert_called_once_with(minute=kibo.RETRY_HOURS * 60, server_update=True)


def test_boss_callers_stop_without_realigning_attacking_or_marking_cards_depleted(tmp_path):
    boss = WorldBoss.find('WorldBoss_1001004')
    stub = StubBossCatch(tmp_path, ['catch_ready'], [('card_unreadable', [], None, None)])
    result = stub.boss_weaken_and_catch(boss)
    assert result.status == 'card_unreadable' and not result.cards_spent
    assert stub.catch_calls == stub.fight_calls == 1

    wf = WorldFight.__new__(WorldFight)
    wf.config = SimpleNamespace(WorldFight=SimpleNamespace(CatchBoss=True, CatchCard='boss', CardReserve=5,
                                                           MaxThrows=5, ShinyBossAction='abort'))
    wf.world_fight_team_ok = lambda: True
    wf._world_fight_follower_away = Mock()
    wf.boss_weaken_and_catch = Mock(return_value=result)
    with pytest.raises(WorldFightOver, match='card_unreadable'):
        wf.world_fight_stop(SimpleNamespace(target=SimpleNamespace(ref=boss.enemy_group)))
    assert not wf.world_fight_no_cards

    wc = WorldCollectibles.__new__(WorldCollectibles)
    wc.config = SimpleNamespace(WorldExplore=SimpleNamespace(BossAction='catch_all', BossCardReserve=5))
    wc.device = SimpleNamespace(image=None)
    wc.ensure_on_foot = Mock()
    wc.field_special_kibo = lambda: None
    wc.follower_state = lambda: 'in'
    wc.loop = lambda **kwargs: ()
    wc.boss_weaken_and_catch = Mock(return_value=result)
    wc.field_fight = Mock(side_effect=AssertionError('No fallback attack'))
    stop = SimpleNamespace(target=SimpleNamespace(ref=boss.id), position=boss.position)
    assert wc.collect_boss(stop) == wc.collect_boss(stop) == SKIP
    wc.boss_weaken_and_catch.assert_called_once()
    wc.field_fight.assert_not_called()
    assert not getattr(wc, '_boss_cards_below_reserve', False)


def test_unreadable_lower_priority_slot_does_not_block_best_first_scroll_or_click(monkeypatch):
    # Live 12-29: slot 2 (green, count 77) OCR'd as '刀' -> 0; best-first shiny catch must still scroll down to
    # purple/gold or pick blue without corrupting CardStockRecord.
    top = _slots(
        ('white', 163, False),
        ('green', 22, False),
        ('green', 0, True),
        ('blue', 21, False),
        ('blue', 20, False),
    )
    scrolled = _slots(
        ('green', 0, False),
        ('blue', 21, False),
        ('blue', 20, False),
        ('purple', 8, False),
        ('gold', 3, False),
    )
    selected = _slots(
        ('green', 0, False),
        ('blue', 21, False),
        ('blue', 20, False),
        ('purple', 8, False),
        ('gold', 3, True),
    )
    scroll_calls = []

    class _StubTouchBuilder:
        def __init__(self, device, contact=0):
            self.device = device
            self.contact = contact

        def down(self, x, y):
            scroll_calls.append(('down', y))
            return self

        def move(self, x, y):
            return self

        def wait(self, ms):
            return self

        def up(self):
            return self

        def commit(self):
            return self

        def send(self):
            return self

    monkeypatch.setattr(catch, 'TouchBuilder', _StubTouchBuilder)
    for slot in top + scrolled + selected:
        slot.button = SimpleNamespace(area=(56, 100, 96, 140), name=f'card_{slot.index}')
    # top x2 -> scroll down; scrolled x2 -> probe for a 2nd gold card; scrolled -> reached_bottom, click gold once
    ui = _Column([top, top, scrolled, scrolled, scrolled, selected, selected])
    want = ui.starlink_card_set(card=('gold', 'purple', 'blue', 'green', 'white'), reserve=0)
    assert (want.index, want.family, want.count) == (4, 'gold', 3)
    assert len(scroll_calls) == 2, 'must scroll down past unreadable green slot and confirm bottom of gold tier'
    ui.device.click.assert_called_once_with(scrolled[4].button)
    ui._stock.update_slots.assert_not_called()
    assert not ui._stock.saved


def test_unreadable_non_boss_slot_does_not_block_boss_scroll(monkeypatch):
    top = _slots(
        ('white', 163, False),
        ('green', 22, False),
        ('green', 0, True),
        ('blue', 21, False),
        ('blue', 20, False),
    )
    scrolled = _slots(
        ('green', 0, False),
        ('blue', 21, False),
        ('blue', 20, False),
        ('purple', 8, False),
        ('gold', 3, False),
    )
    selected = _slots(
        ('green', 0, False),
        ('blue', 21, False),
        ('blue', 20, False),
        ('purple', 8, True),
        ('gold', 3, False),
    )
    scroll_calls = []

    class _StubTouchBuilder:
        def __init__(self, device, contact=0):
            pass

        def down(self, x, y):
            scroll_calls.append(y)
            return self

        def move(self, x, y):
            return self

        def wait(self, ms):
            return self

        def up(self):
            return self

        def commit(self):
            return self

        def send(self):
            return self

    monkeypatch.setattr(catch, 'TouchBuilder', _StubTouchBuilder)
    for slot in top + scrolled + selected:
        slot.button = SimpleNamespace(area=(56, 100, 96, 140), name=f'card_{slot.index}')
    ui = _Column([top, top, scrolled, scrolled, selected, selected])
    ui._stock.count = lambda c: ui._stock.counts.get(c.item, 0)
    want = ui.starlink_card_set(card='boss', reserve=5)
    assert (want.index, want.family, want.count) == (3, 'purple', 8)
    assert scroll_calls
    ui.device.click.assert_called_once_with(scrolled[3].button)
    ui._stock.update_slots.assert_not_called()


def test_unreadable_more_expensive_slot_does_not_block_cheapest_selection():
    before = _slots(
        ('white', 163, False),
        ('green', 22, False),
        ('green', 0, True),
        ('blue', 21, False),
        ('blue', 20, False),
    )
    after = _slots(
        ('white', 163, True),
        ('green', 22, False),
        ('green', 0, False),
        ('blue', 21, False),
        ('blue', 20, False),
    )
    ui = _Column([before, before, after, after])
    want = ui.starlink_card_set(card='cheapest', reserve=5)
    assert (want.index, want.family, want.count) == (0, 'white', 163)
    ui.device.click.assert_called_once_with('card_0')
    ui._stock.update_slots.assert_not_called()


def test_unreadable_higher_priority_slot_still_blocks_downgrade():
    # Cheapest must not skip an unreadable white card and spend green
    ui_cheap = _Column([_slots(('white', 0, True), ('green', 22, False), ('blue', 20, False))])
    assert ui_cheap.catch(card='cheapest', reserve=5) == 'card_unreadable'
    ui_cheap.device.click.assert_not_called()

    # Best-first must not settle for blue while purple is unreadable
    ui_best = _Column([_slots(('blue', 20, True), ('purple', 0, False))])
    assert ui_best.catch(card=('gold', 'purple', 'blue', 'green', 'white'), reserve=0) == 'card_unreadable'
    ui_best.device.click.assert_not_called()


@pytest.mark.parametrize('text', ['刀', 'MAX', '-', '售罄'])
def test_text_without_a_digit_stays_0_for_every_number(monkeypatch, text):
    # The digits alone, asked for where both pictures of a count gave none: 20 right, 589 wrong (recorded counts,
    # blurred and moved). A price, a key or a count is no guess
    from module.ocr import ocr as ocr_mod

    monkeypatch.setattr(ocr_mod, 'OCR_MODEL', SimpleNamespace(rec=lambda image: (text, .9)))
    image = np.zeros((32, 64, 3), dtype=np.uint8)
    assert ocr_mod.Digit((0, 0, 64, 32), name='TEST_COUNT').ocr_single_line(image) == 0
    assert KiboCatchUI._starlink_card_number(np.zeros((720, 1280, 3), np.uint8), 2, (60, 200, 90, 220), False) == 0


COLOURS = ('white', 'green', 'green', 'blue', 'blue', 'purple', 'gold', 'chromatic')
CHOICES = [('cheapest', {}), ('cheapest', {'level': 26}), ('cheapest', {'level': 43}), ('boss', {}), ('green', {}),
           (('gold', 'purple', 'blue', 'green', 'white'), {}), (('blue', 'green'), {}),
           *(('cheapest', {'min_index': index}) for index in range(1, 5))]


@pytest.mark.parametrize('card,start', CHOICES)
def test_unread_counts_never_lead_to_a_card_the_true_counts_do_not_allow(card, start):
    """Every column of five with 0 to 3 of them unread, against each mix of what the unread ones may really be"""
    reserve, chosen = 5, 0
    for first in range(4):
        colours = COLOURS[first:first + 5]
        for counts in itertools.product((3, 9, 0), repeat=5):
            unread = [i for i, count in enumerate(counts) if count == 0 and colours[i] != 'chromatic']
            if not 0 < len(unread) <= 3:
                continue
            slots = _slots(*((colour, count, i == 4) for i, (colour, count) in enumerate(zip(colours, counts))))
            for slot in slots:
                slot.button = SimpleNamespace(area=(56, 100, 96, 140))
            ui = _Column([slots])
            ui._card_top_seen = True
            ui.device.click.side_effect = _choose
            ui._stock.count = lambda c: 0
            with patch.object(catch, 'TouchBuilder', side_effect=_Chosen):
                try:
                    want = ui.starlink_card_set(card=card, reserve=reserve, **start)
                except catch._CardSelectionUnconfirmed:
                    continue
                except _Chosen as e:
                    want = next((slot for slot in slots if e.args and slot.button is e.args[0]), None)
                    if want is None:
                        # Looks further down the column
                        continue
            assert want is not None, 'a column that is not all read is no shortage'
            chosen += 1
            assert want.count == 9 and want.family != 'chromatic'
            assert not ui._stock.saved and not ui._stock.update_slots.called
            for real in itertools.product((3, 9), repeat=len(unread)):
                full = _slots(*((slot.family, slot.count, False) for slot in slots))
                for i, count in zip(unread, real):
                    full[i].count = count
                best = KiboCatchUI.card_choose(full, card=card, reserve=reserve, **start)
                assert want.index == best.index or card == 'cheapest' and want.index < best.index, (slots, real)
    assert chosen


class _Chosen(Exception):
    pass


def _choose(button):
    raise _Chosen(button)


def _blues(weaker, stronger):
    return _slots(('white', 163, False), ('green', 22, False), ('blue', 21, weaker), ('blue', stronger, not weaker))


@pytest.fixture
def slow_weaker(monkeypatch):
    # 1.5 s are four looks here
    monkeypatch.setattr(catch, 'Timer', lambda limit, count=0: _Frames(4 if limit == 1.5 else limit, count=count))


def test_strong_kibo_gets_the_weaker_blue_card_if_the_stronger_one_stays_unread(slow_weaker):
    ui = _Column([_blues(False, 0)] * 5 + [_blues(True, 0)])
    want = ui.starlink_card_set(card='cheapest', reserve=5, level=43)
    assert (want.index, want.count) == (2, 21)
    ui.device.click.assert_called_once_with('card_2')
    assert ui.reads >= 5


def test_count_unread_for_a_moment_does_not_cost_the_stronger_card(slow_weaker):
    ui = _Column([_blues(False, 0)] * 3 + [_blues(False, 30)])
    want = ui.starlink_card_set(card='cheapest', reserve=5, level=43)
    assert (want.index, want.count) == (3, 30)
    ui.device.click.assert_not_called()


def test_count_read_before_the_click_shows_keeps_the_card_clicked():
    ui = _Column([_blues(False, 0)] * 2 + [_blues(False, 30)] * 2 + [_blues(True, 30)])
    want = ui.starlink_card_set(card='cheapest', reserve=5, level=43)
    assert (want.index, want.count) == (2, 21)
    assert {call.args for call in ui.device.click.call_args_list} == {('card_2',)}


def test_stronger_card_read_only_while_it_is_small_ends_with_the_weaker_one(slow_weaker):
    ui = _Column([_blues(True, 30)] * 2 + [_blues(False, 0)] * 5 + [_blues(True, 30)])
    want = ui.starlink_card_set(card='cheapest', reserve=5, level=43)
    assert (want.index, want.count) == (2, 21)
    assert [call.args for call in ui.device.click.call_args_list] == [('card_3',), ('card_2',)]


def test_weaker_card_unread_while_it_grows_does_not_lead_to_a_weaker_one_still(slow_weaker):
    grows = _slots(('white', 163, False), ('green', 22, False), ('blue', 0, True), ('blue', 0, False))
    ui = _Column([_blues(False, 0)] * 5 + [grows] * 2 + [_blues(True, 0)])
    want = ui.starlink_card_set(card='cheapest', reserve=5, level=43)
    assert (want.index, want.count) == (2, 21)
    ui.device.click.assert_called_once_with('card_2')


def test_flickering_count_does_not_start_the_wait_anew(slow_weaker):
    # Four cards: a look counts only if the one before was the same, so the single good ones never do
    ui = _Column(([_blues(False, 0)] * 2 + [_blues(False, 30)]) * 4 + [_blues(True, 0)])
    want = ui.starlink_card_set(card='cheapest', reserve=5, level=43)
    assert (want.index, want.count) == (2, 21)
    assert ui.reads <= 16


@pytest.mark.parametrize('start', [{'level': 43}, {'min_index': 3}])
def test_count_that_is_read_after_the_click_does_not_stop_the_selection(start):
    # Big and selected it was not readable, small it is
    ui = _Column([_blues(False, 0)] * 2 + [_blues(True, 30)])
    want = ui.starlink_card_set(card='cheapest', reserve=5, **start)
    assert (want.index, want.count) == (2, 21)
    ui.device.click.assert_called_once_with('card_2')
    assert not ui.card_is_strongest(want, 5), 'the climb may go on to the one read now'


BEST_FIRST = ('gold', 'purple', 'blue', 'green', 'white')


def _scrolling(monkeypatch, frames):
    moves = []
    touch = Mock()
    for name in ('move', 'wait', 'up', 'commit'):
        getattr(touch, name).return_value = touch
    touch.down.side_effect = lambda x, y: moves.append('down' if y > 360 else 'up') or touch
    monkeypatch.setattr(catch, 'TouchBuilder', lambda *args, **kwargs: touch)
    for slots in frames:
        for slot in slots:
            slot.button = SimpleNamespace(area=(56, 100, 96, 140), name=f'card_{slot.index}')
    return _Column(frames), moves


def test_best_first_looks_below_an_unread_best_card(monkeypatch):
    top = _slots(('white', 163, False), ('green', 22, False), ('green', 9, True), ('blue', 21, False),
                 ('blue', 0, False))
    low = _slots(('green', 9, False), ('blue', 21, False), ('blue', 0, False), ('purple', 8, False), ('gold', 3, False))
    done = _slots(('green', 9, False), ('blue', 21, False), ('blue', 0, False), ('purple', 8, False), ('gold', 3, True))
    ui, moves = _scrolling(monkeypatch, [top, top, low, low, low, done, done])
    want = ui.starlink_card_set(card=BEST_FIRST, reserve=0)
    assert (want.family, want.count) == ('gold', 3)
    assert moves[0] == 'down'
    ui.device.click.assert_called_once_with(low[4].button)
    ui._stock.update_slots.assert_not_called()


def test_unread_best_card_with_nothing_better_below_is_no_shortage(monkeypatch):
    # The gold ones are at the reserve: neither the weaker blue one nor "no card left"
    top = _slots(('white', 163, False), ('green', 22, False), ('green', 9, True), ('blue', 21, False),
                 ('blue', 0, False))
    low = _slots(('purple', 2, False), ('gold', 3, False), ('gold', 1, False))
    ui, moves = _scrolling(monkeypatch, [top, top, low, low, low, low])
    with pytest.raises(catch._CardSelectionUnconfirmed):
        ui.starlink_card_set(card=BEST_FIRST, reserve=5)
    assert moves[:2] == ['down', 'up']
    ui.device.click.assert_not_called()
    assert not ui._stock.saved


@pytest.mark.parametrize('card', ['boss', ('blue', 'green')])
def test_unread_card_is_not_passed_where_the_ones_below_are_dearer_or_not_asked_for(monkeypatch, card):
    slots = _slots(('green', 22, False), ('green', 9, True), ('blue', 21, False), ('blue', 0, False),
                   ('purple', 0, False))
    ui, moves = _scrolling(monkeypatch, [slots])
    with pytest.raises(catch._CardSelectionUnconfirmed):
        ui.starlink_card_set(card=card, reserve=5)
    assert not moves
    ui.device.click.assert_not_called()


def test_no_step_up_past_an_unread_card():
    ui = _Column([[]])
    ui._card_slots = _slots(('white', 9, False), ('green', 22, True), ('green', 0, False), ('blue', 21, False))
    assert not ui.card_is_strongest(ui._card_slots[0], 5)
    assert ui.card_is_strongest(ui._card_slots[1], 5), 'the green one that is not read comes before the blue one'
    assert ui.card_is_strongest(ui._card_slots[3], 5)


def test_throws_are_not_booked_on_a_card_of_the_column_before():
    white, green = catch.family_cards('white')[0], catch.family_cards('green')[0]
    slots = _slots(('white', 163, True), ('green', 0, False), ('blue', 21, False))
    slots[0].kind, slots[1].kind = white, green
    ui = _Column([slots])
    ui._last_slot_cards = {0: green, 2: green}
    ui.starlink_card_set(card='cheapest', reserve=5)
    assert ui._last_slot_cards == {0: white}


def test_unread_count_is_no_card_that_flew():
    ui = _Column([[]])
    ui.kibo_card_slipped = Mock()
    card = catch.family_cards('green')[0]
    ui.card_left(card, 1, None)
    ui._last_slot_cards, ui._card_slots = {1: card}, _slots(('white', 163, True), ('green', 0, False))
    ui.card_slip_check(time.time() + catch.CARD_SLIP_SECONDS[0] + 1)
    ui.kibo_card_slipped.assert_not_called()
