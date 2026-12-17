"""
Alasio Tool task for applying 30-second onboarding presets from the GUI or CLI.

Runs completely offline (no ADB / CloudWeb device connection) and strictly delegates
all mutations to `module.config.presets.apply_preset`, guaranteeing that device
credentials, notification secrets, and currency / gacha spending settings are never
modified.
"""
from __future__ import annotations

from typing import Any, Dict, List, Tuple

from alasio.base.scheduler.task_entry import alasio_task
from alasio.logger import logger

from module.base.base import ModuleBase
from module.config.config import Config
from module.config.presets import GROW_HINT, PRESETS, apply_preset

# Player-facing Chinese names aligned with module/config/_index/nav.index.json
TASK_ZH_NAMES: Dict[str, str] = {
    'DataUpdate': '数据更新',
    'Freebies': '免费福利',
    'DailyQuest': '每日活跃',
    'BattlePass': '普罗米利亚游记',
    'Shop': '商店',
    'Home': '家园',
    'HomeCook': '烹饪锅',
    'HomeHatch': '孵化桩',
    'HomeProduce': '生产订单材料',
    'Dungeon': '日常委托',
    'Weekly': '往厄残影',
    'Crisis': '危机讨伐',
    'Planner': '养成规划',
    'KiboPlanner': '奇波规划',
    'KiboCodex': '奇波图鉴',
    'KiboDuel': '奇波对决',
    'Explore': '激活传送点',
    'WorldExplore': '大世界探索收集',
    'Chest': '野外宝箱',
    'Gather': '采集',
    'Stroll': '全图逛街',
    'KiboCatch': '星结奇波',
    'WorldFight': '野外头目',
}


def _task_label(task: str) -> str:
    zh = TASK_ZH_NAMES.get(task)
    return f'{zh} [{task}]' if zh else task


def _format_value(value: Any) -> str:
    if isinstance(value, bool):
        return '开启 (True)' if value else '关闭 (False)'
    return str(value)


def apply_and_log_preset(config: Any, profile: str, dry_run: bool = False) -> Dict[str, Dict[str, Any]]:
    """
    Apply (or preview) a curated onboarding preset and emit a structured Chinese summary
    to the Alasio logger.

    Args:
        config (Config): Target APC config instance
        profile (str): Preset key ('casual', 'full_auto', 'shiny_hunter')
        dry_run (bool): When True, compute and log the diff without modifying `config`

    Returns:
        dict[str, dict[str, Any]]: Exact diff returned by `apply_preset`
    """
    spec = PRESETS.get(profile)
    if spec is None:
        # Delegate to apply_preset to raise the canonical ValueError
        return apply_preset(config, profile, dry_run=dry_run)

    logger.hr('一键方案配置 / Onboarding Preset', level=1)
    logger.attr('推荐方案 (Profile)', f'{spec.name} ({spec.key})')
    logger.attr('执行模式 (Mode)', '仅预览 (DryRun，不写入配置)' if dry_run else '立即应用 (写入配置)')
    logger.info(f'方案说明：{spec.description}')

    diff = apply_preset(config, profile, dry_run=dry_run)

    enabled: List[Tuple[str, Dict[str, Any]]] = []
    disabled: List[Tuple[str, Dict[str, Any]]] = []
    other: List[Tuple[str, Dict[str, Any]]] = []
    for key, entry in diff.items():
        if key.endswith('.Scheduler.Enable') and entry['new'] is True:
            enabled.append((key, entry))
        elif key.endswith('.Scheduler.Enable') and entry['new'] is False:
            disabled.append((key, entry))
        else:
            other.append((key, entry))

    logger.hr('变更摘要 / Summary', level=2)
    logger.attr('变更项数', len(diff))

    if not diff:
        logger.info(f'当前配置已完全符合「{spec.name}」方案，无需修改任何选项（共 0 项变更）。')
    else:
        verb = '将变更' if dry_run else '已变更'
        if enabled:
            logger.info(f'【{verb} · 开启任务】共 {len(enabled)} 项：')
            for key, entry in enabled:
                task = key.split('.', 1)[0]
                logger.info(
                    f'  + {_task_label(task)} | {key}: '
                    f'{_format_value(entry["old"])} -> {_format_value(entry["new"])}'
                )
        if disabled:
            logger.info(f'【{verb} · 关闭任务】共 {len(disabled)} 项：')
            for key, entry in disabled:
                task = key.split('.', 1)[0]
                logger.info(
                    f'  - {_task_label(task)} | {key}: '
                    f'{_format_value(entry["old"])} -> {_format_value(entry["new"])}'
                )
        if other:
            logger.info(f'【{verb} · 安全与参数选项】共 {len(other)} 项：')
            for key, entry in other:
                task = key.split('.', 1)[0]
                logger.info(
                    f'  * {_task_label(task)} | {key}: '
                    f'{_format_value(entry["old"])} -> {_format_value(entry["new"])}'
                )

    logger.hr('可选开启 / Opt-in', level=2)
    logger.info(GROW_HINT)

    logger.hr('安全边界 / Safety', level=2)
    logger.info('未改动设备连接、云游戏账号凭证、推送通知、兑换码或任何消耗货币/抽卡/自选礼盒相关设置。')
    if dry_run:
        logger.info(f'预览完成：共检测到 {len(diff)} 项待变更设置；关闭「仅预览」后再次运行即可正式生效。')
    else:
        logger.info(f'方案「{spec.name}」已正式生效（共更新 {len(diff)} 项设置）。')

    return diff


class PresetApply(ModuleBase):
    """
    GUI Tool card for 30-second onboarding presets.

    Reads `PresetApply.Profile` and `PresetApply.DryRun`, applies the selected preset
    safely via `module.config.presets.apply_preset`, and logs every changed (or previewed)
    setting to the tool card log without touching any game device.
    """

    def __init__(self, config, device=None, task=''):
        # Presets only modify config; never instantiate a live ADB / CloudWeb device.
        if isinstance(config, str):
            config = Config(config, task=task)
        elif task:
            config.task = task
        self.config = config
        self.device = device
        self.interval_timer = {}

    @alasio_task('PresetApply')
    def run(self):
        profile = self.config.PresetApply.Profile
        dry_run = bool(getattr(self.config.PresetApply, 'DryRun', False))
        return apply_and_log_preset(self.config, profile, dry_run=dry_run)
