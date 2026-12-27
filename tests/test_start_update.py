import sys
import threading
from types import SimpleNamespace

import pytest
import trio
import trio.testing
from alasio.deploy.pack.job import DeployCheck, DeployJob
from alasio.deploy.pack.job_base import JobBase
from alasio.deploy.pack.job_reset import ResetJob
from alasio.deploy.pack.server_file import LatestInfo
from alasio.logger import logger

from module.gui import start_update
from module.gui.start_update import (
    DAILY_WAIT, INSTALL_WAIT, REST_WAIT, START_WAIT, TELL_AFTER, TEXTS, UpdateGivenUp, UpdateRun,
)

OLD, NEW = 'a' * 40, 'b' * 40


class Mod:
    mirrors = 'mirrors'

    def __init__(self):
        self.info = SimpleNamespace(state='idle')

    def set_state(self, state, **kwargs):
        self.info = SimpleNamespace(state=state, **kwargs)


class Manager:
    """What the limits use of the RestartManager of Alasio"""

    def __init__(self):
        self.mod = Mod()
        self.update_check = SimpleNamespace(mods={'apc': self.mod}, names=lambda: ['apc'])
        self.workers = {'main': SimpleNamespace(state='idle')}
        self.lines = []
        self.worker_manager = SimpleNamespace(state=self.workers, on_worker_info=self.line)
        self.spawned = []
        self.noted = 0
        self.daily = SimpleNamespace(note_full_update=self.note)

    def line(self, name, line):
        self.lines.append((name, line))

    def note(self):
        self.noted += 1

    def spawn(self, func, *args):
        self.spawned.append(func)

    async def press(self, *steps):
        """steps: (seconds, state of the config from then on)"""
        for at, state in steps:
            await trio.sleep_until(self.begin + at)
            self.workers['main'].state = state


class Job:
    changed = False


@pytest.fixture(autouse=True)
def langs(monkeypatch):
    real = start_update.page_langs

    async def page_langs():
        return ['zh-CN']
    monkeypatch.setattr(start_update, 'page_langs', page_langs)
    return real


@pytest.fixture(autouse=True)
def lines_take_no_time(monkeypatch):
    """The clock of run_update() jumps on while a thread works, the end of an update would overtake its last line"""
    in_thread = trio.to_thread.run_sync

    async def run_sync(func, *args, **kwargs):
        if getattr(func, '__func__', None) is Manager.line:
            return func(*args)
        return await in_thread(func, *args, **kwargs)
    monkeypatch.setattr(trio.to_thread, 'run_sync', run_sync)


def run_update(update, *steps, flow='startup'):
    """
    Returns:
        tuple[Manager, list[str], float]: And what full_update() returned, after how many seconds
    """
    manager = Manager()

    async def main():
        manager.begin = trio.current_time()
        async with trio.open_nursery() as nursery:
            nursery.start_soon(manager.press, *steps)
            changed = await start_update.full_update(manager, SimpleNamespace(name=flow), update)
            seconds = trio.current_time() - manager.begin
            nursery.cancel_scope.cancel()
        return manager, changed, seconds
    result = trio.run(main, clock=trio.testing.MockClock(autojump_threshold=0))
    assert UpdateRun.current is None
    return result


def lasts(seconds, state='downloading', result=()):
    async def update(manager, flow):
        manager.mod.set_state(state)
        await trio.sleep(seconds)
        manager.mod.set_state('uptodate')
        return list(result)
    return update


def test_nobody_waits():
    manager, changed, seconds = run_update(lasts(1000, result=['apc']))
    assert changed == ['apc'] and seconds == pytest.approx(1000)
    assert not manager.lines and not manager.spawned


def test_a_waiting_config_starts():
    manager, changed, seconds = run_update(lasts(1000), (5, 'resuming'))
    assert changed == []
    assert seconds == pytest.approx(5 + START_WAIT, abs=0.3)
    assert manager.lines == [('main', TEXTS['wait']['zh-CN'].format(START_WAIT)), ('main', TEXTS['given_up']['zh-CN'])]
    assert manager.mod.info.state == 'idle'
    assert manager.spawned == [start_update.fetch_later]


def test_the_wait_ends_with_the_last_config():
    # ✕ and nothing else: nobody waits any more, the next one that does has the whole time
    manager, changed, seconds = run_update(lasts(60, result=['apc']), (5, 'resuming'), (15, 'idle'))
    assert changed == ['apc'] and seconds == pytest.approx(60)


def test_start_pressed_again_skips():
    manager, changed, seconds = run_update(lasts(1000), (5, 'resuming'), (8, 'idle'), (9, 'resuming'))
    assert changed == [] and seconds == pytest.approx(9, abs=0.3)


def test_a_fast_update_is_applied():
    manager, changed, seconds = run_update(lasts(10, result=['apc']), (0, 'resuming'))
    assert changed == ['apc'] and seconds == pytest.approx(10)
    assert not manager.spawned
    # Too short for a line in the log
    manager, *_ = run_update(lasts(TELL_AFTER / 2, result=['apc']), (0, 'resuming'))
    assert not manager.lines


def test_a_failed_update_is_made_up_for():
    async def update(manager, flow):
        manager.mod.set_state('error')
        return []
    manager, changed, _ = run_update(update)
    assert manager.spawned == [start_update.fetch_later]
    assert manager.mod.info.state == 'error'


def test_a_failed_update_is_told():
    async def update(manager, flow):
        await trio.sleep(2)
        manager.mod.set_state('error')
        return []
    manager, *_ = run_update(update, (0, 'resuming'))
    assert manager.lines[-1] == ('main', TEXTS['failed']['zh-CN'])


def test_daily_restart_has_an_end():
    # The schedulers were stopped for it, they wait even if they are in no queue
    manager, changed, seconds = run_update(lasts(5000), flow='daily')
    assert changed == [] and seconds == pytest.approx(DAILY_WAIT, abs=0.3)
    # The process is replaced, its successor makes up for it
    assert not manager.spawned


def test_the_install_has_its_own_time():
    # Unpacking and the check of all files, a slow disk needs longer than the 20 s for the download
    def install(seconds):
        async def update(manager, flow):
            await trio.sleep(3)
            UpdateRun.current.enter('install')
            await trio.sleep(seconds)
            return ['apc']
        return update
    manager, changed, seconds = run_update(install(INSTALL_WAIT - 1), (0, 'resuming'))
    assert changed == ['apc']
    assert manager.lines[-1] == ('main', TEXTS['install']['zh-CN'].format(INSTALL_WAIT))
    manager, changed, seconds = run_update(install(1000), (0, 'resuming'))
    assert changed == [] and seconds == pytest.approx(3 + INSTALL_WAIT, abs=0.3)
    # Whoever presses ✕ and Start does not wait for it
    manager, changed, seconds = run_update(install(1000), (0, 'resuming'), (30, 'idle'), (31, 'resuming'))
    assert changed == [] and seconds == pytest.approx(31, abs=0.3)


def test_the_daily_install_has_the_longer_time():
    async def update(manager, flow):
        UpdateRun.current.enter('install')
        await trio.sleep(INSTALL_WAIT * 2)
        return ['apc']
    manager, changed, seconds = run_update(update, flow='daily')
    assert changed == ['apc'] and seconds == pytest.approx(INSTALL_WAIT * 2)


def replaces(job):
    """An update that replaces files for longer than a config waits for it, then a source that drips"""
    begun, done = threading.Event(), threading.Event()

    def replace(job, commit):
        begun.set()
        assert done.wait(10)
        job.changed = True

    async def update(manager, flow):
        run, manager = UpdateRun.current, UpdateRun.current.manager
        async with trio.open_nursery() as nursery:
            nursery.start_soon(trio.to_thread.run_sync, run.replace, job, True, replace)
            assert await trio.to_thread.run_sync(begun.wait, 10)
            # The clock of the tests runs on while a thread starts, so nobody waits before this moment
            manager.workers['main'].state = 'resuming'
            run.look()
            run.since = run.part_at = trio.current_time() - START_WAIT - 1
            assert run.limit < trio.current_time() and not run.give_up()
            # Nor may it jump while the end of the thread is on its way here, a busy machine let REST_WAIT pass then
            clock = trio.lowlevel.current_clock()
            clock.autojump_threshold = float('inf')
            done.set()
        # Not in the moment after it either
        assert run.written and not run.given_up and (run.part == 'rest' or not run.give_up())
        clock.autojump_threshold = 0
        manager.mod.set_state('uptodate' if job.complete else 'updating')
        await trio.sleep(5000)
    return update


@pytest.mark.parametrize('complete, expected', [(True, ['apc']), (False, [])])
def test_files_are_replaced_to_the_end(complete, expected):
    job = Job()
    job.complete = complete
    manager, changed, seconds = run_update(replaces(job))
    # The backend restarts into the new files, but not into half of them
    assert changed == expected and seconds >= REST_WAIT
    lines = [line for _, line in manager.lines]
    assert lines[-1 if complete else -2] == TEXTS['rest']['zh-CN'].format(REST_WAIT)
    assert manager.spawned == ([] if complete else [start_update.fetch_later])
    # The new process does not wait for the same source again, a start without the update leaves it to the next one
    assert manager.noted == complete


def test_the_components_have_their_own_time():
    # Nothing was replaced: the start after an update whose components were given up
    async def update(manager, flow):
        manager.mod.set_state('uptodate')
        UpdateRun.current.enter('rest')
        # A component has a download of its own, the time stays the same
        await trio.sleep(1)
        UpdateRun.current.enter('install')
        await trio.sleep(5000)
    manager, changed, seconds = run_update(update, (0, 'resuming'))
    assert changed == [] and seconds == pytest.approx(REST_WAIT, abs=0.3)
    # The update page does not say that all is well
    assert manager.mod.info.state == 'error'
    manager, changed, seconds = run_update(update, (0, 'resuming'), (30, 'idle'), (31, 'resuming'))
    assert changed == [] and seconds == pytest.approx(31, abs=0.3)


def test_given_up_without_a_cancel():
    # The thread of replace() was refused, and the job ended with an error of its own
    async def update(manager, flow):
        UpdateRun.current.give_up()
        manager.mod.set_state('error')
        return []
    manager, changed, _ = run_update(update, (0, 'resuming'))
    assert changed == [] and manager.mod.info.state == 'idle'

    async def components(manager, flow):
        UpdateRun.current.enter('rest')
        return await update(manager, flow)
    manager, changed, _ = run_update(components, (0, 'resuming'))
    # A component is missing, the check of the version would not notice
    assert changed == [] and manager.mod.info.state == 'error'


def test_nothing_is_replaced_after_giving_up():
    async def main():
        run = UpdateRun(Manager())
        assert run.give_up()
        with pytest.raises(UpdateGivenUp):
            run.replace(Job(), True, lambda job, commit: pytest.fail('replaced'))
        assert not run.written
    trio.run(main)


def test_a_check_without_a_change_is_no_update():
    async def main():
        run = UpdateRun(Manager())
        run.replace(Job(), True, lambda job, commit: None)
        run.look()
        assert not run.written and run.limit is None
    trio.run(main)


def test_the_limit_does_not_need_the_words(monkeypatch):
    async def page_langs():
        raise RuntimeError
    monkeypatch.setattr(start_update, 'page_langs', page_langs)
    manager, changed, seconds = run_update(lasts(1000), (0, 'resuming'))
    assert seconds == pytest.approx(START_WAIT, abs=0.3) and not manager.lines


@pytest.mark.parametrize('app, pages, expected', [
    # gui.py --run is a connection without a language
    ('system', [], ['zh-CN', 'en-US']), ('system', [('en-US', '')], ['zh-CN', 'en-US']),
    ('ja-JP', [('en-US', '')], ['ja-JP']),
    # The page that shows the config, or one that chose a language. The last one counts
    ('zh-CN', [('en-US', 'main')], ['en-US']), ('system', [('ja-JP', ''), ('en-US', '')], ['ja-JP']),
    ('system', [('zh-CN', 'main'), ('ja-JP', 'jp')], ['ja-JP']),
    ('zh-TW', [], ['zh-CN']), ('system', [('es-ES', 'main')], ['en-US']),
])
def test_page_langs(langs, monkeypatch, app, pages, expected):
    from alasio.backend.topic.state import NavState
    from alasio.backend.ws.ws_server import WebsocketTopicServer
    from alasio.deploy.config import model

    class Topic:
        def __init__(self, lang, config):
            self.nav = NavState(lang=lang, config_name=config)

        @property
        async def nav_state(self):
            return self.nav
    monkeypatch.setattr(WebsocketTopicServer, 'active', {
        str(i): SimpleNamespace(subscribed={'ConnState': Topic(*page)}) for i, page in enumerate(pages)})
    monkeypatch.setattr(model, 'DeployConfig', lambda: SimpleNamespace(
        config=SimpleNamespace(data=SimpleNamespace(Webapp=SimpleNamespace(Lang=app)))))
    assert trio.run(langs) == expected


@trio.testing.trio_test
async def test_texts():
    for text in TEXTS.values():
        assert set(text) == {'zh-CN', 'en-US', 'ja-JP'}
        assert len({'{}' in line for line in text.values()}) == 1
    # What a config waits for has an end, and the log says when
    assert all('{}' in TEXTS[part]['zh-CN'] for part in UpdateRun(None).waits)


@pytest.fixture
def installed(monkeypatch):
    from alasio.backend.app.restart import restart_step
    for owner, name in ((restart_step.RestartStep, 'full_update'), (restart_step.RestartStep, 'update_mod_dep'),
                        (JobBase, 'replace'), (ResetJob, '_validate_file'), (DeployJob, 'alocked'),
                        (DeployJob, '_get_update_pack'), (restart_step, 'logger')):
        # Put back after the test
        monkeypatch.setattr(owner, name, getattr(owner, name))
    start_update.install()
    return restart_step.RestartStep


def test_install(installed, monkeypatch):
    update = installed.full_update
    start_update.install()
    assert installed.full_update is update
    # Every job of Alasio replaces files through the one that is guarded
    from alasio.deploy.pack.job_rebuild import RebuildJob
    from alasio.deploy.pack.job_update import UpdateJob
    assert all(cls.replace is JobBase.replace for cls in (ResetJob, RebuildJob, UpdateJob))


def test_parts_of_the_real_update(installed, monkeypatch, tmp_path):
    async def get_update_pack(old, new):
        return SimpleNamespace(data=b'pack')

    async def main():
        run = UpdateRun(Manager())
        monkeypatch.setattr(UpdateRun, 'current', run)
        job = DeployJob(root=str(tmp_path), server=SimpleNamespace(get_update_pack=get_update_pack))
        pack, kept = await job._get_update_pack(OLD, NEW)
        assert pack.data == b'pack' and not kept and run.part == 'install'
        assert await installed.update_mod_dep(SimpleNamespace(update_check=SimpleNamespace(mods={})), 'apc')
        assert run.part == 'rest'
    trio.run(main)


def test_updates_switched_off(installed):
    manager = SimpleNamespace(update_check=SimpleNamespace(auto=False))
    assert trio.run(installed.full_update, manager) == []


def test_given_up_while_the_folder_is_in_use(installed, tmp_path):
    held, done = threading.Event(), threading.Event()

    def other_apc():
        with DeployJob(root=str(tmp_path)).locked():
            held.set()
            done.wait(10)
    thread = threading.Thread(target=other_apc)
    thread.start()
    held.wait(10)
    entered = []

    async def update(manager, flow):
        async with DeployJob(root=str(tmp_path)).alocked():
            entered.append(True)
    try:
        manager, changed, seconds = run_update(update, (0, 'resuming'))
        assert changed == [] and not entered and seconds == pytest.approx(START_WAIT, abs=0.3)
    finally:
        done.set()
        thread.join()
    # Free again: taken, and given back
    run_update(update, (0, 'resuming'))
    run_update(update, (0, 'resuming'))
    assert len(entered) == 2


def test_check_of_the_files_ends(installed, monkeypatch, tmp_path):
    async def main():
        run = UpdateRun(Manager())
        monkeypatch.setattr(UpdateRun, 'current', run)
        run.give_up()
        # Without the limit it would read the record that is not there
        assert ResetJob._validate_file(None, 'gui.py', None) is None
    trio.run(main)


@pytest.mark.parametrize('source', ['refuses', 'no mirror', 'broken'])
def test_a_failed_request_is_one_line(installed, source):
    import httpx2
    from alasio.deploy.httpclient.probe_mirrors import AllMirrorsFailedError
    error = {'refuses': httpx2.ConnectError('refused'), 'no mirror': AllMirrorsFailedError('none'),
             'broken': ValueError('a bug')}[source]

    async def job():
        raise error
    states = []
    mod = SimpleNamespace(mirrors='mirrors', job=job, set_state=lambda state, error='': states.append((state, error)))
    manager = SimpleNamespace(update_check=SimpleNamespace(mods={'apc': mod}))
    with logger.mock_capture_writer() as capture:
        assert trio.run(installed.update_mod_repo, manager, 'apc') is None
        assert capture.fd.any_contains(type(error).__name__)
        # What is no matter of the network keeps its traceback
        assert capture.fd.any_contains('Traceback') == (source == 'broken')
    assert states == [('error', str(error))]


@pytest.fixture
def download(monkeypatch, tmp_path):
    """A mod whose server has a newer release"""
    job = DeployJob(root=str(tmp_path))
    state = SimpleNamespace(job=job, kept=False, asked=0)

    async def check():
        return DeployCheck(local=OLD, info=LatestInfo(version=NEW, checksum=''))

    async def get_pack(old, new):
        assert (old, new) == (OLD, NEW)
        state.asked += 1
        return SimpleNamespace(data=b'pack'), state.kept
    monkeypatch.setattr(job, 'check', check)
    monkeypatch.setattr(job, '_get_update_pack', get_pack)

    async def get_job():
        return job
    state.mod = Mod()
    state.mod.job = get_job
    return state


def test_download_is_kept_for_the_next_start(download):
    trio.run(start_update.fetch, download.mod)
    with open(download.job.job_file, 'rb') as f:
        assert f.read() == b'pack'
    info = download.mod.info
    assert (info.state, info.current, info.latest) == ('available', OLD, NEW)


@pytest.mark.parametrize('before, after', [('idle', 'uptodate'), ('error', 'error')])
def test_nothing_to_download(download, monkeypatch, before, after):
    async def check():
        return DeployCheck(local=NEW, info=LatestInfo(version=NEW, checksum=''))
    monkeypatch.setattr(download.job, 'check', check)
    download.mod.set_state(before)
    trio.run(start_update.fetch, download.mod)
    # An error is one of the dependencies then, the check of the version says nothing about them
    assert download.mod.info.state == after and not download.asked


def fetch_later(download, monkeypatch, on_wait=lambda: None):
    """
    Returns:
        list[int]: Seconds waited between the tries
    """
    waits = []

    async def sleep(seconds):
        waits.append(seconds)
        on_wait()
    monkeypatch.setattr(start_update.trio, 'sleep', sleep)
    trio.run(start_update.fetch_later, SimpleNamespace(update_check=SimpleNamespace(
        mods={'apc': download.mod, 'other': SimpleNamespace(mirrors=None)})))
    return waits


def test_download_is_tried_again(download, monkeypatch):
    held, done = threading.Event(), threading.Event()

    def update():
        with download.job.locked():
            held.set()
            done.wait(10)

    def on_wait():
        done.set()
        thread.join()
    thread = threading.Thread(target=update)
    thread.start()
    held.wait(10)
    # An update held the lock at first
    assert fetch_later(download, monkeypatch, on_wait) == [start_update.FETCH_RETRY]
    assert download.asked == 2


def test_the_update_page_says_that_the_source_is_down(download, monkeypatch):
    import httpx2
    check, seen, hints = download.job.check, [], []

    async def down():
        raise httpx2.ReadTimeout('')

    def on_wait():
        seen.append(download.mod.info)
        if len(seen) == 3:
            monkeypatch.setattr(download.job, 'check', check)
    monkeypatch.setattr(download.job, 'check', down)
    monkeypatch.setattr(start_update.MIRROR, 'hint', hints.append)
    assert fetch_later(download, monkeypatch, on_wait) == [start_update.FETCH_RETRY] * 3
    assert seen[0].state == 'error' and 'ReadTimeout' in seen[0].error
    # Mirror酱 is asked once, not every half hour
    assert hints == [download.mod]
    # Back again
    assert download.mod.info.state == 'available'


def test_an_old_install_has_no_pack(download, monkeypatch):
    import httpx2

    async def missing(old, new):
        raise httpx2.HTTPStatusError('404', request=None, response=None)
    monkeypatch.setattr(download.job, '_get_update_pack', missing)
    assert not fetch_later(download, monkeypatch)
    assert download.mod.info.state == 'available'


def test_backend_goes_on_without_the_limits(monkeypatch):
    from alasio.backend.app.restart import update_check

    from module import gui
    from module.gui import api, update_watch

    def changed_alasio():
        raise ImportError
    monkeypatch.setattr(start_update, 'install', changed_alasio)
    monkeypatch.setattr(update_watch.UPDATE_WATCH, 'start', lambda: None)
    routers, client = api.get_routers(), update_check.UpdateCheck.client
    # Nor does Mirror酱 take the other routes with it
    monkeypatch.setitem(sys.modules, 'module.gui.mirror_api', None)
    monkeypatch.delattr(gui, 'mirror_api', raising=False)
    assert len(api.get_routers()) == len(routers) - 1 >= 2
    # The one of Mirror酱 stays
    assert update_check.UpdateCheck.client is client


def test_mirror_download_is_enough(download, monkeypatch):
    # Mirror酱 still downloads as the start is given up: GitHub is not asked for the same meanwhile
    source, seen = start_update.MIRROR, []

    async def finished():
        seen.append(download.asked)
        monkeypatch.setattr(source, 'fresh', lambda: True)
    monkeypatch.setattr(source, 'finished', finished)
    assert fetch_later(download, monkeypatch) == []
    assert seen == [0] and download.asked == 0 and download.mod.info.state == 'available'


def test_a_bad_cdk_is_told_where_the_player_looks(monkeypatch):
    monkeypatch.setattr(start_update.MIRROR, 'result', ('7001', '', 7001))
    manager, _, _ = run_update(lasts(3), (1, 'resuming'))
    assert [line for _, line in manager.lines if 'CDK 已过期' in line] == [start_update.MIRROR.message('zh-CN')]
    # What needs nobody is on the update page alone
    monkeypatch.setattr(start_update.MIRROR, 'result', ('network', '', 0))
    manager, _, _ = run_update(lasts(3), (1, 'resuming'))
    assert not [line for _, line in manager.lines if 'Mirror' in line]
