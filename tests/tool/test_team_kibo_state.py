"""TeamSet's kibo pass keeps previews read-only and retires its leveling queue with the action that owns it."""
from types import SimpleNamespace

import pytest
from alasio.ext import env
from alasio.ext.path import PathStr

import tasks.tool.team as team_module
from tasks.tool.team_guide import Owned


@pytest.fixture
def team(monkeypatch, tmp_path):
    monkeypatch.setattr(env, 'PROJECT_ROOT', PathStr.new(str(tmp_path)))
    (tmp_path / 'config').mkdir()
    cfg = SimpleNamespace(
        config_name='team_kibo_state_test',
        TeamSet=SimpleNamespace(KiboMode='guide', KiboHome='skip', DryRun=True),
        combat={},
    )
    tool = team_module.TeamSet.__new__(team_module.TeamSet)
    tool.config = cfg
    tool.device = SimpleNamespace(screenshot=lambda: None)
    tool.team_land = lambda: True
    tool.team_goto = lambda: True
    tool.team_squad_active = lambda: 1
    tool.team_quick_open = lambda: True
    tool.team_quick_close = lambda: None
    tool.team_slots_kibo = lambda: [('菜鸡', 80), ('', 0), ('', 0)]
    tool.ui_goto_main = lambda: None
    tool.team_squad_select = lambda index: True

    high = Owned(1, 0, 0, '菜鸡', 80)
    want = Owned(2, 3, 4, '星云伊欧', 1)
    tool.team_squad_open_read = lambda index: ({
        1: {
            'names': ['源千代', '兰香子', '星临者'],
            'levels': {'源千代': 80, '兰香子': 80, '星临者': 80},
            'kibo': [['菜鸡', 80], ['', 0], ['', 0]],
        }
    }.get(index))
    tool.team_kibo_open = lambda slot: True
    tool.team_kibo_scan = lambda identify_home=False, own=None: [
        high, want, Owned(1, 0, 2, '怯影之翼', 1), Owned(1, 0, 3, '黑白无安', 1),
    ]
    tool.team_kibo_choose = lambda names, left, levels, mode, current=None: {
        '源千代': high, '兰香子': None, '星临者': None,
    }
    tool.team_squad_put_kibo = lambda index, names, chosen, current: (
        {'源千代': chosen['源千代'].name} if chosen.get('源千代') else {}, False
    )
    monkeypatch.setattr(team_module, 'guide_targets', lambda names, left, levels, chosen: {'源千代': want})
    return tool, cfg, tmp_path / 'config'


def test_kibo_preview_writes_no_state_even_when_old_files_exist(team):
    tool, _, config = team
    team_module.team_file(tool.config.config_name).save({
        'kibo_targets': [{'squad': 99, 'member': '既有队列', 'kibo': '占位'}],
        'keep': 'unchanged',
    })
    team_module.backup_file(tool.config.config_name).save({
        'history': [{'time': 1, 'squads': {'1': {'names': ['旧'], 'kibo': [['旧奇波', 1]]}}}]
    })
    team_before = (config / 'team_kibo_state_test.team.json').read_bytes()
    backup_before = (config / 'team_kibo_state_test.team_backup.json').read_bytes()

    assert tool.team_kibo_pass(restore=False) == 0

    assert (config / 'team_kibo_state_test.team.json').read_bytes() == team_before
    assert (config / 'team_kibo_state_test.team_backup.json').read_bytes() == backup_before


def test_real_kibo_pass_saves_queue_and_restore_clears_it(team):
    tool, cfg, config = team
    cfg.TeamSet.DryRun = False

    assert tool.team_kibo_pass(restore=False) == 0  # plan matches the kibo already carried, so none is rewritten
    state = team_module.team_file(tool.config.config_name).load()
    backup = team_module.backup_last(tool.config.config_name)
    assert state['kibo_targets'] == [{
        'squad': 1, 'member': '源千代', 'kibo': '星云伊欧', 'level': 1,
        'house': 2, 'row': 3, 'col': 4, 'current': '菜鸡', 'current_level': 80,
    }]
    assert backup['squads']['1']['kibo'][0] == ['菜鸡', 80]

    # Restore invalidates the guide queue, even when every squad already carries the backed-up kibo.
    assert tool.team_kibo_pass(restore=True) == 0
    restored = team_module.team_file(tool.config.config_name).load()
    assert restored['kibo_targets'] == []
    assert restored['kibo']['1']['源千代'] == '菜鸡'
