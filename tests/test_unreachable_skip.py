"""
到達不能地点スキップ (module/unreachable.py + RouteRecord integration):

- Off by default: nothing is recorded and nothing is skipped, the routes stay as they were.
- A place that fails FailThreshold times in a row is recorded for the player with nearest teleport,
  region, direction, distance, coordinates, kind, name, failure reason, fail count and last failure
  time. Never coordinates alone. No UID or nickname.
- Skipped until RetryHours pass, then tried again by itself. A success drops the record.
- Manual release (UnreachableReset tool) and rare / shiny kibo protection notification.
"""
import time
from types import SimpleNamespace

from module.config.config_file import ConfigFile
from module.unreachable import (
    UnreachableStore,
    describe_location,
    direction_ja,
    format_point,
    reason_ja,
    settings,
    target_name,
)
from tasks.map.route.record import RouteRecord

NOW = 1_765_000_000.0  # 2025-12-06 09:26:40 UTC, any fixed moment works


class FakeConfig:
    def __init__(self, enable=False, threshold=3, retry_hours=24, name='ut_unreachable'):
        self.config_name = name
        self.UnreachableSkip = SimpleNamespace(Enable=enable, FailThreshold=threshold, RetryHours=retry_hours)

    def cross_get(self, task, group, arg, default=None):
        if task == 'WorldExplore' and group == 'UnreachableSkip':
            return getattr(self.UnreachableSkip, arg, default)
        return default


def _store(tmp_path, config=None):
    file = ConfigFile(config or 'ut_unreachable', 'unreachable', folder=str(tmp_path))
    return UnreachableStore(file, config)


def _target(plane=100000, position=(120.4, -45.2), kind='chest', key=None, ref=0, item_id=0, reborn=''):
    key = key or f'{plane}:{int(position[0])},{int(position[1])}'
    return SimpleNamespace(plane=plane, position=position, kind=kind, key=key, ref=ref, item_id=item_id,
                           spawner=0, object_id=1234, region=0, appear='', reborn=reborn)


def test_settings_default_off():
    enabled, threshold, retry = settings(FakeConfig(enable=False))
    assert enabled is False
    assert threshold == 3
    assert retry == 24 * 3600
    # A config name has no settings: the routes stay as they were
    assert settings('apc')[0] is False
    assert settings(None)[0] is False

    enabled, threshold, retry = settings(FakeConfig(enable=True, threshold=5, retry_hours=12))
    assert enabled is True
    assert threshold == 5
    assert retry == 12 * 3600


def test_off_records_nothing_and_skips_nothing(tmp_path):
    config = FakeConfig(enable=False)
    record = RouteRecord(ConfigFile(config, 'route', folder=str(tmp_path)), config)
    target = _target()
    for _ in range(5):
        record.failed(target, now=NOW, reason='unreachable')
    assert record.skip is not None and record.skip.enabled is False
    assert len(record.skip.entries) == 0
    # The existing RouteRecord behaviour is kept: a failed chest waits its own retry time
    one = _target(position=(1.0, 2.0))
    record.failed(one, now=NOW, reason='unreachable')
    assert record.entries[one.key]['status'] == 'failed'
    assert record.entries[one.key]['until'] == int(NOW + 1800)
    assert record.available(one, now=NOW + 1) is False
    assert record.available(one, now=NOW + 1800) is True
    record.save()
    assert not (tmp_path / 'ut_unreachable.unreachable.json').exists()


def test_record_has_player_place_fields(tmp_path):
    config = FakeConfig(enable=True, threshold=3, retry_hours=24)
    store = _store(tmp_path, config)
    key = '100000:1234'
    rec = None
    for _ in range(3):
        rec = store.record_failure(key, 100000, (120.4, -45.2), 'chest', '宝箱', 'unreachable', now=NOW)
    # Coordinates are there, and the place for the player around them
    for field in ('teleport', 'region', 'direction', 'distance_m', 'coordinates', 'kind', 'kind_ja',
                  'name', 'reason', 'reason_ja', 'fail_count', 'last_failed', 'last_failed_ts',
                  'retry_at', 'retry_at_ts', 'description', 'plane_ja'):
        assert field in rec, field
    assert rec['coordinates'] == [120.4, -45.2]
    assert rec['teleport'] != '不明'
    assert rec['region'] != '不明'
    assert rec['direction'] in ('北', '北東', '東', '南東', '南', '南西', '西', '北西')
    assert isinstance(rec['distance_m'], float)
    assert rec['kind_ja'] == '宝箱'
    assert rec['reason_ja'] == reason_ja('unreachable')
    assert rec['fail_count'] == 3
    assert rec['last_failed']
    assert rec['last_failed_ts'] == int(NOW)
    assert rec['retry_at_ts'] == int(NOW + 24 * 3600)
    # Never coordinates alone: the description names kind, place, reason, count and time
    description = rec['description']
    assert rec['name'] in description
    assert rec['teleport'] in description
    assert rec['region'] in description
    assert rec['direction'] in description
    assert rec['reason_ja'] in description
    assert '座標' in description and '失敗 3回' in description and rec['last_failed'] in description
    assert description != '座標 (120.4, -45.2)'
    # No UID, no nickname, no screenshot keys
    dump = str(rec)
    for forbidden in ('uid', 'UID', 'nickname', 'ニックネーム', 'screenshot'):
        assert forbidden not in dump


def test_description_without_map_data_is_not_coordinates_only():
    rec = {
        'kind': 'chest', 'kind_ja': '宝箱', 'name': '宝箱', 'plane_ja': '不明', 'region': '不明',
        'teleport': '不明', 'direction': '不明', 'distance_m': None, 'coordinates': [1.0, 2.0],
        'reason': 'stuck', 'reason_ja': reason_ja('stuck'), 'fail_count': 2, 'last_failed': '2025-12-06 09:26:40',
    }
    description = format_point(rec)
    assert '宝箱「宝箱」' in description
    assert '途中で立ち往生した' in description
    assert '失敗 2回' in description
    assert '座標 (1.0, 2.0)' in description


def test_skips_only_after_threshold_and_retries_by_time(tmp_path):
    config = FakeConfig(enable=True, threshold=3, retry_hours=24)
    store = _store(tmp_path, config)
    key = '100000:1'
    for i in (1, 2):
        rec = store.record_failure(key, 100000, (120.4, -45.2), 'ore', '鉱石', 'unreachable', now=NOW)
        assert rec['fail_count'] == i
        assert store.blocked(key, now=NOW + 1) is False
    rec = store.record_failure(key, 100000, (120.4, -45.2), 'ore', '鉱石', 'unreachable', now=NOW)
    assert rec['skipped'] is True
    assert store.blocked(key, now=NOW + 1) is True
    assert store.blocked(key, now=NOW + 24 * 3600 - 1) is True
    # Time passes: tried again by itself
    assert store.blocked(key, now=NOW + 24 * 3600) is False
    # A failure after the retry time counts on and waits again
    rec = store.record_failure(key, 100000, (120.4, -45.2), 'ore', '鉱石', 'unreachable', now=NOW + 25 * 3600)
    assert rec['fail_count'] == 4
    assert store.blocked(key, now=NOW + 25 * 3600 + 1) is True


def test_success_drops_record(tmp_path):
    config = FakeConfig(enable=True, threshold=1, retry_hours=24)
    store = _store(tmp_path, config)
    key = '100000:2'
    store.record_failure(key, 100000, (120.4, -45.2), 'kibo_egg', 'キボのタマゴ', 'stuck', now=NOW)
    assert store.blocked(key, now=NOW + 1) is True
    store.record_success(key)
    assert key not in store.entries
    assert store.blocked(key, now=NOW + 1) is False


def test_manual_release(tmp_path):
    config = FakeConfig(enable=True, threshold=1, retry_hours=24)
    store = _store(tmp_path, config)
    store.record_failure('a', 100000, (120.4, -45.2), 'chest', '宝箱', 'unreachable', now=NOW)
    store.record_failure('b', 100000, (130.0, -40.0), 'kibo_egg', 'キボのタマゴ', 'stuck', now=NOW)
    assert store.release('a') == 1
    assert list(store.entries) == ['b']
    assert store.release() == 1
    assert store.entries == {}
    assert store.release() == 0


def test_save_and_reload(tmp_path):
    config = FakeConfig(enable=True, threshold=1, retry_hours=24)
    store = _store(tmp_path, config)
    store.record_failure('100000:9', 100000, (120.4, -45.2), 'enemy_fixed', '敵キャンプ', 'attack_miss', now=NOW)
    store.save()
    path = tmp_path / 'ut_unreachable.unreachable.json'
    assert path.exists()
    import json
    data = json.loads(path.read_text(encoding='utf-8'))
    assert data['version'] == 1
    saved = data['points']['100000:9']
    assert saved['last_failed']
    assert saved['teleport'] != '不明'
    assert saved['reason_ja'] == reason_ja('attack_miss')
    assert '攻撃が当たらない' in saved['description']
    again = _store(tmp_path, config)
    assert again.blocked('100000:9', now=NOW + 10) is True


def test_unknown_kind_is_not_recorded(tmp_path):
    config = FakeConfig(enable=True, threshold=1, retry_hours=24)
    store = _store(tmp_path, config)
    assert store.record_failure('x', 100000, (1.0, 2.0), 'via', '', 'unreachable', now=NOW) is None
    assert store.entries == {}


def test_route_record_integration_and_filter(tmp_path):
    config = FakeConfig(enable=True, threshold=3, retry_hours=24)
    record = RouteRecord(ConfigFile(config, 'route', folder=str(tmp_path)), config)
    target = _target()
    for _ in range(3):
        record.failed(target, now=NOW, reason='stuck')
    assert record.skip.blocked(target.key, now=NOW + 10) is True
    assert record.available(target, now=NOW + 10) is False
    assert record.filter([target], now=NOW + 10) == []
    saved = record.skip.entries[target.key]
    assert saved['reason'] == 'stuck'
    assert saved['fail_count'] == 3
    assert saved['kind_ja'] == '宝箱'
    # A success drops the unreachable record (the ordinary route record stays as it was)
    record.done(target, now=NOW + 20)
    assert target.key not in record.skip.entries
    assert record.entries[target.key]['status'] == 'done'
    # Time passes: the place is back in the filter
    other = _target(position=(200.0, 50.0))
    for _ in range(3):
        record.failed(other, now=NOW, reason='unreachable')
    assert record.filter([other], now=NOW + 10) == []
    assert record.filter([other], now=NOW + 24 * 3600) == [other]


def test_route_record_with_name_keeps_old_behavior(tmp_path):
    record = RouteRecord(ConfigFile('ut_unreachable', 'route', folder=str(tmp_path)))
    assert record.skip is None
    target = _target()
    record.failed(target, now=NOW)
    assert record.entries[target.key]['status'] == 'failed'


def test_protected_shiny_notifies_and_keeps_protection(tmp_path, monkeypatch):
    config = FakeConfig(enable=True, threshold=1, retry_hours=24)
    store = _store(tmp_path, config)
    sent = []

    def fake_send(cfg, event, title, lines):
        sent.append((event, title, lines))
        return True

    import module.notify as notify
    monkeypatch.setattr(notify, 'send', fake_send)
    rec = store.record_failure('100000:5000', 100000, (120.4, -45.2), 'kibo', 'キボ', 'protected_shiny',
                               now=NOW, protected=True)
    assert rec['protected'] is True
    assert rec['reason_ja'] == reason_ja('protected_shiny')
    assert len(sent) == 1
    event, title, lines = sent[0]
    assert event == 'special_kibo'
    assert 'レア・色違いキボ' in title
    assert any('通常攻撃' in line for line in lines)
    # The place is recorded as skipped, but nothing turns to a normal attack: the handler keeps avoiding it
    assert rec['skipped'] is True
    assert store.blocked('100000:5000', now=NOW + 1) is True


def test_route_record_reason_from_protected_kibo(tmp_path, monkeypatch):
    config = FakeConfig(enable=True, threshold=1, retry_hours=24)
    record = RouteRecord(ConfigFile(config, 'route', folder=str(tmp_path)), config)
    sent = []
    import module.notify as notify
    monkeypatch.setattr(notify, 'send', lambda cfg, event, title, lines: sent.append(event) or True)
    target = _target(position=(120.4, -45.2), kind='kibo')
    record.failed(target, now=NOW, reached=True, reason='protected_shiny')
    rec = record.skip.entries[target.key]
    assert rec['protected'] is True
    assert rec['reason'] == 'protected_shiny'
    assert '通常攻撃' in rec['description'] or '保護' in rec['reason_ja']
    assert sent == ['special_kibo']


def test_kibo_kind_and_farm_helpers(tmp_path):
    config = FakeConfig(enable=True, threshold=3, retry_hours=24)
    store = _store(tmp_path, config)
    rec = store.record_failure('kibo:100000:1', 100000, (120.4, -45.2), 'kibo', 'キボ', 'unreachable', now=NOW)
    assert rec['kind_ja'] == 'キボ'
    assert rec['name'] == 'キボ'
    assert rec['skipped'] is False

    from tasks.kibo.farm import FarmSpot, farm_skip_key, farm_species_name
    from types import SimpleNamespace as NS
    species = NS(cn='某某', text=lambda lang: 'テストキボ' if lang == 'ja-JP' else '某某')
    spot = NS(key='spot-1', species=species)
    assert farm_skip_key(spot) == 'kibo:spot-1'
    assert farm_species_name(spot) == 'テストキボ'
    assert farm_species_name(NS(key='spot-2', species=None)) == ''
    assert isinstance(FarmSpot, type)


def test_direction_ja():
    assert direction_ja(0) == '北'
    assert direction_ja(90) == '東'
    assert direction_ja(180) == '南'
    assert direction_ja(270) == '西'
    assert direction_ja(45) == '北東'
    assert direction_ja(359) == '北'


def test_describe_location_and_target_name_with_game_data():
    loc = describe_location(100000, (120.4, -45.2))
    assert loc['plane_ja'] not in ('', '不明')
    assert loc['teleport'] not in ('', '不明')
    assert loc['region'] not in ('', '不明')
    assert loc['coordinates'] == [120.4, -45.2]
    assert loc['distance_m'] is not None

    from tasks.map.route.target import select_targets
    chests = select_targets(100000, categories=('chest',))
    assert chests
    assert target_name(chests[0]) == '宝箱'
