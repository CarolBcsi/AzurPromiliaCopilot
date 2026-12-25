"""
Limits for the update Alasio runs before a scheduler may start. Runs in the backend, installed by module/gui/api.py.

At every start of the backend Alasio brings APC to the newest release (FlowStartup), at the daily restart as well
(FlowDaily). A config the player starts meanwhile is only queued (等待恢复) until that has ended, and it had no end of
its own: a request fails after 30 s without data, so a download that drips never fails, and the lock of the update
folder is waited for without a limit. A player could not start for as long as that lasted (12-25).

Now the update is given up if a config waits for too long, see UpdateRun.limit. Up to the moment files are replaced
that costs nothing: the jobs of Alasio do every request before their one replace(). What was given up is downloaded in
the background and installed at the next start, see fetch_later().
"""
import threading
import time
from contextlib import asynccontextmanager

import trio
from alasio.logger import logger

from module.gui.mirror_source import MIRROR, PLAYER_ACTS

# Seconds a config waits for each part of an update. The check and the download
START_WAIT = 20
# The same at the daily restart, every scheduler is stopped meanwhile. The largest download has 45 MB
DAILY_WAIT = 600
# The files of the download are unpacked, and all others checked: 650 MB on a hard disk, or with a virus scanner
INSTALL_WAIT = 120
# Alasio, if it changed (2 MB). The new APC may need it, this limit is only there for a download that would never end
REST_WAIT = 300
# Seconds a part lasts before a config is told about it
TELL_AFTER = 2
# Seconds between two looks at the queue
LOOK = 0.1
# Seconds until a download in the background is tried again
FETCH_RETRY = 1800

TEXTS = {
    'wait': {
        'zh-CN': '正在检查 / 下载更新，最多等 {} 秒，之后自动启动。不想等：点 ✕，再点一次「启动」',
        'en-US': 'Checking for an update or downloading it. The scheduler starts by itself in {} s at the latest. '
                 'To start now, press ✕, then Start again',
        'ja-JP': 'アップデートを確認・ダウンロード中です。遅くとも {} 秒後に自動で開始します。'
                 'すぐに始めるには ✕ を押して、もう一度「開始」を押してください',
    },
    'daily': {
        'zh-CN': '每日例行重启：正在检查 / 下载更新，最多 {} 秒，之后自动继续',
        'en-US': 'Daily restart: checking for an update or downloading it. It goes on by itself in {} s at the latest',
        'ja-JP': '毎日の再起動：アップデートを確認・ダウンロード中です。遅くとも {} 秒後に自動で再開します',
    },
    'install': {
        'zh-CN': '更新已下载，正在安装，最多 {} 秒，之后自动启动。请不要关闭 APC',
        'en-US': 'The update is downloaded and being installed. The scheduler starts by itself in {} s at the latest, '
                 'please keep APC open',
        'ja-JP': 'アップデートのダウンロードが完了し、インストール中です。遅くとも {} 秒後に自動で開始します。'
                 'APC を閉じないでください',
    },
    'rest': {
        'zh-CN': '正在检查 / 更新 APC 依赖的组件，最多 {} 秒，之后自动启动。请不要关闭 APC',
        'en-US': 'Checking or updating the components APC needs. The scheduler starts by itself in {} s at the latest, '
                 'please keep APC open',
        'ja-JP': 'APC に必要なコンポーネントを確認・更新中です。遅くとも {} 秒後に自動で開始します。'
                 'APC を閉じないでください',
    },
    'given_up': {
        'zh-CN': '更新没有及时完成，先用现在的版本启动。之后会自动补上，也可以随时在「更新」页手动更新',
        'en-US': 'The update was not done in time, the scheduler starts with the present version. It is made up for '
                 'later, or at any time on the update page',
        'ja-JP': 'アップデートが時間内に終わらなかったため、現在のバージョンで開始します。'
                 '後で自動的に適用されます。「更新」ページからいつでも手動で更新できます',
    },
    'failed': {
        'zh-CN': '更新没有成功，先用现在的版本启动。原因见「更新」页，之后会自动重试',
        'en-US': 'The update failed, the scheduler starts with the present version. The update page shows why, '
                 'APC tries again by itself',
        'ja-JP': 'アップデートに失敗したため、現在のバージョンで開始します。'
                 '原因は「更新」ページで確認できます。後で自動的に再試行します',
    },
}


class UpdateGivenUp(Exception):
    pass


async def page_langs():
    """
    Returns:
        list[str]: Language of the page that was opened last, else the one of the app. Both of autorun.py if neither
            is known: every connection begins with en-US, that of gui.py --run and a page without a config stay at it
    """
    from alasio.backend.ws.ws_server import WebsocketTopicServer
    from alasio.deploy.config.model import DeployConfig
    lang = DeployConfig().config.data.Webapp.Lang
    for server in reversed(list(WebsocketTopicServer.active.values())):
        topic = server.subscribed.get('ConnState')
        if topic is None:
            continue
        nav = await topic.nav_state
        if nav.config_name or nav.lang != 'en-US':
            lang = nav.lang
            break
    if lang == 'system':
        return ['zh-CN', 'en-US']
    if lang == 'zh-TW':
        return ['zh-CN']
    return [lang if lang in TEXTS['wait'] else 'en-US']


class UpdateRun:
    """One update of a flow of Alasio"""

    # The one that runs now, None if there is none: an update the player asked for has no limit but a cancel button
    current = None

    def __init__(self, manager, daily=False):
        """
        Args:
            manager (RestartManager): Of Alasio
            daily (bool): If it is the one of the daily restart
        """
        self.manager = manager
        self.daily = daily
        # Nobody sits in front of the daily restart: a disk that needs longer than a start allows gets its update there
        self.waits = {'wait': START_WAIT, 'daily': DAILY_WAIT, 'install': DAILY_WAIT if daily else INSTALL_WAIT,
                      'rest': REST_WAIT}
        self.scope = trio.CancelScope()
        self.begin = trio.current_time()
        # The part of the update that runs, and since when
        self.part = 'daily' if daily else 'wait'
        self.part_at = self.begin
        # Configs that wait, all that ever did, and since when one does
        self.waiting = []
        self.seen = set()
        self.since = None
        self.skip = False
        self.told = set()
        # In the order they were said
        self._tell_lock = trio.Lock()
        # replace() of a job runs in a thread
        self._lock = threading.Lock()
        self.writing = False
        self.written = False
        self.given_up = False

    @property
    def limit(self):
        """
        Returns:
            float: trio time at which the update is given up, None if nobody waits for it
        """
        # Every scheduler was stopped for the daily restart, whether it is in the queue or not
        since = self.begin if self.daily else self.since
        if since is None or (self.skip and not self.written):
            return since
        return max(since, self.part_at) + self.waits[self.part]

    def enter(self, part):
        """
        Args:
            part (str): 'install' once the download is there, 'rest' once the files of APC are up to date
        """
        if self.part not in (part, 'rest'):
            self.part = part
            self.part_at = trio.current_time()

    def replace(self, job, commit, replace):
        """Thread of the job: either the update is given up before the first file is replaced, or it is not any more"""
        with self._lock:
            if self.given_up:
                raise UpdateGivenUp('Given up before a file was replaced')
            self.writing = True
        try:
            return replace(job, commit)
        finally:
            # The check of an install that is up to date gets here as well, and replaces nothing
            self.written = self.written or job.changed
            self.writing = False

    def give_up(self):
        """
        Returns:
            bool: False if files are being replaced, or were a moment ago: what comes after them has its own time
        """
        with self._lock:
            if self.writing or (self.written and self.part != 'rest'):
                return False
            self.given_up = True
        self.scope.cancel()
        return True

    def look(self):
        """Who waits. A config that left the queue and is back: its player pressed ✕ and Start, and will not wait"""
        waiting = [name for name, worker in list(self.manager.worker_manager.state.items())
                   if worker.state in ('resuming', 'updating', 'restarting')]
        self.skip = self.skip or any(name in self.seen and name not in self.waiting for name in waiting)
        self.waiting = waiting
        self.seen.update(waiting)
        if not waiting:
            self.since = None
        elif self.since is None:
            self.since = trio.current_time()
        if self.written:
            self.enter('rest')

    async def tell(self, text, words=None):
        """
        Once in the log of every config that waits

        Args:
            text (str): Key of TEXTS
            words (Callable): Language to message, for a text that is none of TEXTS
        """
        new = [name for name in self.waiting if (name, text) not in self.told]
        if not new:
            return
        self.told.update((name, text) for name in new)
        try:
            async with self._tell_lock:
                for lang in await page_langs():
                    message = words(lang) if words else TEXTS[text][lang].format(self.waits.get(text))
                    for name in new:
                        await trio.to_thread.run_sync(self.manager.worker_manager.on_worker_info, name, message)
        except Exception as e:
            logger.warning(f'[Update] Waiting configs were not told "{text}": {type(e).__name__}: {e}')

    async def watch(self, nursery):
        while True:
            self.look()
            if self.limit is not None and trio.current_time() >= self.limit and self.give_up():
                return
            if trio.current_time() - self.part_at >= TELL_AFTER:
                # On its own, the limit does not wait for the words
                nursery.start_soon(self.tell, self.part)
            await trio.sleep(LOOK)


async def full_update(manager, flow, update):
    """
    Args:
        manager (RestartManager):
        flow (Flow): FlowStartup, FlowDaily or one that became the daily restart
        update (Callable): RestartStep.full_update

    Returns:
        list[str]: The mods whose files changed, the flow restarts the backend then
    """
    run = UpdateRun.current = UpdateRun(manager, daily=flow is not None and flow.name != 'startup')
    changed = []
    try:
        async with trio.open_nursery() as nursery:
            nursery.start_soon(run.watch, nursery)
            with run.scope:
                changed = await update(manager, flow)
            nursery.cancel_scope.cancel()
    finally:
        UpdateRun.current = None
    if MIRROR.result[0] in PLAYER_ACTS:
        run.look()
        await run.tell('mirror', MIRROR.message)
    mods = manager.update_check.mods
    given_up = run.given_up and not changed
    if given_up:
        logger.warning(f'[Update] Given up after {trio.current_time() - run.begin:.0f}s ({run.part}), '
                       f'files replaced: {run.written}')
        for name, mod in mods.items():
            if run.part == 'rest' and mod.info.state in ('uptodate', 'error'):
                if mod.info.state == 'uptodate' and run.written:
                    changed.append(name)
                mod.set_state('error', error='The components it needs were not updated in time, restart APC to retry')
            elif mod.info.state in ('checking', 'downloading', 'updating', 'error'):
                mod.set_state('idle')
        if changed:
            # As Alasio does after components that failed: the new process does not wait for the same source again
            manager.daily.note_full_update()
    if not changed and (given_up or any(mod.info.state == 'error' for mod in mods.values())):
        run.look()
        await run.tell('given_up' if given_up else 'failed')
        if not run.daily:
            manager.spawn(fetch_later, manager)
    return changed


async def fetch_later(manager):
    """
    Download what a start did not get, and keep it where an interrupted update of Alasio leaves its download: the next
    start asks the server for its checksum alone. An install older than the last releases has no such pack, it is
    brought up to date by the daily restart or the update page.
    """
    import httpx2
    # Two downloads of the same would share the bad line
    await MIRROR.finished()
    hinted = False
    while True:
        again = False
        for mod in manager.update_check.mods.values():
            if mod.mirrors is None:
                continue
            try:
                await fetch(mod)
            except Exception as e:
                logger.info(f'[Update] The download in the background failed: {type(e).__name__}: {e}')
                if mod.info.state in ('idle', 'error'):
                    # No answer at all: the update page says so, or nobody would know
                    mod.set_state('error', error=f'{type(e).__name__}: {e}')
                    if not hinted:
                        hinted = True
                        MIRROR.hint(mod)
                again = again or not isinstance(e, httpx2.HTTPStatusError)
        if not again:
            return
        await trio.sleep(FETCH_RETRY)


async def fetch(mod):
    """
    Args:
        mod (ModUpdateCheck):
    """
    from alasio.ext.path.atomic import atomic_write

    job = await mod.job()
    found = await job.check()
    versions = {'current': found.local, 'latest': found.info.version, 'checked_at': int(time.time())}
    if found.uptodate():
        if mod.info.state == 'idle':
            mod.set_state('uptodate', **versions)
        return
    if mod.info.state in ('idle', 'error'):
        # The update page offers it at once
        mod.set_state('available', **versions)
    if not found.local or MIRROR.fresh():
        return
    pack, kept = await job._get_update_pack(found.local, found.info.version)

    def keep():
        # An update that runs now has the lock, and its own download
        with job.locked(timeout=0):
            atomic_write(job.job_file, pack.data)

    if not kept:
        await trio.to_thread.run_sync(keep)
    logger.info(f'[Update] Downloaded in the background, for the next start: {found.info.version}')


class StepLogger:
    """
    Logger of the update steps of Alasio. They write a failed request with its traceback, 700 lines with the locals of
    every frame, and the backend answers nobody meanwhile: 17 s of CPU on a small ARM board (12-25). The kind of the
    error is all there is to say about it, a timeout has no text of its own.
    """

    def __getattr__(self, name):
        return getattr(logger, name)

    def exception(self, event, *args, **kwargs):
        import httpx2
        from alasio.deploy.httpclient.probe_mirrors import AllMirrorsFailedError
        if isinstance(event, (httpx2.HTTPError, AllMirrorsFailedError, UpdateGivenUp)):
            logger.error(f'[Update] {type(event).__name__}, APC runs without the update')
        else:
            logger.exception(event, *args, **kwargs)


def install():
    """Put the limits around the update of Alasio, before its first flow runs"""
    from alasio.backend.app.restart import restart_step
    from alasio.backend.app.restart.restart_step import RestartStep
    from alasio.deploy.pack.job import DeployJob
    from alasio.deploy.pack.job_base import JobBase
    from alasio.deploy.pack.job_reset import ResetJob
    from alasio.ext.file.filelock import FilelockTimeout

    if hasattr(RestartStep.full_update, 'apc_limited'):
        return
    update, update_dep = RestartStep.full_update, RestartStep.update_mod_dep
    replace, validate, alocked, get_pack = \
        JobBase.replace, ResetJob._validate_file, DeployJob.alocked, DeployJob._get_update_pack

    async def limited_update(self, flow=None):
        if not self.update_check.auto or not restart_step.has_supervisor():
            return await update(self, flow)
        return await full_update(self, flow, update)

    async def limited_dep(self, name):
        if UpdateRun.current is not None:
            UpdateRun.current.enter('rest')
        return await update_dep(self, name)

    async def limited_pack(self, *args, **kwargs):
        run, here = UpdateRun.current, MIRROR.fresh()
        try:
            pack = await get_pack(self, *args, **kwargs)
            here = True
            return pack
        finally:
            # From Mirror酱 it has another form, and is here as well
            if run is not None and here:
                run.enter('install')

    def limited_replace(self, commit=True):
        run = UpdateRun.current
        return replace(self, commit) if run is None else run.replace(self, commit, replace)

    def limited_validate(self, path, info):
        # Threads a cancel does not reach, on a slow disk the check of all files takes long. "Nothing to repair" ends it
        # without an error, nothing is replaced any more, see UpdateRun.replace()
        run = UpdateRun.current
        return None if run is not None and run.given_up else validate(self, path, info)

    @asynccontextmanager
    async def limited_lock(self, timeout=None):
        if UpdateRun.current is None or timeout is not None:
            async with alocked(self, timeout) as lock:
                yield lock
            return
        # Alasio waits in a thread that a cancel does not reach
        told = False
        while True:
            try:
                self.lock.acquire(timeout=0)
                break
            except FilelockTimeout:
                if not told:
                    logger.warning('[Update] The update folder is in use, is APC open twice?')
                    told = True
                await trio.sleep(LOOK)
        try:
            yield self.lock
        finally:
            self.lock.release()

    limited_update.apc_limited = True
    RestartStep.full_update = limited_update
    RestartStep.update_mod_dep = limited_dep
    DeployJob._get_update_pack = limited_pack
    JobBase.replace = limited_replace
    ResetJob._validate_file = limited_validate
    DeployJob.alocked = limited_lock
    restart_step.logger = StepLogger()
