"""
Config values of groups that moved to another task, carried over once when a config is loaded (ALAS
module/config/config_updater.py ConfigUpdater.redirection; Alasio has none).

A moved group keeps its name: the row (old task, group) of the user's config is read, its args are written to
(new task, group) through the validation of the config, an arg that became the switch of the new task to
(new task, Scheduler), then the old row is deleted, so a value is carried over once and a later change stays.
"""
import msgspec
from alasio.config.entry.model import ConfigSetEvent
from alasio.config.table.config import AlasioConfigTable
from alasio.logger import logger

# (old task, group) -> new task
REDIRECT_GROUPS = {
    # 2026-12-03: the chores of the homestead with a timing of their own became tasks
    ('Home', 'HomeCook'): 'HomeCook',
    ('Home', 'HomeHatch'): 'HomeHatch',
    ('Home', 'HomeProduce'): 'HomeProduce',
}
# The arg of a moved group that became the Scheduler.Enable of its new task
REDIRECT_SWITCH = 'Enable'


def redirect_events(rows):
    """
    Args:
        rows (list[ConfigRow]): Rows of a config

    Returns:
        tuple[list[ConfigSetEvent], list[tuple[str, str]]]: The values to set, the (task, group) of the old rows
    """
    events = []
    old = []
    for row in rows:
        task = REDIRECT_GROUPS.get((row.task, row.group))
        if task is None:
            continue
        old.append((row.task, row.group))
        for arg, value in msgspec.msgpack.decode(row.value).items():
            if arg == REDIRECT_SWITCH:
                events.append(ConfigSetEvent(task=task, group='Scheduler', arg='Enable', value=value))
            else:
                events.append(ConfigSetEvent(task=task, group=row.group, arg=arg, value=value))
    return events, old


def config_redirect(config):
    """
    Carry the values of the moved groups of a config over to their new tasks, once.

    Args:
        config (Config): Before its rows are cached

    Returns:
        int: Values carried over
    """
    if config.is_template_config:
        return 0
    table = AlasioConfigTable(config.config_name)
    events, old = redirect_events(table.select())
    if not old:
        return 0
    done = 0
    for event in events:
        success, responses = config.mod.config_set(config.config_name, event)
        if success:
            done += 1
            logger.info(f'Config redirect: {event.task}.{event.group}.{event.arg} = {event.value}')
        else:
            logger.warning(f'Config redirect: {event.task}.{event.group}.{event.arg} = {event.value} not taken, '
                           f'{responses[0].error if responses else ""}')
    for task, group in old:
        table.delete(task=task, group=group)
    logger.info(f'Config "{config.config_name}": {done} values of moved groups carried over')
    return done
