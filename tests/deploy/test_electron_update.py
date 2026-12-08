"""A blocked shell update must not turn every new backend into another updater."""
import ctypes
import hashlib
import json
import os
import sys

import pytest

from alasio.backend.app.restart.shell_update import ShellUpdate
from alasio.deploy import updater

REAL_WAIT_TARGETS = updater.ElectronUpdater.wait_targets


@pytest.fixture
def update_install(tmp_path, monkeypatch):
    monkeypatch.setenv('LOCALAPPDATA', str(tmp_path / 'user-state'))
    monkeypatch.setenv('XDG_STATE_HOME', str(tmp_path / 'user-state'))
    monkeypatch.setenv('HOME', str(tmp_path / 'user-home'))
    monkeypatch.setenv('USERPROFILE', str(tmp_path / 'user-home'))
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
        if dst == str(installed):
            calls.append((src, dst))
            raise PermissionError('archive locked by another process')
        return replace(src, dst)

    replace = updater.os.replace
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

    def blocked(*args, **kwargs):
        raise PermissionError('read only installation')

    monkeypatch.setattr(updater.ElectronUpdater, 'replace', blocked)
    monkeypatch.setattr(updater, 'write_failure', blocked)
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
    marker = type(installed)(updater.failure_paths(str(installed), environ['ALASIO_RELAUNCH_SHA256'])[0])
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


def test_delete_probe_is_advisory_when_rename_is_permitted(update_install, monkeypatch):
    instance, _, installed, _, _, launches = update_install

    def denied(path):
        # A parent directory may allow DELETE_CHILD even when a file denies DELETE.
        raise PermissionError('the file ACL denies the DELETE probe')

    monkeypatch.setattr(updater, 'check_replaceable', denied)
    assert instance.run() == updater.EXIT_OK
    assert installed.read_bytes() == b'new shell'
    assert len(launches) == 1


def test_success_does_not_remove_another_digest_failure(update_install):
    instance, _, installed, _, _, _ = update_install
    marker = installed.with_name('app.asar.update-failed')
    other_digest = hashlib.sha256(b'newer shell').hexdigest()
    marker.write_text(other_digest)
    assert instance.run() == updater.EXIT_OK
    assert marker.read_text() == other_digest


def test_distinct_staged_digests_cannot_replace_each_other(update_install):
    instance, environ, installed, _, bundled, launches = update_install
    first = shell_for(environ).stage()
    bundled.write_bytes(b'newer shell')
    second = shell_for(environ).stage()
    assert first.src != second.src
    assert first.sha256 != second.sha256
    scoped_env = dict(environ, ALASIO_RELAUNCH_SRC=first.src)
    scoped = updater.ElectronUpdater(scoped_env, log=instance.log)
    assert scoped.run() == updater.EXIT_OK
    assert installed.read_bytes() == b'new shell'
    assert not os.path.exists(first.src)
    assert open(second.src, 'rb').read() == b'newer shell'
    assert len(launches) == 1
    assert 'ALASIO_RELAUNCH_SRC' not in launches[0]


def test_explicit_stage_is_limited_to_this_installation(update_install, tmp_path):
    instance, environ, _, _, _, _ = update_install
    for path in (tmp_path / 'outside.asar', tmp_path / 'resources/not-an-update.asar'):
        with pytest.raises(updater.PreflightError):
            updater.ElectronUpdater(dict(environ, ALASIO_RELAUNCH_SRC=str(path)), log=instance.log)


def test_atomic_marker_failure_preserves_previous_record(update_install, monkeypatch):
    _, environ, installed, _, _, _ = update_install
    marker = installed.with_name('atomic-marker')
    marker.write_text('previous complete record')
    replace = updater.os.replace

    def interrupted(src, dst):
        if str(dst) == str(marker):
            raise OSError('interrupted before atomic marker publication')
        return replace(src, dst)

    monkeypatch.setattr(updater.os, 'replace', interrupted)
    with pytest.raises(OSError):
        updater.write_failure(str(marker), environ['ALASIO_RELAUNCH_SHA256'])
    assert marker.read_text() == 'previous complete record'
    assert not list(marker.parent.glob('atomic-marker.*.tmp'))


def test_read_only_resources_use_durable_install_scoped_failure_state(update_install, monkeypatch, tmp_path):
    instance, environ, installed, _, _, launches = update_install
    monkeypatch.setenv('LOCALAPPDATA', str(tmp_path / 'user-state'))
    monkeypatch.setenv('XDG_STATE_HOME', str(tmp_path / 'user-state'))
    monkeypatch.setenv('HOME', str(tmp_path / 'user-home'))
    monkeypatch.setenv('USERPROFILE', str(tmp_path / 'user-home'))
    paths = updater.failure_paths(str(installed), environ['ALASIO_RELAUNCH_SHA256'])
    write = updater.write_failure

    def readonly_primary(path, digest):
        if path == paths[0]:
            raise PermissionError('resources directory is read only')
        return write(path, digest)

    monkeypatch.setattr(updater, 'write_failure', readonly_primary)
    def blocked(self):
        raise PermissionError('locked')

    monkeypatch.setattr(updater.ElectronUpdater, 'replace', blocked)
    assert instance.run() == updater.EXIT_REPLACE
    assert not os.path.exists(paths[0])
    assert open(paths[1], encoding='utf-8').read().strip() == environ['ALASIO_RELAUNCH_SHA256']
    assert not shell_for(environ).pending()
    assert launches == []


def test_failure_state_paths_do_not_depend_on_the_launch_directory(update_install, monkeypatch, tmp_path):
    _, environ, installed, _, _, _ = update_install
    first = updater.failure_paths(str(installed), environ['ALASIO_RELAUNCH_SHA256'])
    monkeypatch.chdir(tmp_path)
    assert updater.failure_paths(str(installed), environ['ALASIO_RELAUNCH_SHA256']) == first
    assert updater.failure_paths(str(tmp_path / 'another-install/app.asar'), environ['ALASIO_RELAUNCH_SHA256']) != first


def test_legacy_stage_changed_after_verification_is_never_installed(update_install, monkeypatch):
    instance, _, installed, staged, _, launches = update_install
    original = updater.ElectronUpdater.verify
    checks = []

    def racing_verify(self):
        result = original(self)
        checks.append(result)
        if len(checks) == 1:
            # The old backend has no ALASIO_RELAUNCH_SRC. Another legacy
            # backend swaps the shared pathname immediately after verification.
            pending = staged.with_suffix('.next')
            pending.write_bytes(b'foreign newer shell')
            os.replace(pending, staged)
        return result

    monkeypatch.setattr(updater.ElectronUpdater, 'verify', racing_verify)
    assert instance.run() == updater.EXIT_REPLACE
    assert installed.read_bytes() == b'old shell'
    assert staged.read_bytes() == b'foreign newer shell'
    assert launches == []


def test_newer_stage_after_private_claim_cannot_change_legacy_install(update_install, monkeypatch):
    instance, _, installed, staged, _, launches = update_install
    original = updater.ElectronUpdater.verify

    def racing_verify(self):
        result = original(self)
        if self.claimed_src:
            staged.write_bytes(b'foreign newer shell')
        return result

    monkeypatch.setattr(updater.ElectronUpdater, 'verify', racing_verify)
    assert instance.run() == updater.EXIT_OK
    assert installed.read_bytes() == b'new shell'
    assert staged.read_bytes() == b'foreign newer shell'
    assert len(launches) == 1


def test_staging_failure_is_suppressed_on_the_next_backend(update_install, monkeypatch):
    import trio

    _, environ, installed, _, _, _ = update_install
    digest = environ['ALASIO_RELAUNCH_SHA256']
    primary = updater.failure_paths(str(installed), digest)[0]
    real_write = updater.write_failure

    def readonly_stage(src, dst):
        raise PermissionError('read only resources directory')

    def readonly_marker(path, value):
        if path == primary:
            raise PermissionError('read only resources directory')
        return real_write(path, value)

    monkeypatch.setattr(ShellUpdate, 'copy_with_digest', staticmethod(readonly_stage))
    monkeypatch.setattr(updater, 'write_failure', readonly_marker)
    shell = shell_for(environ)
    assert shell.pending()
    assert trio.run(shell.stage_async) is None
    assert not shell_for(environ).pending()
    assert shell_for(dict(environ, ALASIO_RETRY_SHELL_UPDATE='1')).pending()


def test_success_preserves_other_digest_specific_failure(update_install):
    instance, environ, installed, _, bundled, _ = update_install
    other_digest = hashlib.sha256(b'newer shell').hexdigest()
    own = updater.failure_paths(str(installed), environ['ALASIO_RELAUNCH_SHA256'])[0]
    other = updater.failure_paths(str(installed), other_digest)[0]
    updater.write_failure(own, environ['ALASIO_RELAUNCH_SHA256'])
    updater.write_failure(other, other_digest)
    assert instance.run() == updater.EXIT_OK
    assert not os.path.exists(own)
    assert os.path.exists(other)
    bundled.write_bytes(b'newer shell')
    assert not shell_for(environ).pending()


def test_replacement_retains_five_attempt_exponential_backoff(update_install, monkeypatch):
    instance, _, _, _, _, _ = update_install
    delays = []

    def blocked(*args):
        raise PermissionError('locked')

    monkeypatch.setattr(updater.os, 'replace', blocked)
    monkeypatch.setattr(updater.time, 'sleep', delays.append)
    with pytest.raises(PermissionError):
        instance.replace()
    assert delays == [0.2, 0.4, 0.8, 1.6]


def test_live_old_process_is_waited_for_without_install_or_relaunch(update_install, monkeypatch):
    instance, _, installed, staged, _, launches = update_install
    instance.timeout = 0.01
    instance.targets = [updater.Target('electron', os.getpid(), updater.start_time(os.getpid()))]
    monkeypatch.setattr(updater.ElectronUpdater, 'wait_targets', REAL_WAIT_TARGETS)
    assert instance.run() == updater.EXIT_TIMEOUT
    assert installed.read_bytes() == b'old shell'
    assert staged.read_bytes() == b'new shell'
    assert launches == []
