"""
記録 of places that keep failing: a place that failed `FailThreshold` times in a row is left out of the
routes (not walked to, not planned) until `RetryHours` have passed, then tried again. The record goes to
config/<config name>.unreachable.json, written for the player: nearest teleport, region, direction,
distance, coordinates, kind, name, failure reason, fail count and the last failure time. Never coordinates
alone. No UID and no nickname is kept, no screenshot is taken.

Off by default (WorldExplore.UnreachableSkip.Enable): while off nothing is recorded and nothing is skipped,
the routes stay as they were. The UnreachableReset tool card clears every record by hand.

    store = UnreachableStore.for_config(self.config)
    store.blocked(key, now)      # True while the place is skipped
    store.record_failure(key, plane, position, kind, name, reason, now=now)
    store.record_success(key)    # the place worked, its record is dropped
    store.release()              # manual release of every record
    store.save()
"""
import math
import time
from datetime import datetime

from alasio.logger import logger

from module.config.config_file import ConfigFile

# Task and group that hold the settings
CONFIG_TASK = 'WorldExplore'
CONFIG_GROUP = 'UnreachableSkip'
DEFAULT_FAIL_THRESHOLD = 3
DEFAULT_RETRY_HOURS = 24

# RouteTarget kinds the feature keeps: chests, eggs, gathering nodes, wild kibo (flying ones included),
# enemy camps, world bosses and exploration challenges (a fight that cannot land a hit)
KIND_JA = {
    'chest': '宝箱',
    'kibo_egg': '卵',
    'kibo': 'キボ',
    'boss': '強敵',
    'enemy_fixed': '敵キャンプ',
    'enemy_random': '敵キャンプ',
    'minigame': '探索チャレンジ',
    'stone': '採集（石）',
    'ore': '採集（鉱石）',
    'fruit': '採集（果実）',
    'herb': '採集（薬草）',
    'crop': '採集（作物）',
    'tree': '採集（樹木）',
    'flower': '採集（花）',
    'fibre': '採集（繊維）',
}
UNREACHABLE_KINDS = frozenset(KIND_JA)

# Failure reasons, from the walk result or the stop handler
REASON_JA = {
    'unreachable': '歩いて到達できない（水辺・崖など）',
    'stuck': '途中で立ち往生した',
    'timeout': '制限時間内に着かなかった',
    'lost': '経路を見失った',
    'combat': '戦闘で中断した',
    'arrive_failed': '着いたが対象を処理できなかった',
    'attack_miss': '攻撃が当たらない',
    'lose': '戦闘で勝てなかった（攻撃が当たらない等）',
    'avoid': '戦闘を避けた（近くにキボなど）',
    'not_found': '対象が見つからなかった',
    'catch_failed': '捕獲できなかった',
    'retreat': '撤退した',
    'protected_shiny': 'レア・色違いキボの保護を優先して中断した',
    'protected_special': '特別なキボの保護を優先して中断した',
    'failed': '失敗した',
}
PROTECTED_REASONS = ('protected_shiny', 'protected_special')
REASON_JA_GENERIC = REASON_JA['failed']
_DIRECTION_JA = ('北', '北東', '東', '南東', '南', '南西', '西', '北西')


def direction_ja(bearing_deg):
    """
    Returns:
        str: 8-wind Japanese compass direction of a world bearing (degrees clockwise from north)
    """
    idx = int(((float(bearing_deg) % 360.0) + 22.5) // 45.0) % 8
    return _DIRECTION_JA[idx]


def kind_ja(kind):
    return KIND_JA.get(str(kind or ''), str(kind or '不明'))


def reason_ja(reason):
    return REASON_JA.get(str(reason or ''), REASON_JA_GENERIC)


def _stamp(moment):
    return datetime.fromtimestamp(float(moment)).strftime('%Y-%m-%d %H:%M:%S')


def _valid_position(position):
    if position is None:
        return None
    try:
        if len(position) < 2:
            return None
        return float(position[0]), float(position[1])
    except Exception:
        return None


def resolve_plane(plane):
    """
    Returns:
        MapPlane | None: from an object, id or name
    """
    try:
        from tasks.map.keywords import MapPlane
    except Exception:
        return None
    if isinstance(plane, MapPlane):
        return plane
    try:
        if isinstance(plane, (int, float)):
            return MapPlane.instances.get(int(plane))
        text = str(plane).strip()
        if text.isdigit():
            return MapPlane.instances.get(int(text))
    except Exception:
        return None
    return None


def _keyword_text(obj):
    try:
        text = obj.text('ja-JP')
        if text:
            return str(text)
    except Exception:
        pass
    return str(getattr(obj, 'jp', '') or getattr(obj, 'cn', '') or getattr(obj, 'name', '') or '')


def describe_location(plane, position=None):
    """
    Human-readable place of a point from the map tables of the game data. Missing data is '不明' or None,
    never guessed.

    Returns:
        dict: plane_id, plane_ja, teleport, teleport_id, region, region_id, direction, distance_m,
            bearing_deg, coordinates
    """
    out = {
        'plane_id': 0,
        'plane_ja': '',
        'teleport': '不明',
        'teleport_id': 0,
        'region': '不明',
        'region_id': 0,
        'direction': '不明',
        'distance_m': None,
        'bearing_deg': None,
        'coordinates': None,
    }
    pos = _valid_position(position)
    if pos is not None:
        out['coordinates'] = [round(pos[0], 1), round(pos[1], 1)]
    plane_obj = resolve_plane(plane)
    if plane_obj is None:
        return out
    out['plane_id'] = int(getattr(plane_obj, 'id', 0) or 0)
    out['plane_ja'] = _keyword_text(plane_obj) or '不明'
    if pos is None:
        return out
    try:
        from tasks.map.keywords import MapRegion, Teleport

        x, z = pos
        best = None
        best_dist = None
        for teleport in Teleport.instances.values():
            if getattr(teleport, 'is_gate', False) or not getattr(teleport, 'landing', None):
                continue
            if getattr(teleport, 'arrival_plane_id', 0) != out['plane_id']:
                continue
            landing = _valid_position(teleport.landing)
            if landing is None:
                continue
            dist = math.hypot(x - landing[0], z - landing[1])
            if best_dist is None or dist < best_dist:
                best = teleport
                best_dist = dist
        if best is not None and best_dist is not None:
            landing = _valid_position(best.landing)
            out['teleport_id'] = int(getattr(best, 'id', 0) or 0)
            out['teleport'] = _keyword_text(best) or '不明'
            dx = x - landing[0]
            dz = z - landing[1]
            bearing = math.degrees(math.atan2(dx, dz)) % 360.0
            out['distance_m'] = round(best_dist, 1)
            out['bearing_deg'] = round(bearing, 1)
            out['direction'] = direction_ja(bearing)

        region = MapRegion.at(out['plane_id'], x, z)
        if region is not None:
            out['region_id'] = int(getattr(region, 'id', 0) or 0)
            out['region'] = _keyword_text(region) or '不明'
    except Exception as e:
        logger.warning(f'Unreachable location lookup failed (non-fatal): {e}')
    return out


def target_name(target, local_name=None):
    """
    Returns:
        str: Name of a RouteTarget for the player, in Japanese when the game data has one
    """
    kind = str(getattr(target, 'kind', '') or '')
    ref = int(getattr(target, 'ref', 0) or 0)
    item_id = int(getattr(target, 'item_id', 0) or 0)
    try:
        if local_name:
            return str(local_name)
        if kind == 'kibo' and ref:
            from tasks.kibo.keywords import KiboSpecies
            species = KiboSpecies.instances.get(ref)
            if species is not None:
                return _keyword_text(species) or kind_ja(kind)
        if kind in ('enemy_fixed', 'enemy_random') and ref:
            from tasks.particle.keywords import ParticleCamp
            camp = ParticleCamp.instances.get(ref)
            if camp is not None:
                return _keyword_text(camp) or kind_ja(kind)
        if kind == 'boss' and ref:
            from tasks.world.keywords import WorldBoss
            for boss in WorldBoss.instances.values():
                if getattr(boss, 'enemy_group', 0) == ref:
                    return _keyword_text(boss) or kind_ja(kind)
        if kind in KIND_JA and item_id and kind in ('stone', 'ore', 'fruit', 'herb', 'crop', 'tree',
                                                    'flower', 'fibre'):
            from tasks.gather.keywords import GatherItem
            item = GatherItem.instances.get(item_id)
            if item is not None:
                name = _keyword_text(item)
                if name:
                    return name
    except Exception as e:
        logger.warning(f'Unreachable target name lookup failed (non-fatal): {e}')
    return kind_ja(kind)


def format_point(record):
    """
    Returns:
        str: One line for the player: kind, name, map, region, nearest teleport with direction and distance,
            coordinates, failure reason, fail count and last failure time
    """
    coordinates = record.get('coordinates')
    if isinstance(coordinates, (list, tuple)) and len(coordinates) >= 2:
        coords_text = f'{float(coordinates[0]):.1f}, {float(coordinates[1]):.1f}'
    else:
        coords_text = '不明'
    direction = record.get('direction') or '不明'
    distance = record.get('distance_m')
    distance_text = f'{float(distance):.0f}m' if isinstance(distance, (int, float)) else '距離不明'
    return (
        f"{record.get('kind_ja') or kind_ja(record.get('kind'))}「{record.get('name') or '不明'}」"
        f"／{record.get('plane_ja') or '不明'}・{record.get('region') or '不明'}"
        f"／最寄りテレポート「{record.get('teleport') or '不明'}」から{direction} {distance_text}"
        f"／座標 ({coords_text})"
        f"／失敗理由: {record.get('reason_ja') or reason_ja(record.get('reason'))}"
        f"／失敗 {int(record.get('fail_count') or 0)}回"
        f"／最終失敗 {record.get('last_failed') or '不明'}"
    )


def settings(config):
    """
    Returns:
        tuple[bool, int, float]: enabled, fail threshold and retry seconds from WorldExplore.UnreachableSkip.
            Disabled for a config name string or a config without the group (the routes stay as they were)
    """
    if config is None or isinstance(config, str):
        return False, DEFAULT_FAIL_THRESHOLD, DEFAULT_RETRY_HOURS * 3600.

    def _get(arg, default):
        try:
            value = config.cross_get(CONFIG_TASK, CONFIG_GROUP, arg, default=default)
            if value is not None:
                return value
        except Exception:
            pass
        group = getattr(config, CONFIG_GROUP, None)
        if group is not None:
            return getattr(group, arg, default)
        return default

    try:
        enabled = bool(_get('Enable', False))
        threshold = int(_get('FailThreshold', DEFAULT_FAIL_THRESHOLD) or DEFAULT_FAIL_THRESHOLD)
        hours = int(_get('RetryHours', DEFAULT_RETRY_HOURS) or DEFAULT_RETRY_HOURS)
    except Exception:
        return False, DEFAULT_FAIL_THRESHOLD, DEFAULT_RETRY_HOURS * 3600.
    return enabled, max(1, threshold), max(1, hours) * 3600.


class UnreachableStore:
    def __init__(self, file, config=None):
        """
        Args:
            file (ConfigFile): config/<config name>.unreachable.json
            config (Config | None): the running config, None for no settings (feature off)
        """
        self.file = file
        self.config = config
        self.enabled, self.fail_threshold, self.retry_seconds = settings(config)
        data = file.load()
        points = data.get('points', {}) if isinstance(data, dict) else {}
        self.entries = dict(points) if isinstance(points, dict) else {}
        self.changed = False

    @classmethod
    def for_config(cls, config):
        """
        Args:
            config (Config | str): The config, or its name
        """
        return cls(ConfigFile(config, 'unreachable'), None if isinstance(config, str) else config)

    def __len__(self):
        return len(self.entries)

    def blocked(self, key, now=None):
        """
        Returns:
            bool: True while the place failed FailThreshold times and its retry time has not passed
        """
        if not self.enabled:
            return False
        entry = self.entries.get(key)
        if not entry:
            return False
        now = time.time() if now is None else now
        return now < float(entry.get('retry_at_ts') or 0)

    def record_failure(self, key, plane, position, kind, name='', reason='', now=None, protected=False):
        """
        A failure at a place: the record gets the place for the player and one more failure. From
        FailThreshold failures in a row the place is skipped until `RetryHours` have passed, then it is
        tried again on its own.

        Args:
            key (str): RouteTarget.key
            plane (int): MapPlane id
            position (tuple[float, float]): World (x, z)
            kind (str): RouteTarget.kind
            name (str): Name of the target
            reason (str): Failure reason, one of REASON_JA
            protected (bool): A rare / shiny kibo: protection first, notify the player
        """
        if not self.enabled or kind not in UNREACHABLE_KINDS:
            return None
        now = time.time() if now is None else now
        old = self.entries.get(key, {})
        count = int(old.get('fail_count', 0) or 0) + 1
        location = describe_location(plane, position)
        skip = count >= self.fail_threshold
        reason = str(reason or 'failed')
        protected = bool(protected or reason in PROTECTED_REASONS)
        record = {
            'key': str(key),
            'kind': str(kind),
            'kind_ja': kind_ja(kind),
            'name': str(name or kind_ja(kind)),
            'plane': location['plane_id'],
            'plane_ja': location['plane_ja'],
            'teleport': location['teleport'],
            'teleport_id': location['teleport_id'],
            'region': location['region'],
            'region_id': location['region_id'],
            'direction': location['direction'],
            'distance_m': location['distance_m'],
            'bearing_deg': location['bearing_deg'],
            'coordinates': location['coordinates'],
            'reason': reason,
            'reason_ja': reason_ja(reason),
            'fail_count': count,
            'last_failed': _stamp(now),
            'last_failed_ts': int(now),
            'retry_at': _stamp(now + self.retry_seconds) if skip else '',
            'retry_at_ts': int(now + self.retry_seconds) if skip else 0,
            'skipped': skip,
            'protected': protected,
        }
        record['description'] = format_point(record)
        self.entries[key] = record
        self.changed = True
        if skip and not old.get('skipped'):
            logger.warning(f'Unreachable point: {record["description"]} '
                           f'(skipped for {int(self.retry_seconds // 3600)} h)')
        if skip and old.get('skipped'):
            logger.info(f'Unreachable point failed again: {record["description"]}')
        if protected:
            self._notify_protected(record)
        return record

    def record_success(self, key):
        """
        The place worked: its record is dropped
        """
        if key in self.entries:
            del self.entries[key]
            self.changed = True

    def release(self, key=None):
        """
        Manual release: one record, or every record when key is None

        Returns:
            int: Number of records removed
        """
        if key is None:
            count = len(self.entries)
            self.entries.clear()
        else:
            count = 1 if self.entries.pop(key, None) is not None else 0
        if count:
            self.changed = True
        return count

    def summary(self):
        """
        Returns:
            str: Player-readable list of the records, one line each
        """
        if not self.entries:
            return '到達不能地点の記録はありません'
        return '\n'.join(format_point(entry) for entry in self.entries.values())

    def _notify_protected(self, record):
        line = ('レア・色違いキボは保護を最優先します。通常攻撃では倒さず、この場所は到達不能地点として記録します。'
                f'（解除は UnreachableReset ツールから）')
        logger.warning(f'Protected rare/shiny kibo skipped: {record["description"]}')
        if self.config is None:
            return
        try:
            from module.notify import send
            send(self.config, 'special_kibo', 'レア・色違いキボを保護しました（到達不能地点）',
                 [record['description'], line])
        except Exception as e:
            logger.warning(f'Unreachable protection notification failed (non-fatal): {e}')

    def save(self):
        if not self.changed and not self.enabled:
            return
        self.file.save({
            'updated': _stamp(time.time()),
            'points': dict(sorted(self.entries.items())),
        })
        self.changed = False
