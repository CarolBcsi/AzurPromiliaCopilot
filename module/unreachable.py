"""
走不到的地点 (WorldExplore.UnreachableSkip, off by default): a place she did not get to `FailThreshold` times in a row
is left out of the routes for `RetryHours`, then tried again. config/<config name>.unreachable.json lists these places
for the player, in the language of his messages: kind, name, map, region, the way there from the nearest teleport,
coordinates, reason, how often and when. No UID, no nickname, no picture; like the route record it stays on this PC, in
neither the export of the settings nor the feedback pack.

What counts is the way, and a chest, an egg or a node that shows but is out of reach. A lost fight, a kibo that is not
there today or a special one that is left in peace say nothing about the place, see RouteRecord.failed().

    store = UnreachableStore.for_config(self.config)     # None while the switch is off: no file is read or written
    store.record_failure(key, plane, position, kind, name, reason)
    store.record_success(key)                            # she was there, the place is off the list
    store.left_out(key)                                  # True: not now. False: listed, but its time is over
    store.save()

The tool UnreachableReset (tasks/map/route/unreachable_skip.py) takes every place off the list.
"""
import math
import time
from datetime import datetime

from alasio.logger import logger

from module.config.config_file import ConfigFile
from module.config.texts import player_lang, words

CONFIG_TASK = 'WorldExplore'
CONFIG_GROUP = 'UnreachableSkip'
DEFAULT_FAIL_THRESHOLD = 3
DEFAULT_RETRY_HOURS = 24

# RouteTarget.kind of what the list is for -> (zh-CN, en-US, ja-JP). A node has the name of its item
_NODE = ('采集点', 'Gathering node', '採集ポイント')
KINDS = {
    'chest': ('宝箱', 'Chest', '宝箱'),
    'kibo_egg': ('奇波蛋', 'Kibo egg', 'キボのタマゴ'),
    'kibo': ('奇波', 'Kibo', 'キボ'),
    'boss': ('强敌', 'Boss', '強敵'),
    'enemy_fixed': ('敌人营地', 'Enemy camp', '敵の拠点'),
    'enemy_random': ('敌人营地', 'Enemy camp', '敵の拠点'),
    'minigame': ('探索挑战', 'Exploration challenge', '探索チャレンジ'),
    **dict.fromkeys(('stone', 'ore', 'fruit', 'herb', 'crop', 'tree', 'flower', 'fibre'), _NODE),
}
# What a place is listed for: how the walk ended, or that what stands there could not be used. Nothing else counts
REASONS = {
    'unreachable': ('没有路能走到', 'no way leads there', 'たどり着ける道がない'),
    'stuck': ('路上被挡住', 'stuck on the way', '途中で進めなくなった'),
    'timeout': ('规定时间内没走到', 'not there in time', '時間内に着かなかった'),
    'lost': ('路上丢失了位置', 'lost the position on the way', '途中で現在地を見失った'),
    'arrive_failed': ('走到了附近，但够不着', 'got near, but it is out of reach', '近くまで行けたが届かない'),
}
# From the north clockwise
DIRECTIONS = (
    ('正北', 'north', '北'), ('东北', 'north-east', '北東'), ('正东', 'east', '東'), ('东南', 'south-east', '南東'),
    ('正南', 'south', '南'), ('西南', 'south-west', '南西'), ('正西', 'west', '西'), ('西北', 'north-west', '北西'),
)


def direction_text(bearing, lang):
    """
    Args:
        bearing (float): Degrees clockwise from the north
    """
    return words(lang, *DIRECTIONS[int((bearing % 360 + 22.5) // 45) % 8])


def target_name(target, lang):
    """
    Returns:
        str: What the game calls a RouteTarget: the kibo, the camp, the boss or the item of a node, '' if it has no name
            of its own
    """
    row = None
    if target.kind == 'kibo':
        from tasks.kibo.keywords import KiboSpecies
        row = KiboSpecies.instances.get(target.ref)
    elif target.kind in ('enemy_fixed', 'enemy_random'):
        from tasks.particle.keywords import ParticleCamp
        row = ParticleCamp.instances.get(target.ref)
    elif target.kind == 'boss':
        from tasks.world.keywords import WorldBoss
        row = next((b for b in WorldBoss.instances.values() if b.enemy_group == target.ref), None)
    elif target.item_id:
        from tasks.gather.keywords import GatherItem
        row = GatherItem.instances.get(target.item_id)
    return row.text(lang) if row is not None else ''


def describe_location(plane, position, lang):
    """
    Where a place is, for a player who looks for it on the map

    Args:
        plane (int): MapPlane id
        position (tuple[float, float]): World (x, z)

    Returns:
        dict: map, region, teleport, direction, distance_m; '' and None where the game data has nothing
    """
    from tasks.map.keywords import MapPlane, MapRegion, Teleport
    plane_row, region = MapPlane.instances.get(plane), MapRegion.at(plane, *position)
    out = {
        'map': plane_row.text(lang) if plane_row is not None else '',
        'region': region.text(lang) if region is not None else '',
        'teleport': '', 'direction': '', 'distance_m': None,
    }
    landings = [t for t in Teleport.instances.values() if t.landing and not t.is_gate and t.arrival_plane_id == plane]
    if landings:
        teleport = min(landings, key=lambda t: math.dist(t.landing, position))
        (x, z), (to_x, to_z) = teleport.landing, position
        out.update(teleport=teleport.text(lang), distance_m=round(math.dist(teleport.landing, position)),
                   direction=direction_text(math.degrees(math.atan2(to_x - x, to_z - z)), lang))
    return out


def format_point(entry, lang):
    """
    Returns:
        str: A place of the list in one line. Never coordinates alone
    """
    kind = words(lang, *KINDS[entry['kind']])
    name = f'{kind}{words(lang, "「{}」", " {}", "「{}」").format(entry["name"])}' if entry['name'] else kind
    place = words(lang, '·', ', ', '・').join(filter(None, (entry['map'], entry['region'])))
    x, z = entry['coordinates']
    parts = [name, place]
    if entry['teleport']:
        parts.append(words(lang, '传送点「{0}」{1}方向 {2} 米', '{2} m {1} of the teleport {0}',
                           'テレポート「{0}」から{1}へ {2} m').format(
            entry['teleport'], entry['direction'], entry['distance_m']))
    parts.append(words(lang, '坐标 ({}, {})', 'coordinates ({}, {})', '座標 ({}, {})').format(x, z))
    parts.append(words(lang, *REASONS[entry['reason']]))
    times = words(lang, '连续 {} 次，最近一次 {}', 'failed {} times in a row, last on {}', '連続 {} 回、最後は {}')
    parts.append(times.format(entry['fail_count'], entry['last_failed']))
    if entry['retry_at']:
        again = words(lang, '{} 之后再去', 'not again before {}', '{} 以降にもう一度行く')
        parts.append(again.format(entry['retry_at']))
    return words(lang, '，', ', ', '、').join(filter(None, parts))


def _stamp(moment):
    return datetime.fromtimestamp(moment).strftime('%Y-%m-%d %H:%M')


def _setting(config, arg, default):
    cross_get = getattr(config, 'cross_get', None)
    return cross_get(CONFIG_TASK, CONFIG_GROUP, arg, default=default) if cross_get is not None else default


class UnreachableStore:
    def __init__(self, file, lang='zh-CN', fail_threshold=DEFAULT_FAIL_THRESHOLD, retry_hours=DEFAULT_RETRY_HOURS):
        """
        Args:
            file (ConfigFile): config/<config name>.unreachable.json
            lang (str): Language of the texts in it
        """
        self.file = file
        self.lang = lang
        self.fail_threshold = fail_threshold
        self.retry_seconds = retry_hours * 3600
        # RouteTarget.key, 'farm:<FarmSpot.key>' for the farm -> what format_point() tells, 'last_failed_ts' and
        # 'retry_at_ts'
        self.entries = self._load()
        # Keys changed here since the last save()
        self._changed = set()

    @classmethod
    def for_config(cls, config):
        """
        Args:
            config (Config | str): A name has no settings

        Returns:
            UnreachableStore | None: None while the switch is off
        """
        if isinstance(config, str) or _setting(config, 'Enable', False) is not True:
            return None
        return cls(ConfigFile(config, 'unreachable'), player_lang(config),
                   _setting(config, 'FailThreshold', DEFAULT_FAIL_THRESHOLD),
                   _setting(config, 'RetryHours', DEFAULT_RETRY_HOURS))

    def _load(self):
        points = self.file.load().get('points')
        return {k: v for k, v in points.items() if isinstance(v, dict)} if isinstance(points, dict) else {}

    def __len__(self):
        return len(self.entries)

    def left_out(self, key, now=None):
        """
        Returns:
            bool | None: True while the place is left out, False once its time is over, None if it is not on the list or
                has not failed often enough
        """
        retry_at = self.entries.get(key, {}).get('retry_at_ts')
        if not retry_at:
            return None
        return (time.time() if now is None else now) < retry_at

    def record_failure(self, key, plane, position, kind, name='', reason='unreachable', now=None):
        """
        One more failure at a place, from `FailThreshold` in a row on it is left out for `RetryHours`

        Args:
            key (str): RouteTarget.key
            plane (int): MapPlane id
            position (tuple[float, float]): World (x, z)
            kind (str): One of KINDS
            name (str): target_name()
            reason (str): One of REASONS
        """
        now = time.time() if now is None else now
        count = self.entries.get(key, {}).get('fail_count', 0) + 1
        retry_at = int(now + self.retry_seconds) if count >= self.fail_threshold else 0
        entry = {
            'kind': kind, 'name': name, **describe_location(plane, position, self.lang),
            'coordinates': [round(position[0], 1), round(position[1], 1)],
            'reason': reason, 'fail_count': count,
            'last_failed': _stamp(now), 'last_failed_ts': int(now),
            'retry_at': _stamp(retry_at) if retry_at else '', 'retry_at_ts': retry_at,
        }
        entry['description'] = format_point(entry, self.lang)
        self.entries[key] = entry
        self._changed.add(key)
        if retry_at:
            logger.warning(words(self.lang, '走不到的地点，先不去了：', 'Unreachable place, left out for now: ',
                                 '行けない場所のため、しばらく行きません：') + entry['description'])

    def record_success(self, key):
        """She was there: the place is off the list"""
        if self.entries.pop(key, None) is not None:
            self._changed.add(key)

    def release(self):
        """
        Returns:
            list[str]: Keys of the places taken off the list, all of them
        """
        keys = list(self.entries)
        for key in keys:
            self.record_success(key)
        return keys

    def save(self):
        """Only what changed here: the route record and the farm each have a store of the same file"""
        if not self._changed:
            return
        points = self._load()
        for key in self._changed:
            if key in self.entries:
                points[key] = self.entries[key]
            else:
                points.pop(key, None)
        self.file.save({'points': dict(sorted(points.items()))})
        self.entries = points
        self._changed.clear()
