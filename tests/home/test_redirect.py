"""
A config written before the chores of the homestead became tasks of their own: its values of HomeCook, HomeHatch and
HomeProduce under the Home task are carried over to the new tasks when the config is loaded, once.
"""
import os
import uuid

import msgspec
import pytest
from alasio.config.table.config import AlasioConfigTable, ConfigRow
from alasio.ext import env

from module.config.config import Config
from module.config.redirect import REDIRECT_GROUPS, redirect_events

OLD_ROWS = {
    # the owner's config of 2026-12-03: production for the orders switched on
    ('Home', 'HomeProduce'): {'Enable': True, 'MaterialReserve': 50},
    ('Home', 'HomeHatch'): {'Incubate': False, 'CardReserve': 5},
    ('Home', 'HomeCook'): {'Enable': False, 'TargetStock': 2},
    # groups that stay where they are
    ('Home', 'HomeFeed'): {'TargetSatiety': 1500},
}


@pytest.fixture
def old_config():
    name = f'test_redirect_{uuid.uuid4().hex[:8]}'
    table = AlasioConfigTable(name)
    for (task, group), value in OLD_ROWS.items():
        table.upsert_row(ConfigRow(task=task, group=group, value=msgspec.msgpack.encode(value)))
    yield name
    for suffix in ('', '-wal', '-shm'):
        file = os.path.join(str(env.PROJECT_ROOT), 'config', f'{name}.db{suffix}')
        if os.path.exists(file):
            os.remove(file)


def rows(name):
    return {(r.task, r.group): msgspec.msgpack.decode(r.value) for r in AlasioConfigTable(name).select()}


class TestRedirect:
    def test_events(self):
        events, old = redirect_events([ConfigRow(task='Home', group='HomeProduce',
                                                 value=msgspec.msgpack.encode({'Enable': True, 'Orders': 'high'}))])
        assert old == [('Home', 'HomeProduce')]
        # the Enable of the group is the switch of the task now
        assert [(e.task, e.group, e.arg, e.value) for e in events] == [
            ('HomeProduce', 'Scheduler', 'Enable', True), ('HomeProduce', 'HomeProduce', 'Orders', 'high')]
        assert set(REDIRECT_GROUPS.values()) == {'HomeCook', 'HomeHatch', 'HomeProduce'}

    def test_old_config(self, old_config):
        Config(old_config, task='Home')
        produce = Config(old_config, task='HomeProduce')
        assert produce.Scheduler.Enable is True
        assert produce.HomeProduce.MaterialReserve == 50
        hatch = Config(old_config, task='HomeHatch')
        assert hatch.HomeHatch.Incubate is False and hatch.HomeHatch.CardReserve == 5
        cook = Config(old_config, task='HomeCook')
        assert cook.Scheduler.Enable is False and cook.HomeCook.TargetStock == 2
        # the old rows are gone, the groups that stayed are untouched
        stored = rows(old_config)
        assert not any(key in stored for key in REDIRECT_GROUPS)
        assert stored[('Home', 'HomeFeed')] == {'TargetSatiety': 1500}

    def test_once(self, old_config):
        Config(old_config, task='Home')
        # the user switches production off afterwards: a later load keeps it off
        produce = Config(old_config, task='HomeProduce')
        produce.Scheduler.Enable = False
        Config._redirected.discard(old_config)
        assert Config(old_config, task='HomeProduce').Scheduler.Enable is False
