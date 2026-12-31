"""
A config written before the chores of the homestead became tasks of their own: its values of HomeCook, HomeHatch and
HomeProduce under the Home task are carried over to the new tasks when the config is loaded, once.
"""
import os
import uuid

import msgspec
import pytest
from alasio.config.table.config import AlasioConfigTable, ConfigRow
from alasio.config.table.key import AlasioKeyTable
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

    @staticmethod
    def only_cook(name, task, value):
        table = AlasioConfigTable(name)
        table.delete(task='Home', group='HomeCook')
        table.insert_row(ConfigRow(task=task, group='HomeCook', value=msgspec.msgpack.encode(value)))

    @pytest.mark.parametrize('task', ['HomeCook', 'Home'])
    def test_one_dish_becomes_a_list(self, old_config, task):
        # v0.4.80 and older: HomeCook.Recipe was one dish. `Home`: the group of 2026-12-03 as well
        self.only_cook(old_config, task, {'Recipe': 'HomeCooking_1017', 'TargetStock': 33})
        cook = Config(old_config, task='HomeCook')
        assert cook.HomeCook.Recipe == ('HomeCooking_1017',) and cook.HomeCook.TargetStock == 33
        assert cook.cross_get('HomeCook', 'HomeCook', 'Recipe') == ('HomeCooking_1017',)
        # a list, also an empty one, is left alone
        cook.HomeCook.Recipe = ()
        assert redirect_events(AlasioConfigTable(old_config).select()) == ([], [])
        Config._redirected.discard(old_config)
        assert Config(old_config, task='HomeCook').HomeCook.Recipe == ()

    def test_default_dish(self, old_config):
        assert Config(old_config, task='HomeCook').HomeCook.Recipe == ('HomeCooking_1051',)

    def test_changed_in_the_gui_before_the_scheduler_ran(self, old_config):
        # the GUI writes the whole group: a dish it cannot read would be gone
        from alasio.config.entry.model import ConfigSetEvent
        from module.gui.config_transfer import redirect_all
        self.only_cook(old_config, 'HomeCook', {'Recipe': 'HomeCooking_1017'})
        AlasioKeyTable(old_config).mod_set('example')
        before = rows(old_config)
        redirect_all()
        assert rows(old_config) == before
        AlasioKeyTable(old_config).mod_set('apc')
        redirect_all()
        assert rows(old_config)['HomeCook', 'HomeCook']['Recipe'] == ['HomeCooking_1017']
        event = ConfigSetEvent(task='HomeCook', group='HomeCook', arg='TargetStock', value=50)
        assert Config('template').mod.config_set(old_config, event)[0]
        cook = Config(old_config, task='HomeCook')
        assert cook.HomeCook.Recipe == ('HomeCooking_1017',) and cook.HomeCook.TargetStock == 50

    def test_upgrade_legacy_kibo_farm_species_and_target_dna(self):
        name = f'test_redirect_{uuid.uuid4().hex[:8]}'
        table = AlasioConfigTable(name)
        try:
            table.upsert_row(
                ConfigRow(
                    task='KiboCatch',
                    group='KiboCatch',
                    value=msgspec.msgpack.encode({'FarmSpecies': '森彩灵蝶'}),
                )
            )
            table.upsert_row(
                ConfigRow(
                    task='KiboPlanner',
                    group='KiboPlannerSlot1',
                    value=msgspec.msgpack.encode({'TargetDna': '全能|无孔不入'}),
                )
            )
            Config._redirected.discard(name)
            catch_cfg = Config(name, task='KiboCatch')
            assert catch_cfg.KiboCatch.FarmSpecies == 'KiboSpecies_500185'

            planner_cfg = Config(name, task='KiboPlanner')
            assert planner_cfg.KiboPlannerSlot1.TargetDna == ('KiboDna_533821', 'KiboDna_533815')

            # Idempotent after upgrade: no more redirect events emitted
            events, old = redirect_events(table.select())
            assert events == [] and old == []
        finally:
            Config._redirected.discard(name)
            for suffix in ('', '-wal', '-shm'):
                file = os.path.join(str(env.PROJECT_ROOT), 'config', f'{name}.db{suffix}')
                if os.path.exists(file):
                    os.remove(file)
