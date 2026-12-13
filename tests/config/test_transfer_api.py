"""Round trips against isolated, real APC profile databases and the mounted HTTP router."""
import json
import os
import sqlite3
from pathlib import Path
from unittest.mock import Mock

import msgspec
import pytest
from starlette.testclient import TestClient

from alasio.backend.topic import _config_event
from alasio.backend.topic._worker import BACKEND_WORKER_MANAGER
from alasio.backend.worker.manager import WorkerState
from alasio.config.table.config import AlasioConfigTable, ConfigRow
from alasio.config.table.key import AlasioKeyTable
from alasio.config.table.scan import ConfigInfo, ScanTable
from alasio.ext import env
from alasio.ext.path import PathStr
from alasio.ext.starapi.router import StarAPI
from module.gui import api, config_transfer

SOURCE = '旧配置 1'
DEST = 'new.profile'
API = '/api/mod/apc/config/'


@pytest.fixture
def client(tmp_path, monkeypatch):
    folder = tmp_path / 'config'
    folder.mkdir()
    monkeypatch.setattr(env, 'PROJECT_ROOT', PathStr(str(tmp_path)))
    monkeypatch.setattr(ScanTable, '_singleton_instance', None)
    for cls in (AlasioConfigTable, AlasioKeyTable):
        for name in (SOURCE, DEST, 'foreign'):
            cls.singleton_remove(name)
    for index, name in enumerate((SOURCE, DEST, 'foreign')):
        mod = 'apc' if name != 'foreign' else 'example'
        AlasioKeyTable(name).mod_set(mod)
        ScanTable().insert_row(ConfigInfo(name=name, mod=mod, gid=index, iid=0))
    AlasioConfigTable(SOURCE).insert_row([
        ConfigRow(task='Chest', group='Chest', value=msgspec.msgpack.encode({
            'DailyOnly': True, 'TimeLimit': 34, 'Regions': ['MapRegion_101002', 'MapRegion_100005'],
        })),
        ConfigRow(task='Chest', group='Scheduler', value=msgspec.msgpack.encode({
            'Enable': True, 'NextRun': '2027-01-03T22:00:00Z',
        })),
        ConfigRow(task='Alas', group='CloudGame', value=msgspec.msgpack.encode({
            'CustomUrl': 'https://test.invalid/?private=do-not-export',
        })),
    ])
    monkeypatch.setattr(_config_event, 'on_config_event', Mock())
    app = StarAPI()
    for router in api.get_routers():
        app.add_router('/api/mod/apc', router)
    with TestClient(app, backend='trio') as test_client:
        yield test_client


def _post(client, action, name=DEST, **kwargs):
    return client.post(API + action, json={'config': name, **kwargs})


def _export(client, name=SOURCE):
    response = _post(client, 'export', name)
    assert response.status_code == 200 and response.headers['cache-control'] == 'no-store'
    assert 'do-not-export' not in response.text and '2027-01-03' not in response.text
    return response.json()


def _preview(client, doc):
    response = _post(client, 'preview', document=doc)
    assert response.status_code == 200
    return response.json()


def _backup():
    return Path(AlasioConfigTable.config_file(DEST)).with_suffix('.before-import.json')


def test_export_preview_apply_and_restore_all_portable_settings(client):
    target = AlasioConfigTable(DEST)
    target.insert_row([
        ConfigRow(task='Chest', group='Scheduler', value=msgspec.msgpack.encode({
            'Enable': False, 'NextRun': '2026-12-10T02:00:00Z', 'other': 'untouched',
        })),
        ConfigRow(task='Alas', group='CloudGame', value=msgspec.msgpack.encode({
            'CustomUrl': 'https://target.invalid/?private=keep-this-local',
        })),
    ])
    before = _export(client, DEST)
    source = _export(client)
    assert source['settings']['Chest']['Chest']['DailyOnly'] is True
    assert source['settings']['Chest']['Scheduler']['Enable'] is True
    assert 'NextRun' not in source['settings']['Chest']['Scheduler']
    assert _export(client, DEST) == before
    preview = _preview(client, source)
    assert 'Chest' in preview['tasks'] and preview['changed'] >= 4
    assert _export(client, DEST) == before and not _backup().exists()
    response = _post(client, 'import', document=source, revision=preview['revision'])
    assert response.status_code == 200
    applied = response.json()
    assert applied['backup'] == before == json.loads(_backup().read_bytes())
    if os.name == 'posix':
        assert _backup().stat().st_mode & 0o077 == 0
    assert applied['changed'] == preview['changed']
    assert _export(client, DEST) == source
    sched = msgspec.msgpack.decode(target.select_one(task='Chest', group='Scheduler').value)
    assert sched == {'Enable': True, 'NextRun': '2026-12-10T02:00:00Z', 'other': 'untouched'}
    cloud = msgspec.msgpack.decode(target.select_one(task='Alas', group='CloudGame').value)
    assert cloud['CustomUrl'].endswith('keep-this-local')
    _config_event.on_config_event.assert_called_once()
    name, events = _config_event.on_config_event.call_args.args
    assert name == DEST
    assert any(e.task == 'Chest' and e.arg == 'DailyOnly' and e.value is True for e in events)
    assert _preview(client, source)['changed'] == 0
    assert _post(client, 'import', document=before, revision=_preview(client, before)['revision']).status_code == 200
    assert _export(client, DEST) == before
    assert _export(client) == source


def test_new_profile_and_repeat_without_overwriting_backup(client):
    path = AlasioConfigTable.config_file(DEST)
    old = Path(path).read_bytes()
    source = _export(client)
    preview = _preview(client, source)
    assert old == Path(path).read_bytes()
    assert _post(client, 'import', document=source, revision=preview['revision']).status_code == 200
    backup = _backup().read_bytes()
    preview = _preview(client, source)
    result = _post(client, 'import', document=source, revision=preview['revision'])
    assert result.status_code == 200 and result.json()['backup'] is None
    assert _backup().read_bytes() == backup
    _config_event.on_config_event.assert_called_once()


@pytest.mark.parametrize('bad_name', ['', '../outside', 'gui', 'template', 'absent', 'foreign', None, 42])
def test_export_rejects_missing_or_foreign_targets_without_creating_them(client, tmp_path, bad_name):
    before = set(tmp_path.rglob('*.db'))
    assert _post(client, 'export', bad_name).status_code == 400
    assert set(tmp_path.rglob('*.db')) == before


@pytest.mark.parametrize('state', ['running', 'starting', 'scheduler-waiting', 'scheduler-stopping',
                                   'disconnected', 'restarting', 'updating', 'killing', 'force-killing', 'resuming'])
def test_running_or_parked_worker_cannot_be_overwritten(client, monkeypatch, state):
    source = _export(client)
    preview = _preview(client, source)
    monkeypatch.setitem(BACKEND_WORKER_MANAGER.state, DEST, WorkerState(mod='apc', config=DEST, state=state))
    assert _export(client, DEST) != source
    res = _post(client, 'import', document=source, revision=preview['revision'])
    assert res.status_code == 409 and res.json()['err'] == 'WORKER_RUNNING'
    assert not _backup().exists()
    _config_event.on_config_event.assert_not_called()


def test_preview_is_bound_to_document_target_and_current_values(client):
    doc = _export(client)
    revision = _preview(client, doc)['revision']
    assert _post(client, 'import', document=doc).status_code == 400
    assert _post(client, 'import', SOURCE, document=doc, revision=revision).status_code == 409
    doc['settings']['Chest']['Chest']['TimeLimit'] = 35
    assert _post(client, 'import', document=doc, revision=revision).status_code == 409
    revision = _preview(client, doc)['revision']
    AlasioConfigTable(DEST).insert_row(
        ConfigRow(task='Chest', group='Chest', value=msgspec.msgpack.encode({'TimeLimit': 55})))
    res = _post(client, 'import', document=doc, revision=revision)
    assert res.status_code == 409 and res.json()['err'] == 'STALE_PREVIEW'
    assert _export(client, DEST)['settings']['Chest']['Chest']['TimeLimit'] == 55
    assert not _backup().exists()


def test_partial_file_changes_only_the_declared_setting(client):
    source = _export(client)
    source['settings'] = {'Chest': {'Chest': {'TimeLimit': 17}}, 'OldTask': {'OldGroup': {'Removed': True}}}
    preview = _preview(client, source)
    assert preview['changed'] == preview['skipped'] == 1
    assert preview['tasks'] == ['Chest']
    result = _post(client, 'import', document=source, revision=preview['revision'])
    assert result.status_code == 200
    assert _export(client, DEST)['settings']['Chest']['Chest']['TimeLimit'] == 17


def test_bad_files_are_rejected_without_writes_or_echoing_values(client):
    doc = _export(client)
    before = _export(client, DEST)
    doc['settings']['Chest']['Chest']['TimeLimit'] = 'bad-value-should-not-leak'
    response = _post(client, 'preview', document=doc)
    assert response.status_code == 400 and 'bad-value-should-not-leak' not in response.text
    assert _post(client, 'import', document=doc, revision='bad').status_code == 400
    assert _post(client, 'preview', document=['invalid']).status_code == 400
    assert client.post(API + 'export', data={'config': DEST}).status_code == 400
    headers = {'Content-Type': 'application/json'}
    assert client.post(API + 'preview', content=b'broken', headers=headers).status_code == 400
    assert _post(client, 'preview', document={'bad': 'a' * (2 * 1024 * 1024)}).status_code == 413
    assert _export(client, DEST) == before and not _backup().exists()
    _config_event.on_config_event.assert_not_called()


@pytest.mark.parametrize('failure', ['write', 'backup'])
def test_write_and_backup_failures_rollback_all_groups(client, monkeypatch, failure):
    source = _export(client)
    preview = _preview(client, source)
    before = _export(client, DEST)

    def fail(*args, **kwargs):
        raise OSError('internal exception must stay private')

    if failure == 'write':
        with sqlite3.connect(AlasioConfigTable.config_file(DEST)) as db:
            db.execute(AlasioConfigTable.CREATE_TABLE.format(TABLE_NAME='config'))
            db.execute("""CREATE TRIGGER test_abort BEFORE INSERT ON config WHEN NEW."group"='Scheduler'
                          BEGIN SELECT RAISE(ABORT, 'simulate failure'); END;""")
    else:
        monkeypatch.setattr(config_transfer, 'atomic_write_stream', fail)
    result = _post(client, 'import', document=source, revision=preview['revision'])
    assert result.status_code == 500
    assert 'internal exception' not in result.text
    assert _export(client, DEST) == before and not _backup().exists()
    _config_event.on_config_event.assert_not_called()


def test_old_home_group_cannot_reverse_a_new_import(client):
    from module.config.redirect import redirect_events

    target = AlasioConfigTable(DEST)
    source = _export(client)
    original = {'Enable': False, 'TargetStock': 23, 'Recipe': source['settings']['HomeCook']['HomeCook']['Recipe']}
    target.insert_row(ConfigRow(task='Home', group='HomeCook', value=msgspec.msgpack.encode(original)))
    source['settings'] = {'HomeCook': {'Scheduler': {'Enable': True}, 'HomeCook': {'TargetStock': 30}}}
    preview = _preview(client, source)
    assert preview['changed'] == 2
    assert _post(client, 'import', document=source, revision=preview['revision']).status_code == 200
    assert _export(client, DEST)['settings']['HomeCook']['HomeCook']['TargetStock'] == 30
    events, _ = redirect_events(target.select())
    assert [(e.task, e.group, e.arg) for e in events] == [('HomeCook', 'HomeCook', 'Recipe')]


def test_import_does_not_replace_a_private_team_name_that_was_not_backed_up(client):
    target = AlasioConfigTable(DEST)
    target.insert_row(ConfigRow(task='TeamSet', group='TeamSet',
                                value=msgspec.msgpack.encode({'Mode': 'custom', 'Squad1': 'private-marker'})))
    doc = _export(client)
    preview = _preview(client, doc)
    assert preview['skipped'] == len(doc['settings']['TeamSet']['TeamSet'])
    response = _post(client, 'import', document=doc, revision=preview['revision'])
    assert response.status_code == 200 and 'private-marker' not in response.text
    team = target.select_one(task='TeamSet', group='TeamSet')
    assert msgspec.msgpack.decode(team.value)['Squad1'] == 'private-marker'


def test_running_target_rejects_even_an_identical_file(client, monkeypatch):
    document = _export(client, DEST)
    preview = _preview(client, document)
    monkeypatch.setitem(BACKEND_WORKER_MANAGER.state, DEST, WorkerState(mod='apc', config=DEST, state='running'))
    result = _post(client, 'import', document=document, revision=preview['revision'])
    assert result.status_code == 409 and result.json()['err'] == 'WORKER_RUNNING'
