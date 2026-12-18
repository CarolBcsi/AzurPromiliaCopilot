"""
30-second onboarding presets for AzurPromiliaCopilot (APC).

Applies curated, player-facing task schedules and safety options while strictly
forbidding mutations to device credentials, notification secrets, or currency /
gacha spending settings.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Dict, List, Tuple

from alasio.logger import logger

_MISSING = object()

# Every task that is on in a fresh config is in the casual preset too, so no preset turns a default off.
# Chest runs here in its daily mode only (the respawning field chests: the weekly 开启10个野外随机宝箱)
CASUAL_TASKS: Tuple[str, ...] = (
    'DataUpdate',
    'Freebies',
    'DailyQuest',
    'BattlePass',
    'Shop',
    'Home',
    'HomeCook',
    'HomeMill',
    'HomeHatch',
    'HomeProduce',
    'Dungeon',
    'Weekly',
    'Crisis',
    'Planner',
    'KiboPlanner',
    'BagBox',
    'Affinity',
    'KiboCodex',
    'KiboDuel',
    'KiboCatch',
    'Chest',
    'MainQuestClear',
    'Oculus',
    'Training',
)

FULL_AUTO_EXTRA_TASKS: Tuple[str, ...] = (
    'Explore',
    'WorldExplore',
    'Gather',
)

SHINY_HUNTER_EXTRA_TASKS: Tuple[str, ...] = (
    'Stroll',
    'WorldFight',
)

FULL_AUTO_TASKS: Tuple[str, ...] = CASUAL_TASKS + FULL_AUTO_EXTRA_TASKS
SHINY_HUNTER_TASKS: Tuple[str, ...] = FULL_AUTO_TASKS + SHINY_HUNTER_EXTRA_TASKS

# Tasks that presets must NEVER touch: device connection, cloud login, notifications,
# static restart schedulers, redemption codes, or currency-spending exchanges
FORBIDDEN_TASKS = frozenset({
    'Device',
    'Alas',
    'Dashboard',
    'RestartDevice',
    'RestartGame',
    'DeviceCheck',
    'CloudLogin',
    'PresetApply',
    'ExploreReset',
    'SpecialExchange',
    'Redeem',
})

# Groups that presets must NEVER mutate (credentials, serials, OnePush, shop spenders)
FORBIDDEN_GROUPS = frozenset({
    'Emulator',
    'EmulatorInfo',
    'Error',
    'Optimization',
    'Game',
    'CloudGame',
    'ShopCrisis',
    'ShopDusk',
    'ShopStarTrack',
    'ShopShiny',
    'SpecialExchange',
    'Redeem',
    'PresetApply',
    'ExploreReset',
})

# Case-insensitive arg name fragments that are strictly off-limits for presets
FORBIDDEN_ARG_FRAGMENTS: Tuple[str, ...] = (
    'serial',
    'onepush',
    'secret',
    'token',
    'password',
    'passwd',
    'cookie',
    'credential',
    'auth',
    'cdk',
    'apikey',
    'api_key',
    'gacha',
    'soulchoice',
    'weeklyspend',
    'coinreserve',
    'dailyspend',
    'buyseeds',
    'shellreserve',
    'packagename',
    'browserpath',
    'customurl',
)


@dataclass(frozen=True)
class PresetSpec:
    """Validated onboarding preset definition."""
    key: str
    name: str
    description: str
    enable_tasks: Tuple[str, ...]
    disable_tasks: Tuple[str, ...]
    options: Tuple[Tuple[str, str, str, Any], ...] = ()


# Not in any preset: Grow spends experience materials and 尤尼, the owner's rule keeps it opt-in. Its daily
# level-ups are 60 of the 100 daily activity points, the presets tell the player where to switch it on
GROW_HINT = ('养成默认关闭：每天各升一次角色 / 灵子 / 奇波等级可拿 60 点日常活跃（3 项各 20），'
             '会消耗经验材料与尤尼，需要时在「养成与规划 → 养成」开启。')

PRESETS: Dict[str, PresetSpec] = {
    'casual': PresetSpec(
        key='casual',
        name='佛系清日常',
        description='自动清理每日与每周基础日常：领福利、清日常与游记、逛商店、家园收菜做饭孵蛋与生产订单材料、清体力委托、周本、危机讨伐、奇波对决、每天星结几只野生奇波（凑满游记周常星结20只），'
                    '每天开一轮刷新的野外宝箱（周常开启10个野外随机宝箱），轻松省心。' + GROW_HINT,
        enable_tasks=CASUAL_TASKS,
        disable_tasks=FULL_AUTO_EXTRA_TASKS + SHINY_HUNTER_EXTRA_TASKS,
        options=(
            ('Chest', 'Chest', 'DailyOnly', True),
        ),
    ),
    'full_auto': PresetSpec(
        key='full_auto',
        name='全自动长草',
        description='在佛系清日常的基础上开启大世界探索、激活传送点、全部野外宝箱与自动采集，'
                    '适合长时间托管持续囤积资源。' + GROW_HINT,
        enable_tasks=FULL_AUTO_TASKS,
        disable_tasks=SHINY_HUNTER_EXTRA_TASKS,
        options=(
            ('Chest', 'Chest', 'DailyOnly', False),
        ),
    ),
    'shiny_hunter': PresetSpec(
        key='shiny_hunter',
        name='通宵刷闪与刷奇波',
        description='在全自动长草的基础上开启全图巡游与大世界精英清剿，'
                    '并强制开启异色/星彩首领避让保护，避免误杀闪光。' + GROW_HINT,
        enable_tasks=SHINY_HUNTER_TASKS,
        disable_tasks=(),
        options=(
            ('Chest', 'Chest', 'DailyOnly', False),
            ('KiboCatch', 'KiboCatch', 'ShinyBossAction', 'abort'),
            ('WorldFight', 'WorldFight', 'ShinyBossAction', 'abort'),
        ),
    ),
}


def validate_preset_change(task: str, group: str, arg: str, value: Any) -> None:
    """
    Ensure a single preset mutation never touches sensitive or spending-related fields.

    Raises:
        ValueError: If the target key violates safety rules
    """
    if task in FORBIDDEN_TASKS:
        raise ValueError(f'Preset may not modify forbidden task: {task}.{group}.{arg}')
    if group in FORBIDDEN_GROUPS:
        raise ValueError(f'Preset may not modify forbidden group: {task}.{group}.{arg}')
    lower_arg = arg.lower()
    for fragment in FORBIDDEN_ARG_FRAGMENTS:
        if fragment in lower_arg:
            raise ValueError(f'Preset may not modify sensitive arg: {task}.{group}.{arg}')
    if group == 'Scheduler' and arg == 'Enable' and not isinstance(value, bool):
        raise ValueError(f'Scheduler.Enable must be bool, got {value!r} for {task}')


def preset_changes(preset_name: str) -> Dict[Tuple[str, str, str], Any]:
    """
    Expand a preset into an ordered mapping of (task, group, arg) -> target value,
    running safety validation on every entry.
    """
    spec = PRESETS.get(preset_name)
    if spec is None:
        raise ValueError(f'Unknown preset {preset_name!r}, expected one of {sorted(PRESETS)}')

    changes: Dict[Tuple[str, str, str], Any] = {}
    for task in spec.enable_tasks:
        validate_preset_change(task, 'Scheduler', 'Enable', True)
        changes[(task, 'Scheduler', 'Enable')] = True
    for task in spec.disable_tasks:
        validate_preset_change(task, 'Scheduler', 'Enable', False)
        changes[(task, 'Scheduler', 'Enable')] = False
    for task, group, arg, value in spec.options:
        validate_preset_change(task, group, arg, value)
        changes[(task, group, arg)] = value
    return changes


def list_presets() -> List[Dict[str, Any]]:
    """Return player-facing Chinese metadata for all onboarding presets."""
    return [
        {
            'key': spec.key,
            'name': spec.name,
            'description': spec.description,
            'enable_tasks': list(spec.enable_tasks),
            'disable_tasks': list(spec.disable_tasks),
        }
        for spec in PRESETS.values()
    ]


def apply_preset(config, preset_name: str, dry_run: bool = False) -> Dict[str, Dict[str, Any]]:
    """
    Apply an onboarding preset to `config` and return the exact diff of changed keys.

    Args:
        config (Config): Target APC config instance
        preset_name (str): Key in PRESETS ('casual', 'full_auto', 'shiny_hunter')
        dry_run (bool): When True, compute and return the diff without modifying `config`

    Returns:
        dict[str, dict[str, Any]]: Mapping of 'Task.Group.Arg' -> {'old': old_value, 'new': new_value}
            containing only keys whose value actually changes
    """
    changes = preset_changes(preset_name)

    # Validate every target task/group exists in task index when available
    mod = getattr(config, 'mod', None)
    task_index = mod.task_index_data() if mod is not None and hasattr(mod, 'task_index_data') else None

    pending: List[Tuple[str, str, str, Any, Any]] = []
    for (task, group, arg), target in changes.items():
        if task_index is not None:
            task_ref = task_index.get(task)
            if task_ref is None or group not in task_ref.group:
                raise ValueError(f'Preset key not in task index: {task}.{group}.{arg}')
        old = config.cross_get(task, group, arg, default=_MISSING)
        if old is _MISSING:
            raise ValueError(f'Preset key not found in config: {task}.{group}.{arg}')
        if old != target:
            pending.append((task, group, arg, old, target))

    diff: Dict[str, Dict[str, Any]] = {
        f'{task}.{group}.{arg}': {'old': old, 'new': target}
        for task, group, arg, old, target in pending
    }

    if dry_run or not pending:
        return diff

    spec = PRESETS[preset_name]
    logger.info(f'Applying preset "{spec.key}" ({spec.name}): {len(pending)} keys changed')
    batch_set = getattr(config, 'batch_set', None)
    if callable(batch_set):
        with batch_set():
            for task, group, arg, _old, target in pending:
                config.cross_set(task, group, arg, target)
    else:
        for task, group, arg, _old, target in pending:
            config.cross_set(task, group, arg, target)
    return diff
