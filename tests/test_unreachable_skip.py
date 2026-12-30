"""
走不到的地点 (module/unreachable.py) with the route record: off by default and without a trace then; a place she does
not get to several times in a row is left out for the time the player set. What a fight, a kibo or a special kibo comes
to is no failure of the place, and the looks of the route record go on.
"""
import re

import pytest

from module.config.config import Config
from module.config.config_file import ConfigFile
from module.unreachable import DIRECTIONS, KINDS, REASONS, UnreachableStore, direction_text, format_point, target_name
from tasks.explore.panel import RegionExploreStats, _region_targets_for_category, reconcile_route_record
from tasks.kibo.farm import FARM_KEY, FarmState
from tasks.kibo.keywords import KiboSpecies
from tasks.map.route.record import MET_THERE, RouteRecord, server_day
from tasks.map.route.target import RouteTarget, select_targets
from tests.kibo.test_farm import BossCatchOutcome, StubFarmKibo

NOW = 1_797_000_000.
HOUR = 3600
FILE = 'template.unreachable.json'


@pytest.fixture
def folder(tmp_path, monkeypatch):
    """The side files of every config are in the folder of the test"""
    init = ConfigFile.__init__
    monkeypatch.setattr(ConfigFile, '__init__', lambda self, config, name, version=1, folder=None: init(
        self, config, name, version, folder or str(tmp_path)))
    return tmp_path


def settings(enable=True, threshold=3, hours=24, lang='zh-CN'):
    config = Config('template', task='WorldExplore')
    for arg, value in (('Enable', enable), ('FailThreshold', threshold), ('RetryHours', hours)):
        config.cross_set('WorldExplore', 'UnreachableSkip', arg, value)
    config.cross_set('Notify', 'Notify', 'Language', lang)
    return config


def place(kind='chest', number=1234, **kwargs):
    return RouteTarget(position=(120.44, -45.2), kind=kind, object_id=number, spawner=0, plane=100000, **kwargs)


def fail(record, target, times=1, now=NOW, **kwargs):
    for _ in range(times):
        record.failed(target, now=now, **{'reason': 'stuck', **kwargs})


def test_off_by_default_and_without_a_trace(folder):
    config, target = Config('template', task='WorldExplore'), place()
    assert config.cross_get('WorldExplore', 'UnreachableSkip', 'Enable') is False
    record, plain = RouteRecord.for_config(config), RouteRecord(ConfigFile('plain', 'route'))
    assert record.skip is None
    fail(record, target, 3)
    fail(plain, target, 3)
    record.save()
    assert record.entries == plain.entries
    assert [f.name for f in folder.iterdir()] == ['template.route.json']
    # A list of an earlier time, with the switch off again
    UnreachableStore(ConfigFile(config, 'unreachable')).record_failure('100000:1', 100000, (1., 2.), 'chest')
    assert RouteRecord.for_config(config).available(place(number=1), NOW)
    assert RouteRecord.for_config('template').skip is None


def test_left_out_for_the_time_of_the_player(folder):
    record, target = RouteRecord.for_config(settings(hours=48)), place()
    fail(record, target, 2)
    # The pause of the route record, as without the list
    assert not record.available(target, NOW + 10) and record.available(target, NOW + HOUR)
    fail(record, target)
    record.save()
    record = RouteRecord.for_config(settings(hours=48))
    assert record.left_out(target, NOW + 47 * HOUR) and not record.available(target, NOW + 47 * HOUR)
    # The panel takes failures back when a map lacks something, that opens no place of the list
    entry = record.entries.pop(target.key)
    assert record.filter([target], NOW + 47 * HOUR) == [] and record.available(target, NOW + 48 * HOUR)
    record.entries[target.key] = entry
    # Tried again, and again no way: as long once more
    assert record.available(target, NOW + 48 * HOUR)
    fail(record, target, now=NOW + 48 * HOUR)
    assert record.skip.entries[target.key]['fail_count'] == 4 and record.left_out(target, NOW + 95 * HOUR)
    record.done(target, now=NOW + 96 * HOUR)
    record.save()
    assert target.key not in RouteRecord.for_config(settings()).skip.entries


def test_the_time_of_the_player_ends_the_two_weeks(folder):
    """Two days of failures close a target for 14 days, one on the list is tried when the player wants it"""
    record, target = RouteRecord.for_config(settings(threshold=2, hours=24)), place()
    fail(record, target)
    fail(record, target, now=NOW + 24 * HOUR)
    assert record.entries[target.key]['status'] == 'unreachable'
    assert not record.available(target, NOW + 47 * HOUR) and record.available(target, NOW + 48 * HOUR)


@pytest.mark.parametrize('days', [1, 2])
def test_a_fight_on_the_way_once_the_time_is_over(folder, days):
    """No failure for the list, and no way back into the same enemy at once: the wait of the route record holds"""
    record, target = RouteRecord.for_config(settings(threshold=1, hours=24)), place()
    fail(record, target)
    again = NOW + 24 * HOUR
    if days == 1:
        # Of the same server day the own wait is one hour
        record.skip.entries[target.key]['retry_at_ts'] = again = int(NOW + 2 * HOUR)
    assert record.available(target, again)
    fail(record, target, now=again, reason='combat')
    until = record.entries[target.key]['until']
    assert record.skip.left_out(target.key, again) is False and until > again
    assert not record.available(target, again) and not record.available(target, until - 1)
    assert record.available(target, until)


def test_left_out_bosses_are_missing_ones(folder):
    """The failures of the others stay as they are"""
    from tasks.explore.panel import _reconcile_bosses
    record = RouteRecord.for_config(settings(threshold=1))
    out, other = place('boss', 1), place('boss', 2)
    record.failed(out, reason='stuck')
    record.failed(other, reached=True)
    assert _reconcile_bosses(record, [out, other], 0, 1) == 0 and other.key in record.entries
    assert _reconcile_bosses(record, [out, other], 0, 2) == 2 and record.left_out(out)


@pytest.mark.parametrize('kind', MET_THERE)
def test_what_she_met_there_is_no_failure_of_the_place(folder, kind):
    """A special kibo left in peace, a fight lost or a round lost: she was there, and nobody is told anything"""
    record, target = RouteRecord.for_config(settings(threshold=1)), place(kind)
    fail(record, target, 3, reached=True, reason=None)
    assert not record.skip.entries
    fail(record, target)
    assert record.left_out(target, NOW)
    fail(record, target, reached=True, reason=None)
    assert not record.skip.entries


def test_a_fight_on_the_way_does_not_count(folder):
    record, target = RouteRecord.for_config(settings(threshold=2)), place()
    fail(record, target)
    fail(record, target, reason='combat')
    assert record.skip.entries[target.key]['fail_count'] == 1
    # Its guards were too strong: she was there
    fail(record, target, reached=True, reason='combat')
    assert not record.skip.entries
    # It shows, and is out of reach
    fail(record, target, 2, reached=True, reason=None)
    assert record.skip.entries[target.key]['reason'] == 'arrive_failed' and record.left_out(target, NOW)
    # Empty today: she was there
    record.skipped(target, now=NOW + HOUR)
    assert not record.skip.entries


def test_daily_chests_are_never_left_out(folder):
    record, target = RouteRecord.for_config(settings(threshold=1)), place(reborn='2')
    fail(record, target, 3)
    assert not record.skip.entries
    record.done(target, now=NOW)
    assert record.available(target, NOW + 24 * HOUR)


def test_looks_go_on(folder):
    """A tent to be looked at for its tick, and chests that a won round left"""
    record, tent, chests = RouteRecord.for_config(settings(threshold=1)), place('minigame', 1), place('minigame', 2)
    for target in (tent, chests):
        fail(record, target)
        assert not record.available(target, NOW)
    record.entries[tent.key] = {'status': 'done', 'time': int(NOW), 'until': None, 'look': server_day(NOW)}
    record.entries[chests.key]['chests'] = {'open': 1}
    assert record.available(tent, NOW) and record.available(chests, NOW)
    # A done one that is not reached for its look stays done and is not counted
    counted = record.skip.entries[tent.key]['fail_count']
    fail(record, tent)
    assert record.entries[tent.key]['status'] == 'done' and record.skip.entries[tent.key]['fail_count'] == counted


def test_no_other_chest_is_looked_at_again_for_one_left_out(folder):
    """The panel lacks something and nothing is open: all chests of the region were to be opened once more"""
    chests = [t for t in _region_targets_for_category(100000, 100004, 'chest') if t.reborn != '2']
    books = _region_targets_for_category(100000, 100004, 'readable')
    stats = RegionExploreStats(plane=100000, region_id=100004, region_cn='狼嚎平原', percent=99, astraxiom=(12, 12),
                               scenic=(2, 2), wumi=(11, 11), puzzle=(28, 28))
    record = RouteRecord.for_config(settings(threshold=1))
    for target in chests[1:] + books:
        record.done(target)
    record.failed(chests[0], reason='stuck')
    reconcile_route_record(record, [stats])
    assert not any(record.available(t) for t in chests)
    record.skip.release()
    del record.entries[chests[0].key]
    record.failed(chests[0], reason='combat')
    reconcile_route_record(record, [stats])
    assert all(record.available(t) for t in chests)


def test_two_stores_of_one_file(folder):
    """The route record and the farm save in turn, none of them undoes the other"""
    config = settings(threshold=1)
    first, second = UnreachableStore.for_config(config), UnreachableStore.for_config(config)
    first.save()
    assert not (folder / FILE).exists()
    first.record_failure('a', 100000, (1., 2.), 'chest')
    second.record_failure('b', 100000, (1., 2.), 'chest')
    first.save(), second.save()
    assert set(UnreachableStore.for_config(config).entries) == {'a', 'b'} == set(second.entries)
    first.record_success('a')
    first.save(), second.save()
    assert set(UnreachableStore.for_config(config).entries) == {'b'}


@pytest.mark.parametrize('lang, parts', [
    ('zh-CN', ('宝箱', '新芽山谷·', '传送点「', '方向 ', '坐标 (120.4, -45.2)', '路上被挡住', '连续 3 次', '之后再去')),
    ('en-US', ('Chest', '新芽山谷, ', 'm west of', 'coordinates (120.4, -45.2)', 'stuck on the way', 'failed 3 times')),
    ('ja-JP', ('宝箱', '芽吹の谷・', 'テレポート「', '座標 (120.4, -45.2)', '途中で進めなくなった', '連続 3 回',
               '以降に'))])
def test_the_list_is_in_the_language_of_the_player(folder, lang, parts):
    record, target = RouteRecord.for_config(settings(lang=lang)), place()
    fail(record, target, 3)
    record.save()
    entry = RouteRecord.for_config(settings(lang=lang)).skip.entries[target.key]
    assert set(entry) >= {'kind', 'name', 'map', 'region', 'teleport', 'direction', 'distance_m', 'coordinates',
                          'reason', 'fail_count', 'last_failed', 'retry_at'}
    for part in parts:
        assert part in entry['description']
    if lang == 'ja-JP':
        assert not re.search('传|冲|坐标', str(entry))


def test_every_text_has_three_languages():
    for texts in (*KINDS.values(), *REASONS.values(), *DIRECTIONS):
        assert len(texts) == 3 and all(texts)
    told = [direction_text(b, 'zh-CN') for b in (0, 45, 90, 181, 270, 359)]
    assert told == ['正北', '东北', '正东', '正南', '正西', '正北']


def test_every_place_of_the_maps_can_be_told(folder):
    store = UnreachableStore(ConfigFile('all', 'unreachable'), 'ja-JP')
    for plane in (100000, 101000):
        for target in select_targets(plane, categories=KINDS)[::23]:
            store.record_failure(target.key, plane, target.position, target.kind, target_name(target, 'ja-JP'), now=NOW)
    assert len({e['kind'] for e in store.entries.values()}) > 8
    for entry in store.entries.values():
        assert entry['teleport'] and entry['map'] and entry['description'] == format_point(entry, 'ja-JP')


def test_farm(folder, tmp_path):
    """A boss without a way to it: counted beside the walks of today, off the list once she got there"""
    config = settings(threshold=2)
    reached = []

    def run():
        main, state = StubFarmKibo(tmp_path, outcomes=[BossCatchOutcome(status='none')]), FarmState()
        main.config.cross_get = config.cross_get
        main.kibo_farm_state = lambda: state
        main.farm_goto_spot = lambda spot: ways.append(spot.key) or bool(reached)
        main.walk_given_up = '' if reached else 'no way'
        ways = []
        main.kibo_farm('森彩灵蝶', count=1, method='boss_only', max_wait=0, now_fn=lambda: main.now[0])
        return ways

    key = FARM_KEY + 'boss:1001004'
    assert run() == ['boss:1001004'] and UnreachableStore.for_config(config).left_out(key) is None
    assert run() == ['boss:1001004'] and UnreachableStore.for_config(config).left_out(key)
    entry = UnreachableStore.for_config(config).entries[key]
    assert entry['kind'] == 'boss' and entry['name'] == KiboSpecies.find('森彩灵蝶').cn
    assert run() == []
    store = UnreachableStore.for_config(config)
    store.release()
    store.record_failure(key, 100000, (1., 2.), 'boss')
    store.save()
    reached.append(1)
    assert run() and not UnreachableStore.for_config(config).entries


@pytest.mark.parametrize('enable', [True, False])
def test_the_tool_opens_every_place_at_once(folder, enable):
    from module.main import Scheduler
    config, target, won = settings(threshold=2), place(), place('minigame', 5)
    record = RouteRecord.for_config(config)
    record.won(won, 1)
    for moment in (NOW, NOW + 24 * HOUR):
        fail(record, target, now=moment)
        fail(record, won, now=moment)
    record.save()
    state = FarmState(ConfigFile(config, 'kibo_farm'))
    state.given_up = {'boss:1001004': 4, 'other': 2}
    state.save()
    store = UnreachableStore.for_config(config)
    store.record_failure(FARM_KEY + 'boss:1001004', 100000, (1., 2.), 'boss')
    store.save()

    config.cross_set('WorldExplore', 'UnreachableSkip', 'Enable', enable)
    scheduler = Scheduler.__new__(Scheduler)
    scheduler.config = config
    # The device is not touched, a tool without a game may run on any PC
    assert 'UnreachableReset' in scheduler.NO_DEVICE_TASKS
    scheduler.UnreachableReset()
    record = RouteRecord.for_config(config)
    assert record.available(target, NOW + 25 * HOUR) and record.entries[won.key]['stars'] == 1
    assert not UnreachableStore(ConfigFile(config, 'unreachable')).entries
    assert FarmState(ConfigFile(config, 'kibo_farm')).given_up == {'other': 2}
    scheduler.UnreachableReset()


def test_a_region_the_player_resets_is_open_again(folder):
    from tasks.explore.reset import reset_regions_in_record
    record = RouteRecord.for_config(settings(threshold=1))
    chest = next(t for t in _region_targets_for_category(100000, 100004, 'chest') if t.reborn != '2')
    record.failed(chest, reason='stuck')
    assert not record.available(chest)
    reset_regions_in_record(record, ('MapRegion_100004',), scope='failed')
    assert record.available(chest)
