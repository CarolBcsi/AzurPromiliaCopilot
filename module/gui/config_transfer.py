"""Transfer user preferences between existing APC profiles without copying account state."""
import hashlib
import json
import sqlite3
from contextlib import closing
from pathlib import Path

import anyio
import msgspec
from starlette.requests import Request
from starlette.responses import JSONResponse

from alasio.config.entry.model import ConfigSetEvent
from alasio.config.table.config import AlasioConfigTable, ConfigRow
from alasio.config.table.scan import ScanTable, iter_local_files, validate_config_name
from alasio.ext.path.atomic import atomic_write_stream
from alasio.ext.starapi.param import HTTPExceptionJson
from alasio.ext.starapi.router import APIRouter
from alasio.logger import logger

from module.config.portable import export_document, import_document
from module.config.redirect import REDIRECT_GROUPS, REDIRECT_SWITCH, redirect_events

router = APIRouter('/config')
MAX_BYTES = 2 * 1024 * 1024
HEADERS = {'Cache-Control': 'no-store'}


def _target(name):
    if not isinstance(name, str) or validate_config_name(name):
        raise HTTPExceptionJson(400, err='INVALID_CONFIG')
    path = Path(AlasioConfigTable.config_file(name))
    if path.is_symlink() or not path.is_file() or len(path.name.encode()) > 255:
        raise HTTPExceptionJson(400, err='INVALID_CONFIG')
    registered = ScanTable().select_one(name=name)
    if not registered or registered.mod != 'apc':
        raise HTTPExceptionJson(400, err='INVALID_CONFIG')
    return path


def _snapshot(db):
    # A new profile contains just the Alasio mod key until its first preference is saved.
    if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='alasio'").fetchone():
        raise HTTPExceptionJson(400, err='INVALID_CONFIG')
    mod = db.execute("SELECT value FROM alasio WHERE key='Mod'").fetchone()
    if not mod or mod[0] != b'apc':
        raise HTTPExceptionJson(400, err='INVALID_CONFIG')
    if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='config'").fetchone():
        return {}
    rows = {}
    for task, group, data in db.execute('SELECT task, "group", value FROM config'):
        fields = msgspec.msgpack.decode(data)
        if not isinstance(fields, dict):
            raise ValueError('Invalid group')
        rows[task, group] = fields
    return rows


def redirect_all():
    """
    config_redirect() of every profile with old values, when the backend starts. The scheduler does its own profile,
    but the player may change a setting before it runs: the GUI writes the whole group then, and a value it cannot
    read falls back to the default. Profiles without old values, and those of another mod, are only read.
    """
    from module.config.config import Config
    for file in iter_local_files():
        try:
            uri = Path(AlasioConfigTable.config_file(file.name)).absolute().as_uri() + '?mode=ro'
            with closing(sqlite3.connect(uri, uri=True, timeout=5.)) as db:
                rows = _snapshot(db)
            if any(redirect_events([ConfigRow(task=task, group=group, value=msgspec.msgpack.encode(value))
                                    for (task, group), value in rows.items()])):
                Config(file.name)
        except HTTPExceptionJson:
            # not a profile of this mod
            continue
        except Exception as e:
            # one broken profile does not keep the GUI from starting
            logger.warning(f'Config "{file.name}" not looked at: {type(e).__name__}: {e}')


def _revision(name, before, document):
    # Bind confirmation to both the chosen target and the previewed document.
    canonical = json.dumps([name, before, document], sort_keys=True, ensure_ascii=False,
                           allow_nan=False, separators=(',', ':'))
    return hashlib.sha256(canonical.encode()).hexdigest()


def _changes(before, incoming):
    current = before['settings']
    changes = {}
    skipped = 0
    for (task, group), args in incoming.items():
        existing = current.get(task, {}).get(group, {})
        # A local custom lineup with unknown text is deliberately absent from
        # the snapshot. Never overwrite fields that can't be backed up.
        skipped += len(args.keys() - existing.keys())
        edits = {arg: value for arg, value in args.items() if arg in existing and existing[arg] != value}
        if edits:
            changes[task, group] = edits
    return changes, skipped


def _write(db, rows, changes):
    # Preserve unexported fields verbatim. Alasio's ordinary config_batch_set logs
    # every value and starts a second transaction, unsuitable for a file import.
    if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='config'").fetchone():
        db.execute(AlasioConfigTable.CREATE_TABLE.format(TABLE_NAME=AlasioConfigTable.TABLE_NAME))
    # A legacy Home group is migrated on the next worker startup. Remove
    # only keys replaced here so that redirection cannot undo the import.
    for (old, group), task in REDIRECT_GROUPS.items():
        legacy = rows.get((old, group))
        if not legacy:
            continue
        replaced = set(changes.get((task, group), {}))
        if REDIRECT_SWITCH in changes.get((task, 'Scheduler'), {}):
            replaced.add(REDIRECT_SWITCH)
        if replaced.intersection(legacy):
            keep = {key: value for key, value in legacy.items() if key not in replaced}
            db.execute('UPDATE config SET value=? WHERE task=? AND "group"=?',
                       (msgspec.msgpack.encode(keep), old, group))
    db.executemany(
        'INSERT INTO config (task, "group", value) VALUES (?,?,?) '
        'ON CONFLICT(task, "group") DO UPDATE SET value=excluded.value',
        [(task, group, msgspec.msgpack.encode({**rows.get((task, group), {}), **args}))
         for (task, group), args in changes.items()],
    )


def _transfer(action, name, document=None, revision=None):
    path = _target(name)
    if action != 'export':
        incoming, skipped = import_document(document)
    apply = action == 'import'
    # mode=rw is deliberate. Neither a stale browser tab nor a concurrent
    # profile removal should cause sqlite to create a database on our behalf.
    uri = path.absolute().as_uri() + ('?mode=rw' if apply else '?mode=ro')
    with closing(sqlite3.connect(uri, uri=True, timeout=5.)) as db:
        db.execute('BEGIN IMMEDIATE' if apply else 'BEGIN')
        rows = _snapshot(db)
        before = export_document(rows)
        if action == 'export':
            return before
        changes, local_only = _changes(before, incoming)
        result = {
            'changed': sum(len(args) for args in changes.values()),
            'skipped': skipped + local_only,
            'tasks': sorted({task for task, _ in changes}),
        }
        stamp = _revision(name, before, document)
        if action == 'preview':
            return {**result, 'revision': stamp}
        if not apply or not isinstance(revision, str) or not revision:
            raise HTTPExceptionJson(400, err='INVALID_DOCUMENT')
        if revision != stamp:
            raise HTTPExceptionJson(409, err='STALE_PREVIEW')
        from alasio.backend.topic._worker import BACKEND_WORKER_MANAGER as manager

        # A concurrent worker_start takes this same lock. Only hold it through
        # the backup and commit, never across an await or while notifying subscribers.
        with manager._lock:
            worker = manager.state.get(name)
            if manager.restarting or (worker and worker.state not in ('idle', 'error')):
                raise HTTPExceptionJson(409, err='WORKER_RUNNING')
            if not changes:
                return {**result, 'backup': None}
            if not path.is_file() or path.is_symlink():
                raise HTTPExceptionJson(400, err='INVALID_CONFIG')
            _write(db, rows, changes)
            backup = path.with_suffix('.before-import.json')
            # A legal profile filename can be too long for the backup suffix
            # and the random suffix used by the atomic writer.
            if len(backup.name.encode()) > 210:
                backup = path.with_name(hashlib.sha256(name.encode()).hexdigest() + '.before-import.json')
            atomic_write_stream(str(backup), [msgspec.json.encode(before)], mode=0o600)
            db.commit()

    from alasio.backend.topic._config_event import on_config_event

    events = [ConfigSetEvent(task=task, group=group, arg=arg, value=value)
              for (task, group), args in changes.items() for arg, value in args.items()]
    try:
        on_config_event(name, events)
    except Exception as exc:
        # The write has committed. The importing tab also reloads after the result.
        logger.warning(f'Config import notification failed: {type(exc).__name__}')
    return {**result, 'backup': before}


async def _handle(request, action):
    if request.headers.get('content-type', '').partition(';')[0].strip().lower() != 'application/json':
        raise HTTPExceptionJson(400, err='INVALID_DOCUMENT')
    body = bytearray()
    async for chunk in request.stream():
        if len(body) + len(chunk) > MAX_BYTES + 4096:
            raise HTTPExceptionJson(413, err='DOCUMENT_TOO_LARGE')
        body.extend(chunk)
    try:
        data = msgspec.json.decode(body)
        if not isinstance(data, dict):
            raise ValueError('Invalid envelope')
        document = data.get('document')
        if action != 'export':
            if not isinstance(document, dict):
                raise ValueError('Invalid document')
            if len(msgspec.json.encode(document)) > MAX_BYTES:
                raise HTTPExceptionJson(413, err='DOCUMENT_TOO_LARGE')
        result = await anyio.to_thread.run_sync(_transfer, action, data.get('config'), document, data.get('revision'))
        return JSONResponse(result, headers=HEADERS)
    except HTTPExceptionJson:
        raise
    except (ValueError, msgspec.DecodeError, RecursionError, OverflowError):
        raise HTTPExceptionJson(400, err='INVALID_DOCUMENT') from None
    except (OSError, sqlite3.Error) as exc:
        logger.warning(f'Config transfer failed: {type(exc).__name__}')
        raise HTTPExceptionJson(500, err='CONFIG_TRANSFER_FAILED') from None


@router.post('/export')
async def config_export(request: Request):
    return await _handle(request, 'export')


@router.post('/preview')
async def config_preview(request: Request):
    return await _handle(request, 'preview')


@router.post('/import')
async def config_import(request: Request):
    return await _handle(request, 'import')
