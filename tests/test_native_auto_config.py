"""Registry-driven configuration only; no device construction or game inputs."""
import copy
import json
import sqlite3

import msgspec
import pytest
import yaml

import dashboard as d
from module.combat import stage_registry
from module.config.gen import native_auto_documents, native_auto_groups
from module.config.routine import routine_model

SERIAL = '127.0.0.1:15562'
FIELDS = {'Enabled', 'Schedule', 'Priority', 'Difficulty', 'MaxRuns',
          'ResourceCap', 'Reserve', 'Multiplier'}
SUPPORTED = 'NativeAutoCrisisHerbsII'
UNSUPPORTED = 'NativeAutoCrisisWindIII'


def change(arg, value, group=SUPPORTED):
    return {'task': 'DailyRoutine', 'group': group, 'arg': arg, 'value': value}


@pytest.fixture
def root(tmp_path):
    (tmp_path / '.venv').symlink_to(d.ROOT / '.venv', target_is_directory=True)
    return tmp_path


def test_generated_configs_match_registry_and_real_capabilities():
    registry = stage_registry()
    assert d.config_stages() == registry
    fields = d.config_fields()
    assert len({(f['task'], f['group'], f['arg']) for f in fields}) == len(fields)
    tasks = yaml.safe_load((d.ROOT / 'module/config/routine/routine.tasks.yaml').read_text())
    args = yaml.safe_load((d.ROOT / 'module/config/routine/routine.args.yaml').read_text())
    generated_args, generated_tasks = native_auto_documents(args, tasks, registry)
    assert generated_args == args and generated_tasks == tasks
    for stage_id, stage in registry.items():
        group = stage['config_group']
        current = [field for field in fields if field['group'] == group]
        assert {field['arg'] for field in current} == FIELDS
        assert all(field['task'] == 'DailyRoutine' and field['stage_id'] == stage_id for field in current)
        assert tasks['WeeklyRoutine']['groups'][group] == {'task': 'DailyRoutine'}
        model = getattr(routine_model, group)
        defaults = model()
        assert defaults.Enabled is False
        assert defaults.Schedule == stage['default_schedule']
        assert defaults.Difficulty in stage['supported_difficulties']
        assert defaults.Multiplier in stage['supported_multipliers']
        assert defaults.ResourceCap == stage['cost']
    wind = registry['crisis_wind_iii']
    assert wind['supported'] is False and 'victory' in wind['missing']


def test_generation_adds_registry_stage_and_removes_only_stale_stage_groups():
    args = {'RoutineSettings': {'args': {'NativeAutoBattle': True}}, 'NativeAutoOld': {'args': {}}}
    tasks = {name: {'groups': {'RoutineSettings': None, 'NativeAutoOld': None},
                    'displays': [['RoutineSettings'], ['NativeAutoOld']]}
             for name in ('DailyRoutine', 'WeeklyRoutine')}
    registry = copy.deepcopy(stage_registry())
    registry['future_stage'] = {**registry['crisis_herbs_ii'], 'config_group': 'NativeAutoFuture',
                               'supported': False, 'reason': 'capture_calibration_required'}
    generated_args, generated_tasks = native_auto_documents(args, tasks, registry)
    assert 'NativeAutoFuture' in generated_args and 'NativeAutoOld' not in generated_args
    assert generated_args['RoutineSettings'] == args['RoutineSettings']
    assert 'NativeAutoOld' in args  # The source mappings are not mutated.
    assert native_auto_documents(generated_args, generated_tasks, registry) == (generated_args, generated_tasks)
    registry['future_stage']['config_group'] = SUPPORTED
    with pytest.raises(ValueError, match='duplicate'):
        native_auto_groups(registry)


@pytest.mark.parametrize('arg,value', [
    ('Enabled', 'true'), ('MaxRuns', True), ('MaxRuns', -1), ('MaxRuns', 101),
    ('ResourceCap', -1), ('Reserve', 100001), ('Priority', 1001),
    ('Schedule', 'hourly'), ('Difficulty', 'III'), ('Difficulty', 2),
    ('Multiplier', True), ('Multiplier', '1'), ('Multiplier', 2),
])
def test_invalid_native_auto_config_rejected_by_dashboard_and_model(arg, value):
    with pytest.raises(ValueError):
        d.validate_config_changes([change(arg, value)])
    with pytest.raises(msgspec.ValidationError):
        msgspec.convert({arg: value}, routine_model.NativeAutoCrisisHerbsII)


def test_unavailable_stage_cannot_be_enabled_but_can_be_disabled():
    for spec in stage_registry().values():
        if not spec['supported']:
            with pytest.raises(ValueError, match='stage_unavailable'):
                d.validate_config_changes([change('Enabled', True, spec['config_group'])])
            d.validate_config_changes([change('Enabled', False, spec['config_group'])])
    d.validate_config_changes([change('Multiplier', 1), change('MaxRuns', 0), change('ResourceCap', 0)])
    registry = copy.deepcopy(stage_registry())
    registry['crisis_herbs_ii']['supported'] = False
    with pytest.raises(ValueError, match='stage_unavailable'):
        d.validate_config_changes([change('Enabled', True)], registry)


def test_stage_configuration_persists_atomically_and_uses_shared_storage(root):
    config = d.FrameworkConfig(root, SERIAL)
    changes = [change('Enabled', True), change('Schedule', 'daily'), change('Priority', 10),
               change('MaxRuns', 3), change('ResourceCap', 3), change('Reserve', 2),
               change('Multiplier', 1), change('Difficulty', 'II')]
    saved = config.request(changes)
    assert saved == d.FrameworkConfig(root, SERIAL).request()
    values = {field['arg']: field['value'] for field in saved['fields'] if field['group'] == SUPPORTED}
    assert values == {item['arg']: item['value'] for item in changes}
    with sqlite3.connect(root / 'config/apc_15562.db') as db:
        rows = db.execute('SELECT task,value FROM config WHERE "group"=?', (SUPPORTED,)).fetchall()
    assert len(rows) == 1 and rows[0][0] == 'DailyRoutine'
    stored = msgspec.msgpack.decode(rows[0][1], type=routine_model.NativeAutoCrisisHerbsII)
    assert {key: getattr(stored, key) for key in FIELDS} == values
    for bad_change in (change('Multiplier', 2), change('Enabled', True, UNSUPPORTED)):
        with pytest.raises(ValueError):
            config.request([change('MaxRuns', 4), bad_change])
        assert d.FrameworkConfig(root, SERIAL).request() == saved
    assert not (root / 'runs').exists()


def test_framework_weekly_config_resolves_daily_stage_group(root):
    import subprocess

    d.FrameworkConfig(root, SERIAL).request([change('MaxRuns', 7)])
    script = (
        'import json,sys; from alasio.ext.env import set_project_root; '
        'set_project_root(sys.argv[1]); from module.config.config import Config; '
        'print(json.dumps(Config("apc_15562", "WeeklyRoutine").NativeAutoCrisisHerbsII.MaxRuns))'
    )
    result = subprocess.run([str(root / '.venv/bin/python'), '-c', script, str(root)],
                            cwd=d.ROOT, capture_output=True, text=True, timeout=15, check=True)
    assert json.loads(result.stdout.splitlines()[-1]) == 7
