"""
What one task reads of the account and others need: config/<config name>.account.json

The 星识等级 stands on the main menu only. Grow, Planner and Trial go there and save it, everyone else (home, shops)
takes it from here, also when the Planner is off. Whether 群星的试炼·一 is done shows on the big map, and decides which
kibo live at a part of the camps.
"""
import time

from module.base.server_day import server_day
from module.config.config_file import ConfigFile

ACCOUNT_FILE = 'account'
# 星识 at which 群星的试炼·一 opens (quest 400201), and days a lower one on file proves that it is not done: a player
# who goes on may have finished it since
FIRST_TRIAL_LEVEL = 25
FIRST_TRIAL_DAYS = 3


def player_level_save(config, level):
    """
    Args:
        config (Config):
        level (int): 星识等级 as read, 0 (unreadable) is not saved
    """
    if level <= 0 or getattr(config, 'is_template_config', False):
        return
    file = ConfigFile(config, ACCOUNT_FILE)
    data = file.load() if file.exists() else {}
    data['player_level'] = int(level)
    data['player_level_time'] = int(time.time())
    file.save(data)


def player_level_today(config):
    """
    Returns:
        int: The 星识等级 read on this game day, 0 if none was: an older one may be too low by now
    """
    file = ConfigFile(config, ACCOUNT_FILE)
    data = file.load() if not getattr(config, 'is_template_config', False) and file.exists() else {}
    return int(data.get('player_level') or 0) if server_day(data.get('player_level_time') or 0) == server_day() else 0


def player_level_load(config):
    """
    Returns:
        int: The last 星识等级 read, 0 if none was
    """
    file = ConfigFile(config, ACCOUNT_FILE)
    return int(file.load().get('player_level') or 0) if file.exists() else 0


def first_trial_save(config):
    """
    群星的试炼·一 is done: the big map shows the level of a map (system_unlock 311 asks for the quest 400201)

    Args:
        config (Config):
    """
    if getattr(config, 'is_template_config', False):
        return
    file = ConfigFile(config, ACCOUNT_FILE)
    data = file.load() if file.exists() else {}
    if not data.get('first_trial'):
        data['first_trial'] = True
        file.save(data)


def first_trial_load(config):
    """
    Returns:
        bool | None: If 群星的试炼·一 is done, None if nothing tells: 星识 is high enough, or was read long ago or never
    """
    if getattr(config, 'is_template_config', False):
        return None
    file = ConfigFile(config, ACCOUNT_FILE)
    data = file.load() if file.exists() else {}
    if data.get('first_trial') or config.cross_get('WorldTrial', 'WorldTrial', 'Done', default=0):
        return True
    recent = time.time() - (data.get('player_level_time') or 0) < FIRST_TRIAL_DAYS * 86400
    return False if recent and 0 < int(data.get('player_level') or 0) < FIRST_TRIAL_LEVEL else None
