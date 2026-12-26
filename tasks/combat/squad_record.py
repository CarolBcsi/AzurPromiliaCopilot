"""
Levels of the active combat squad, as last read on 角色 (tasks/grow/grow.py team_members), for tasks that weigh a fight
against them without opening the page. config/<config>.squad.json: {"levels": [..], "time": unix}.
"""
import time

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
