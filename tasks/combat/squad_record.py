"""
Levels of the active combat squad, as last read on 角色 (tasks/grow/grow.py team_members), for tasks that weigh a fight
against them without opening the page. Who needs them and finds none that are recent reads them once:
squad_levels_read(). config/<config>.squad.json: {"levels": [..], "time": unix}.
"""
import time

from alasio.logger import logger

from module.config.config_file import ConfigFile

# A reading older than this is not trusted: the squad may have changed (another preset, level-ups)
SQUAD_FRESH = 7 * 86400


def squad_save(config, levels, now=None):
    """
    Args:
        config (Config | str):
        levels (list[int]): Character levels of the active squad
    """
    levels = [int(level) for level in levels if level]
    if levels:
        ConfigFile(config, 'squad').save({'levels': levels, 'time': int(time.time() if now is None else now)})


def team_level(config):
    """
    Args:
        config (Config):

    Returns:
        int | None: Level of the weakest character of the team as Grow read it on 角色 (GrowTeamLevel), else as
            squad_levels() has it, None if neither is known
    """
    config.GrowTeamLevel.update()
    if config.GrowTeamLevel.Value:
        return int(config.GrowTeamLevel.Value)
    levels = squad_levels(config)
    return min(levels) if levels else None


def team_strongest(config):
    """
    Args:
        config (Config):

    Returns:
        int | None: Level of the strongest character of the active squad. Where only its weakest is known
            (squad_levels() too old), that one: the strongest is no lower. None if neither is known
    """
    levels = squad_levels(config)
    return max(levels) if levels else team_level(config)


def squad_levels(config, now=None):
    """
    Returns:
        list[int] | None: Levels of the active squad, None if never read or older than SQUAD_FRESH
    """
    file = ConfigFile(config, 'squad')
    if not file.exists():
        return None
    data = file.load() or {}
    levels = data.get('levels') or []
    if not levels or (time.time() if now is None else now) - int(data.get('time', 0)) > SQUAD_FRESH:
        return None
    return [int(level) for level in levels]


def squad_levels_read(ui):
    """
    squad_levels(), read on 角色 first where they are missing or too old. Nothing else did that for a player whose
    成长养成 is off: the strongholds with guards of a known level were passed over for good (JP, 01-01).

    Args:
        ui (UI): Of any task, tried once by each

    Returns:
        list[int] | None: None if they could not be read either

    Pages:
        in: page_main
        out: page_main
    """
    levels = squad_levels(ui.config)
    if levels or getattr(ui, '_squad_levels_tried', False):
        return levels
    ui._squad_levels_tried = True
    from tasks.grow.grow import Grow
    from tasks.grow.keywords import GrowLine

    logger.info('The levels of the squad are not known or a week old, reading them on 角色')
    grow = Grow(config=ui.config, device=ui.device)
    try:
        grow.character_enter()
        grow.team_members(GrowLine.hero(), 0)
    finally:
        grow.ui_goto_main()
    return squad_levels(ui.config)
