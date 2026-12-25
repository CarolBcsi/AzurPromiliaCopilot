"""Unit tests for BossDaily standalone daily WorldBoss sweep."""
from datetime import datetime, timezone
from types import SimpleNamespace

import pytest

from module.config.config_file import ConfigFile
from tasks.combat.boss_catch import BossCatchOutcome
from tasks.combat.boss_daily import (
    BossDaily,
    BossDailyState,
    resolve_world_boss_spots,
    world_boss_options,
)
from tasks.combat.field import FieldWorldGuard
from tasks.kibo.catch_record import KiboCatchRecord
from tasks.kibo.farm import BOSS_DAILY_LIMIT, BossDailyRecord, FarmState
from tasks.world.keywords import WorldBoss


class _DummyCounter:
    def __init__(self):
        self.Value = 0

    def update(self):
        pass

    def add(self, delta=1):
        self.Value += delta


class _DummyConfig:
    def __init__(self, name='ut_boss_daily', strict=False, kibo_farm_species=None):
        self.config_name = name
        self.is_template_config = False
        self.BossDailyToday = _DummyCounter()
        self.KiboCaughtToday = _DummyCounter()
        self.KiboCaughtWeek = _DummyCounter()
        self.KiboShinySeen = _DummyCounter()
        self.KiboShinyCaught = _DummyCounter()
        self.SpecialKibo = SimpleNamespace(Unproven='strict' if strict else 'usual')
        self.delays = []
        self.calls = []
        self._cross = {}
        if kibo_farm_species is not None:
            self._cross[('KiboCatch', 'Scheduler', 'Enable')] = True
            self._cross[('KiboCatch', 'KiboCatch', 'Mode')] = 'farm'
            self._cross[('KiboCatch', 'KiboCatch', 'FarmSpecies')] = kibo_farm_species
            self._cross[('KiboCatch', 'KiboCatch', 'FarmFamily')] = True

    def cross_get(self, task, group, arg, default=None):
        return self._cross.get((task, group, arg), default)

    def task_delay(self, **kwargs):
        self.delays.append(kwargs)

    def task_call(self, task, force_call=True):
        self.calls.append((task, force_call))


class _DummyDevice:
    image = None

    def screenshot(self):
        return self.image

    def click(self, button):
        pass

    def stuck_record_clear(self):
        pass


def _ts(year, month, day, hour=12):
    # UTC+8 noon = UTC 04:00
    return datetime(year, month, day, hour - 8, 0, tzinfo=timezone.utc).timestamp()


def _make_runner(tmp_path, monkeypatch, outcomes_by_boss, clock, strict=False, kibo_farm_species=None):
    cfg = _DummyConfig(strict=strict, kibo_farm_species=kibo_farm_species)
    runner = BossDaily.__new__(BossDaily)
    runner.config = cfg
    runner.device = _DummyDevice()
    runner._farm_synced_at = 0.0
    runner.kibo_follower_was_out = None

    state = FarmState(file=None)
    daily = BossDailyRecord(ConfigFile(cfg, 'boss_daily', folder=str(tmp_path)), now=clock[0])
    bstate = BossDailyState(ConfigFile(cfg, 'boss_daily_state', folder=str(tmp_path)), now=clock[0])
    catch_rec = KiboCatchRecord(ConfigFile(cfg, 'kibo_catch', folder=str(tmp_path)))

    monkeypatch.setattr(runner, 'boss_daily_locked_teleports', lambda: set())
    monkeypatch.setattr(runner, 'boss_daily_team_ok', lambda plane=0: True)
    monkeypatch.setattr(runner, 'kibo_farm_state', lambda: state)
    monkeypatch.setattr(BossDailyRecord, 'for_config', classmethod(lambda cls, c, folder=None, now=None: daily))
    monkeypatch.setattr(BossDailyState, 'for_config', classmethod(lambda cls, c, folder=None, now=None: bstate))
    monkeypatch.setattr(KiboCatchRecord, 'for_config', classmethod(lambda cls, c: catch_rec))
    monkeypatch.setattr(runner, 'farm_reload_spot', lambda spot: True)
    monkeypatch.setattr(runner, 'farm_goto_spot', lambda spot: True)
    monkeypatch.setattr(runner, 'special_look_now', lambda: None)
    monkeypatch.setattr(runner, 'special_after_fight', lambda: None)
    monkeypatch.setattr(runner, 'farm_marker', lambda sight: True)
    monkeypatch.setattr(runner, 'farm_shiny_found', lambda status, name, screenshot='': None)

    visits = []

    def fake_fight(spot, action, catch_goal, catch_record, card, reserve, max_throws):
        visits.append((spot.boss.id, action))
        clock[0] += 35.0
        queue = outcomes_by_boss.get(spot.boss.id)
        if callable(queue):
            return queue(spot, action, catch_goal, catch_record)
        return queue.pop(0) if queue else BossCatchOutcome(status='died')

    monkeypatch.setattr(runner, 'boss_daily_fight_spot', fake_fight)
    return runner, state, daily, bstate, catch_rec, visits


def test_world_boss_options_and_mro():
    bosses = world_boss_options()
    ids = [b.id for b in bosses]
    assert len(bosses) == 7
    assert 1001001 in ids  # uncatchable 巨刺凶鸟
    assert 1011002 not in ids  # phantom 幻域兽 excluded
    assert 1011003 not in ids
    # Every boss carries its JP name for JP client support
    assert all(b.jp for b in bosses)

    spots = resolve_world_boss_spots([b.name for b in bosses])
    assert {s.boss.id for s in spots} == set(ids)
    # FieldWorldGuard must precede FieldCombat so world shiny guards override FieldCombat stubs
    assert BossDaily.field_special_now is FieldWorldGuard.field_special_now
    assert hasattr(BossDaily, 'kibo_follower_away')


def test_boss_daily_shares_boss_daily_record_and_interleaves_respawns(tmp_path, monkeypatch):
    clock = [_ts(2026, 12, 25)]
    outcomes = {
        1001001: [BossCatchOutcome(status='died'), BossCatchOutcome(status='died')],
        1001002: [BossCatchOutcome(status='died')],
    }
    runner, _, daily, _, _, visits = _make_runner(tmp_path, monkeypatch, outcomes, clock)
    # Pre-seed 1 clear already recorded by KiboCatch for 1001002
    daily.add(1001002, delta=1, now=clock[0])

    cleared = runner.boss_daily_sweep(
        boss_names=('WorldBoss_1001001', 'WorldBoss_1001002'),
        clears_per_boss=2,
        action='kill',
        now_fn=lambda: clock[0],
        sleep_fn=lambda sec: clock.__setitem__(0, clock[0] + sec),
    )
    assert cleared == 3
    assert runner.boss_daily_all_done is True
    assert daily.count(1001001, now=clock[0]) == 2
    assert daily.count(1001002, now=clock[0]) == 2
    assert runner.config.BossDailyToday.Value == 3
    assert visits[0][0] != visits[1][0]


def test_round_one_only_hands_off_after_first_clear_of_each_boss(tmp_path, monkeypatch):
    clock = [_ts(2026, 12, 25)]
    outcomes = {
        1001001: [BossCatchOutcome(status='died')],
        1001002: [BossCatchOutcome(status='died')],
    }
    runner, _, daily, _, _, visits = _make_runner(tmp_path, monkeypatch, outcomes, clock)
    cleared = runner.boss_daily_sweep(
        boss_names=('WorldBoss_1001001', 'WorldBoss_1001002'),
        clears_per_boss=BOSS_DAILY_LIMIT,
        action='kill',
        round_one_only=True,
        now_fn=lambda: clock[0],
        sleep_fn=lambda sec: clock.__setitem__(0, clock[0] + sec),
    )
    assert cleared == 2
    assert runner.boss_daily_all_done is False
    assert daily.count(1001001, now=clock[0]) == 1
    assert daily.count(1001002, now=clock[0]) == 1
    assert len(visits) == 2


def test_consecutive_two_day_loss_limit_pauses_boss_for_a_week(tmp_path):
    cfg = _DummyConfig()
    day1 = _ts(2026, 12, 24)
    day2 = _ts(2026, 12, 25)
    day3 = _ts(2026, 12, 26)
    day9 = _ts(2027, 1, 1)

    st = BossDailyState(ConfigFile(cfg, 'boss_daily_state', folder=str(tmp_path)), now=day1)
    assert st.record_loss(1011004, max_losses=2, now=day1) == (1, False, '')
    assert st.skip_reason(1011004, max_losses=2, now=day1) == ''
    assert st.record_loss(1011004, max_losses=2, now=day1) == (2, True, '')
    assert 'losses 2/2' in st.skip_reason(1011004, max_losses=2, now=day1)
    st.save()

    # Next day: daily losses reset, hitting MaxLosses again triggers 7-day pause
    st2 = BossDailyState(ConfigFile(cfg, 'boss_daily_state', folder=str(tmp_path)), now=day2)
    assert st2.skip_reason(1011004, max_losses=2, now=day2) == ''
    assert st2.record_loss(1011004, max_losses=2, now=day2) == (1, False, '')
    assert st2.record_loss(1011004, max_losses=2, now=day2) == (2, True, '2027-01-01')
    assert 'paused until 2027-01-01' in st2.skip_reason(1011004, max_losses=2, now=day2)
    st2.save()

    # Still paused on day 3, automatically resumes on day 9 (2027-01-01)
    st3 = BossDailyState(ConfigFile(cfg, 'boss_daily_state', folder=str(tmp_path)), now=day3)
    assert 'paused until 2027-01-01' in st3.skip_reason(1011004, max_losses=2, now=day3)
    assert st3.skip_reason(1011004, max_losses=2, now=day9) == ''


def test_strict_unproven_only_fights_uncatchable_spiketail(tmp_path, monkeypatch):
    clock = [_ts(2026, 12, 25)]
    outcomes = {1001001: [BossCatchOutcome(status='died')]}
    runner, _, daily, _, _, visits = _make_runner(tmp_path, monkeypatch, outcomes, clock, strict=True)
    cleared = runner.boss_daily_sweep(
        boss_names=('WorldBoss_1001001', 'WorldBoss_1001002', 'WorldBoss_1001004'),
        clears_per_boss=1,
        action='kill',
        now_fn=lambda: clock[0],
        sleep_fn=lambda sec: clock.__setitem__(0, clock[0] + sec),
    )
    assert cleared == 1
    assert [v[0] for v in visits] == [1001001]
    assert daily.count(1001001, now=clock[0]) == 1


def test_leaves_boss_farmed_by_kibocatch_alone(tmp_path, monkeypatch):
    clock = [_ts(2026, 12, 25)]
    outcomes = {1001002: [BossCatchOutcome(status='died')]}
    runner, _, _, _, _, visits = _make_runner(
        tmp_path, monkeypatch, outcomes, clock, kibo_farm_species='KiboSpecies_500185')
    cleared = runner.boss_daily_sweep(
        boss_names=('WorldBoss_1001002', 'WorldBoss_1001004'),
        clears_per_boss=1,
        action='kill',
        now_fn=lambda: clock[0],
        sleep_fn=lambda sec: clock.__setitem__(0, clock[0] + sec),
    )
    assert cleared == 1
    assert [v[0] for v in visits] == [1001002]


def test_catch_then_kill_switches_to_kill_at_catch_goal_and_always_kills_spiketail(tmp_path, monkeypatch):
    runner = BossDaily.__new__(BossDaily)
    runner.config = _DummyConfig()
    runner.device = _DummyDevice()
    rec = KiboCatchRecord(ConfigFile(runner.config, 'kibo_catch', folder=str(tmp_path)))

    calls = []
    monkeypatch.setattr(
        runner, 'farm_boss_spot',
        lambda spot, *a, **kw: calls.append(('catch', spot.boss.id)) or BossCatchOutcome(status='caught'),
    )
    monkeypatch.setattr(
        runner, 'field_fight',
        lambda **kw: calls.append(('kill', kw['boss'].id)) or 'win',
    )
    monkeypatch.setattr(runner, 'field_boss_result', lambda res, boss: res)

    butterfly = SimpleNamespace(boss=WorldBoss.instances[1001004], detail='WorldBoss 森彩灵蝶 (1001004)')
    spiketail = SimpleNamespace(boss=WorldBoss.instances[1001001], detail='WorldBoss 巨刺凶鸟 (1001001)')

    # Before CatchGoal (goal=2): weakens & catches butterfly, incrementing KiboCatchRecord
    assert runner.boss_daily_fight_spot(butterfly, 'catch_then_kill', 2, rec, 'boss', 5, 5).status == 'caught'
    assert rec.count(500185) == 1
    assert runner.boss_daily_fight_spot(butterfly, 'catch_then_kill', 2, rec, 'boss', 5, 5).status == 'caught'
    assert rec.count(500185) == 2
    # Once at CatchGoal (2/2): switches to direct kill
    assert runner.boss_daily_fight_spot(butterfly, 'catch_then_kill', 2, rec, 'boss', 5, 5).status == 'died'
    # Uncatchable 巨刺凶鸟 always kills directly even in catch_then_kill
    assert runner.boss_daily_fight_spot(spiketail, 'catch_then_kill', 2, rec, 'boss', 5, 5).status == 'died'
    assert calls == [('catch', 1001004), ('catch', 1001004), ('kill', 1001004), ('kill', 1001001)]


def test_kill_mode_rejects_nearby_mob_win_without_boss_hp_bar(monkeypatch):
    runner = BossDaily.__new__(BossDaily)
    runner.config = _DummyConfig()
    runner.device = _DummyDevice()
    monkeypatch.setattr(runner, 'field_fight', lambda **kw: 'win')
    # Simulate field_boss_result rejecting a win where the boss HP bar never appeared
    monkeypatch.setattr(runner, 'field_boss_result', lambda res, boss: 'none')

    spot = SimpleNamespace(boss=WorldBoss.instances[1001002], detail='WorldBoss 铁鬃霸主 (1001002)')
    outcome = runner.boss_daily_fight_spot(spot, 'kill', 5, None, 'boss', 5, 5)
    assert outcome.status == 'none'


def test_look_only_skips_spiketail_and_never_attacks_shiny(tmp_path, monkeypatch):
    clock = [_ts(2026, 12, 25)]
    outcomes = {
        1001002: [BossCatchOutcome(status='looked')],
        1001003: [BossCatchOutcome(status='shiny', shiny_name='异色角斗蜥')],
    }
    runner, _, daily, bstate, _, visits = _make_runner(tmp_path, monkeypatch, outcomes, clock)
    cleared = runner.boss_daily_sweep(
        boss_names=('WorldBoss_1001001', 'WorldBoss_1001002', 'WorldBoss_1001003'),
        clears_per_boss=1,
        action='look_only',
        now_fn=lambda: clock[0],
        sleep_fn=lambda sec: clock.__setitem__(0, clock[0] + sec),
    )
    assert cleared == 0
    assert runner.boss_daily_all_done is True
    assert set(v[0] for v in visits) == {1001002, 1001003}
    assert bstate.skip_reason(1001002, now=clock[0]) == 'looked'
    assert bstate.skip_reason(1001003, now=clock[0]) == 'shiny'
    assert daily.count(1001002, now=clock[0]) == 0


def _panel_reads(runner, monkeypatch, *reads):
    """The way to a boss opens the big map, its panel there shows these numbers"""
    reads = list(reads)
    monkeypatch.setattr(runner, 'boss_count_look', lambda boss, prior=None: reads.pop(0))
    monkeypatch.setattr(runner, 'bigmap_reopen', lambda plane: True)
    for name in ('ui_goto_main', 'bigmap_detail_close', '_map_clicks_forget', 'bigmap_view_at'):
        monkeypatch.setattr(runner, name, lambda *args: None)
    monkeypatch.setattr(runner, 'farm_goto_spot', lambda spot: runner.bigmap_on_teleport(spot.teleport) is not False)
    return reads


def _sweep_one(runner, clock, clears, **kwargs):
    return runner.boss_daily_sweep(
        boss_names=('WorldBoss_1001001',), clears_per_boss=clears, now_fn=lambda: clock[0],
        sleep_fn=lambda sec: clock.__setitem__(0, clock[0] + sec), **kwargs)


@pytest.mark.parametrize('read, clears, fights', [
    (5, 1, 1), (None, 1, 1),
    # Beaten by hand before: those clears are among the ones the player wants
    (4, 1, 0), (4, 2, 1), (2, 5, 2), (0, 5, 0),
])
def test_clears_by_hand_count_by_the_panel(tmp_path, monkeypatch, read, clears, fights):
    clock = [_ts(2026, 12, 25)]
    runner, _, daily, _, _, visits = _make_runner(tmp_path, monkeypatch, {}, clock)
    reads = _panel_reads(runner, monkeypatch, read)
    assert _sweep_one(runner, clock, clears) == fights
    assert len(visits) == fights and not reads
    assert runner.boss_daily_all_done is True
    assert daily.count(1001001, now=clock[0]) == max(clears, BOSS_DAILY_LIMIT - (5 if read is None else read))


def test_round_one_leaves_a_boss_beaten_by_hand_for_the_next_rounds(tmp_path, monkeypatch):
    clock = [_ts(2026, 12, 25)]
    runner, _, daily, _, _, visits = _make_runner(tmp_path, monkeypatch, {}, clock)
    _panel_reads(runner, monkeypatch, 4)
    assert _sweep_one(runner, clock, 3, round_one_only=True) == 0
    assert not visits and runner.boss_daily_all_done is False
    assert daily.count(1001001, now=clock[0]) == 1


def test_the_game_is_asked_again_after_nobody_was_there(tmp_path, monkeypatch):
    clock = [_ts(2026, 12, 25)]
    runner, _, _, _, _, visits = _make_runner(
        tmp_path, monkeypatch, {1001001: [BossCatchOutcome(status='none')]}, clock)
    reads = _panel_reads(runner, monkeypatch, 5, 0)
    assert _sweep_one(runner, clock, 1, max_wait=86400) == 0
    assert len(visits) == 1 and not reads
    assert runner.boss_daily_all_done is True
