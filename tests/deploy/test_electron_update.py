"""A blocked shell update must not turn every new backend into another updater."""
import ctypes
import builtins
import hashlib
import json
import os
import sys

import pytest

from alasio.backend.app.restart.shell_update import ShellUpdate
from alasio.deploy import updater


@pytest.fixture
def update_install(tmp_path, monkeypatch):
    resources = tmp_path / 'resources'
    resources.mkdir()
    installed = resources / 'app.asar'
    staged = resources / 'new-app.asar'
    installed.write_bytes(b'old shell')
    staged.write_bytes(b'new shell')
    bundled = tmp_path / 'alasio/deploy_data/webapp/app.asar'
    bundled.parent.mkdir(parents=True)
    bundled.write_bytes(staged.read_bytes())
    resume = tmp_path / 'resume.json'
    resume.write_text('{}')
    digest = hashlib.sha256(staged.read_bytes()).hexdigest()
    environ = {
        'ALASIO_APP_ASAR': str(installed),
        'ALASIO_APP_EXE': str(tmp_path / 'APC.exe'),
        'ALASIO_APP_CWD': str(tmp_path),
        'ALASIO_APP_ARGV': '[]',
        'ALASIO_APP_ELECTRON_PID': str(os.getpid()),
        'ALASIO_RELAUNCH_TARGETS': json.dumps({name: {'pid': 12345} for name in updater.TARGET_NAMES}),
        'ALASIO_RELAUNCH_SHA256': digest,
        'ALASIO_RESUME_FILE': str(resume),
        'ALASIO_RESUME_TOKEN': 'resume-token',
    }
    monkeypatch.setattr(updater.ElectronUpdater, 'wait_targets', lambda self: [])
    monkeypatch.setattr(updater.time, 'sleep', lambda delay: None)
    log = updater.Log(str(tmp_path / 'update.log'))
    log.open()
    instance = updater.ElectronUpdater(environ, log=log)
    launches = []
    monkeypatch.setattr(updater.ElectronUpdater, 'relaunch', lambda self: launches.append(self.env.copy()))
    from alasio.backend.app.restart import shell_update

    monkeypatch.setattr(shell_update.env, 'ALASIO_ROOT', tmp_path)
    yield instance, environ, installed, staged, bundled, launches
    log.close()


def shell_for(environ):
    shell = ShellUpdate()
    assert shell.configure(environ)
    return shell


def test_failed_replace_stops_relaunch_and_next_startup(update_install, monkeypatch):
    instance, environ, installed, staged, _, launches = update_install
    calls = []

    def blocked(src, dst):
        calls.append((src, dst))
        raise PermissionError('archive locked by another process')

    monkeypatch.setattr(updater.os, 'replace', blocked)
    assert instance.run() == updater.EXIT_REPLACE
    assert launches == []
    assert len(calls) == 5
    assert installed.read_bytes() == b'old shell'
    assert staged.read_bytes() == b'new shell'
    # A new backend must remain usable with the old shell instead of handing
    # over to another updater with the same locked content.
    shell = shell_for(environ)
    assert not shell.pending()
    assert shell.stage() is None


def test_failed_update_has_explicit_retry_and_new_content_recovery(update_install, monkeypatch):
    instance, environ, installed, staged, bundled, launches = update_install

    def blocked(self, attempts=5):
        raise PermissionError('locked')

    monkeypatch.setattr(updater.ElectronUpdater, 'replace', blocked)
    assert instance.run() == updater.EXIT_REPLACE
    assert not shell_for(environ).pending()
    retry = dict(environ, ALASIO_APP_ARGV=json.dumps(['--retry-shell-update']))
    assert shell_for(retry).pending()
    assert shell_for(retry).stage() is not None
    assert shell_for(dict(environ, ALASIO_RETRY_SHELL_UPDATE='1')).pending()
    bundled.write_bytes(b'newer shell')
    assert shell_for(environ).pending()
    assert shell_for(environ).stage().sha256 == hashlib.sha256(b'newer shell').hexdigest()
    assert installed.read_bytes() == b'old shell'
    assert launches == []


def test_marker_write_failure_still_does_not_relaunch(update_install, monkeypatch):
    instance, _, installed, _, _, launches = update_install
    real_open = builtins.open

    def blocked(*args, **kwargs):
        raise PermissionError('read only installation')

    def deny_marker(path, mode='r', *args, **kwargs):
        if str(path).endswith('.update-failed') and mode == 'w':
            raise PermissionError('read only installation')
        return real_open(path, mode, *args, **kwargs)

    monkeypatch.setattr(updater.ElectronUpdater, 'replace', blocked)
    monkeypatch.setattr(updater, 'open', deny_marker, raising=False)
    assert instance.run() == updater.EXIT_REPLACE
    assert launches == []
    assert installed.read_bytes() == b'old shell'


def test_missing_stage_is_only_success_when_installed_digest_matches(update_install, monkeypatch):
    instance, _, installed, staged, _, launches = update_install

    def consume(self):
        staged.unlink()
        return []

    monkeypatch.setattr(updater.ElectronUpdater, 'wait_targets', consume)
    assert instance.run() == updater.EXIT_REPLACE
    assert launches == []
    assert installed.read_bytes() == b'old shell'


def test_identical_archive_skips_replace_even_if_staged_is_locked(update_install, monkeypatch):
    instance, _, installed, staged, _, launches = update_install
    installed.write_bytes(staged.read_bytes())

    def unexpected(*args, **kwargs):
        pytest.fail('identical content must not be renamed')

    def locked(*args, **kwargs):
        raise PermissionError('staged archive is held without FILE_SHARE_DELETE')

    monkeypatch.setattr(updater.os, 'replace', unexpected)
    monkeypatch.setattr(updater.os, 'remove', locked)
    assert instance.run() == updater.EXIT_OK
    assert len(launches) == 1
    assert staged.exists()


def test_success_consumes_stage_and_clears_previous_failure(update_install):
    instance, environ, installed, staged, _, launches = update_install
    marker = installed.with_name('app.asar.update-failed')
    marker.write_text(environ['ALASIO_RELAUNCH_SHA256'])
    assert instance.run() == updater.EXIT_OK
    assert len(launches) == 1
    assert installed.read_bytes() == b'new shell'
    assert not staged.exists()
    assert not marker.exists()
    assert not shell_for(environ).pending()


def test_completed_update_does_not_remove_a_newer_stage(update_install, monkeypatch):
    instance, _, installed, staged, _, launches = update_install

    def newer_update(self):
        # Another updater completes this digest while we wait, then a later
        # update stages its own archive at the shared path.
        installed.write_bytes(b'new shell')
        staged.write_bytes(b'newer shell')
        return []

    monkeypatch.setattr(updater.ElectronUpdater, 'wait_targets', newer_update)
    assert instance.run() == updater.EXIT_OK
    assert installed.read_bytes() == b'new shell'
    assert staged.read_bytes() == b'newer shell'
    assert len(launches) == 1


@pytest.mark.parametrize('override', [
    {'ALASIO_APP_ARGV': '["--no-update"]'},
    {'ALASIO_NO_UPDATE': '1'},
])
def test_no_update_keeps_old_shell_usable(update_install, override):
    _, environ, installed, staged, _, _ = update_install
    shell = shell_for(dict(environ, **override))
    assert not shell.pending()
    assert shell.stage() is None
    assert installed.read_bytes() == b'old shell'
    assert staged.read_bytes() == b'new shell'


@pytest.mark.skipif(sys.platform != 'win32', reason='Windows archive sharing semantics')
def test_real_windows_delete_lock_leaves_installation_intact(update_install):
    instance, environ, installed, staged, _, launches = update_install
    kernel = ctypes.WinDLL('kernel32', use_last_error=True)
    kernel.CreateFileW.argtypes = (
        ctypes.c_wchar_p, ctypes.c_uint32, ctypes.c_uint32, ctypes.c_void_p,
        ctypes.c_uint32, ctypes.c_uint32, ctypes.c_void_p,
    )
    kernel.CreateFileW.restype = ctypes.c_void_p
    kernel.CloseHandle.argtypes = (ctypes.c_void_p,)
    kernel.CloseHandle.restype = ctypes.c_int
    # The source can be read/written, but the third party did not share DELETE.
    handle = kernel.CreateFileW(str(staged), 0x80000000, 0x1 | 0x2, None, 3, 0x80, None)
    assert handle != ctypes.c_void_p(-1).value
    try:
        assert instance.run() == updater.EXIT_REPLACE
        assert launches == []
        assert installed.read_bytes() == b'old shell'
        assert staged.read_bytes() == b'new shell'
        assert not shell_for(environ).pending()
    finally:
        kernel.CloseHandle(handle)
    # The external lock is gone; an explicitly requested retry can install it.
    retry = shell_for(dict(environ, ALASIO_RETRY_SHELL_UPDATE='1'))
    assert retry.stage() is not None
    assert instance.run() == updater.EXIT_OK
    assert installed.read_bytes() == b'new shell'
    assert not staged.exists()
    assert len(launches) == 1
