"""
Mirror酱 (mirrorchyan.com) as a second source of the updates, for players whose way to GitHub is slow or blocked. Runs
in the backend, installed by module/gui/api.py. While RID is empty none of it exists: no request, no setting, no route.

Alasio downloads and installs as ever, only the bytes come from another place: its HTTP client asks MIRROR.reply()
first, which answers for the update server out of the ZIP of Mirror酱 (module/gui/mirror_zip.py).

Mirror酱 is asked at a start, at the daily restart and by 检查更新, one call each, never by the checks every 5 minutes.
A CDK has a number of downloads per day, and a call that returns a url may be one. So its file is fetched at once, on
one connection, by a task no update flow can cancel, and kept until it is installed. A version whose url was handed out
is not asked for again by itself, only by 检查更新. Without a CDK a call is free: where a url could be handed out for
nothing, that one comes first.

Whatever goes wrong the update comes from GitHub. A CDK and the urls Mirror酱 hands out are secrets: neither is in a
log, and no text of an HTTP error is, it has the url in it.
"""
import hashlib
import json
import logging
import os
import re
import time
from contextvars import ContextVar

import httpx2
import trio
from alasio.logger import logger

from module.gui.mirror_zip import MirrorZip, MirrorZipError
from module.gui.update_net import Network
from module.pause import apc_version
from module.update import newer_version, save_newest, version_tuple

# Resource id Mirror酱 gives us. Empty: Mirror酱 is not part of APC
RID = 'AzurPromiliaCopilot'
API = 'https://mirrorchyan.com/api/resources/{}/latest'
# Where a player gets a CDK. source: their statistics show which program sent him
PAGE = 'https://mirrorchyan.com/?source=apc_update_page'
SCHEMES = ('https',)
SOURCES = ('auto', 'github', 'mirror')
MOD = 'apc'

# Seconds without a word of the answer to the one question, and for all of it. A question that was given up may have
# cost a download, so one that takes the way through the proxy of the system has the same 10 s there
ASK_TIMEOUT = 10
ASK_LIMIT = 20
# Seconds for a connection. With a url in hand it is worth more patience, the url is good for one request
CONNECT_TIMEOUT = 4
FETCH_CONNECT_TIMEOUT = 10
# Seconds an update flow waits for the download, then it goes on with GitHub. A start has its own, shorter limit
FETCH_WAIT = 240
# Seconds until a download is given up that no flow waits for any more
FETCH_LIMIT = 1800
# Seconds an answer says something about the newest version. The automatic checks do not ask again without a CDK
ANSWER_KEEPS = 6 * 3600
MAX_ANSWER = 1 << 20
MAX_ZIP = 512 * 1024 * 1024

_GITHUB = {'zh-CN': '。现在改从 GitHub 更新', 'en-US': '. The update comes from GitHub instead',
           'ja-JP': '。代わりに GitHub から更新します'}
_AGAIN = {'zh-CN': '。再点「检查更新」会重新下载，算一次当日下载次数',
          'en-US': '. "Check for updates" downloads it once more, that counts as one of the downloads of the day',
          'ja-JP': '。「更新を確認」を押すともう一度ダウンロードします（1 日のダウンロード回数を 1 回使います）'}
# What a player reads about the last answer. {version}, {code} and {percent} are filled in
RESULTS = {
    'fetching': {'zh-CN': '正在从 Mirror酱 下载 {version}（{percent}%）',
                 'en-US': 'Downloading {version} from MirrorChyan ({percent}%)',
                 'ja-JP': 'MirrorChyan から {version} をダウンロード中（{percent}%）'},
    'ready': {'zh-CN': '{version} 已从 Mirror酱 下载好，点「更新」或下次启动时安装',
              'en-US': '{version} is downloaded from MirrorChyan. "Update" or the next start installs it',
              'ja-JP': '{version} を MirrorChyan からダウンロードしました。「更新」を押すか、次回起動時に適用します'},
    'uptodate': {'zh-CN': 'Mirror酱：已是最新版本（{version}）', 'en-US': 'MirrorChyan: up to date ({version})',
                 'ja-JP': 'MirrorChyan：最新バージョンです（{version}）'},
    'newest': {'zh-CN': 'Mirror酱：最新版本是 {version}', 'en-US': 'MirrorChyan: the newest version is {version}',
               'ja-JP': 'MirrorChyan：最新バージョンは {version} です'},
    'no_cdk': {'zh-CN': '有新版本 {version}。没有填写 CDK，从 GitHub 更新；GitHub 连不上时，填写 Mirror酱 CDK 就能下载',
               'en-US': '{version} is available. Without a CDK it comes from GitHub. If GitHub cannot be reached, a '
                        'MirrorChyan CDK gets it',
               'ja-JP': '新しいバージョン {version} があります。CDK が未入力のため GitHub から更新します。'
                        'GitHub に接続できない場合は MirrorChyan の CDK を入力するとダウンロードできます'},
    'no_url': {'zh-CN': 'Mirror酱 有新版本 {version}，但没有给出下载地址',
               'en-US': 'MirrorChyan has {version} but gave no download address',
               'ja-JP': 'MirrorChyan に {version} がありますが、ダウンロード先が得られませんでした'},
    'once': {'zh-CN': '{version} 已从 Mirror酱 下载过一次，没有成功',
             'en-US': '{version} was requested from MirrorChyan once and did not arrive',
             'ja-JP': '{version} は MirrorChyan から一度ダウンロードを試みましたが、完了していません'},
    'network': {'zh-CN': '连不上 Mirror酱', 'en-US': 'MirrorChyan cannot be reached',
                'ja-JP': 'MirrorChyan に接続できません'},
    'broken': {'zh-CN': '从 Mirror酱 下载 {version} 时中断',
               'en-US': 'The download of {version} from MirrorChyan broke off',
               'ja-JP': 'MirrorChyan からの {version} のダウンロードが中断しました'},
    'checksum': {'zh-CN': '从 Mirror酱 下载的 {version} 校验不通过，已丢弃',
                 'en-US': '{version} from MirrorChyan failed its checksum and was thrown away',
                 'ja-JP': 'MirrorChyan からダウンロードした {version} は検証に失敗したため破棄しました'},
    'content': {'zh-CN': '从 Mirror酱 下载的 {version} 不是 APC 的更新包，已丢弃',
                'en-US': '{version} from MirrorChyan is no update of APC and was thrown away',
                'ja-JP': 'MirrorChyan からダウンロードした {version} は APC の更新ファイルではないため破棄しました'},
    'disk': {'zh-CN': 'Mirror酱 的更新包无法保存到硬盘',
             'en-US': 'The update from MirrorChyan cannot be saved on the disk',
             'ja-JP': 'MirrorChyan の更新ファイルをディスクに保存できません'},
    'lacks': {'zh-CN': '更新包里没有这次需要的全部文件（你电脑上有文件被改动过或不见了），从 GitHub '
                       '也没有拿到。再点「检查更新」会下载完整的更新包，算一次当日下载次数',
              'en-US': 'The update does not have all files that are needed (files on this PC were changed or are '
                       'gone), and they did not come from GitHub. "Check for updates" downloads the whole update, '
                       'that counts as one of the downloads of the day',
              'ja-JP': '必要なファイルの一部が更新ファイルに含まれておらず（この PC のファイルが変更されたか、'
                       'なくなっています）、GitHub からも取得できませんでした。「更新を確認」を押すと完全な'
                       '更新ファイルをダウンロードします（1 日のダウンロード回数を 1 回使います）'},
    '7001': {'zh-CN': 'Mirror酱 CDK 已过期，请续期或换一个',
             'en-US': 'The MirrorChyan CDK has expired, renew or replace it',
             'ja-JP': 'MirrorChyan の CDK の有効期限が切れています。更新するか、別の CDK を入力してください'},
    '7002': {'zh-CN': 'Mirror酱 CDK 不对，请检查有没有填错',
             'en-US': 'The MirrorChyan CDK is wrong, check what was entered',
             'ja-JP': 'MirrorChyan の CDK が正しくありません。入力内容を確認してください'},
    '7003': {'zh-CN': '这个 Mirror酱 CDK 今天的下载次数已用完，明天再试',
             'en-US': 'This MirrorChyan CDK has used up its downloads of today, try again tomorrow',
             'ja-JP': 'この MirrorChyan CDK の本日のダウンロード回数を使い切りました。明日もう一度お試しください'},
    '7004': {'zh-CN': '这个 Mirror酱 CDK 的类型不能用于 APC', 'en-US': 'This kind of MirrorChyan CDK is not for APC',
             'ja-JP': 'この種類の MirrorChyan CDK は APC では使えません'},
    '7005': {'zh-CN': '这个 Mirror酱 CDK 已被停用，请联系 Mirror酱 客服',
             'en-US': 'This MirrorChyan CDK is blocked, please contact the support of MirrorChyan',
             'ja-JP': 'この MirrorChyan CDK は停止されています。MirrorChyan のサポートにお問い合わせください'},
    '8001': {'zh-CN': 'Mirror酱 上暂时没有 APC 的更新包', 'en-US': 'MirrorChyan has no update of APC at the moment',
             'ja-JP': '現在 MirrorChyan に APC の更新ファイルはありません'},
    'refused': {'zh-CN': 'Mirror酱 拒绝了请求（错误码 {code}）',
                'en-US': 'MirrorChyan refused the request (code {code})',
                'ja-JP': 'MirrorChyan がリクエストを拒否しました（コード {code}）'},
}
# These end with "from GitHub instead", and with "once more by 检查更新"
_FALLS_BACK = {'no_url', 'once', 'network', 'broken', 'checksum', 'content', 'disk', 'refused',
               '7001', '7002', '7003', '7004', '7005', '8001'}
_ONCE_MORE = {'once', 'broken', 'checksum', 'content', 'disk'}
# Nothing but the player helps against these, a start says so in the log of the configs that wait for it
PLAYER_ACTS = {'7001', '7002', '7003', '7004', '7005'}


class Ask:
    """What an update flow may do about Mirror酱, once"""

    def __init__(self, flow='start'):
        """
        Args:
            flow (str): 'start' also for the daily restart, 'check' and 'update' for the two buttons of the player
        """
        self.flow = flow
        self.done = False


# The one of the flow this task belongs to, None for everything that must not ask
ASK = ContextVar('apc_mirror_ask', default=None)


class MirrorError(Exception):
    def __init__(self, key, code=0, unsure=False):
        """
        Args:
            key (str): Of RESULTS
            code (int): Of Mirror酱
            unsure (bool): If the question left and no answer came: it may have cost a download
        """
        super().__init__(key)
        self.key = key
        self.code = code
        self.unsure = unsure


class Settings:
    """Of the whole install, not of a config: neither a config export nor a bug zip has them"""

    def __init__(self, source='auto', cdk=''):
        self.source = source if source in SOURCES else 'auto'
        self.cdk = cdk if isinstance(cdk, str) else ''

    def __repr__(self):
        return f'Settings({self.source}, cdk={"***" if self.cdk else None})'

    @staticmethod
    def file():
        return os.path.join(root(), 'config', 'update_source.json')

    @classmethod
    def read(cls):
        data = read_json(cls.file())
        return cls(data.get('source'), data.get('cdk'))

    def save(self):
        write_json(self.file(), {'source': self.source, 'cdk': self.cdk})

    @property
    def mirror_first(self):
        """
        Returns:
            bool: Without a CDK 自动 asks GitHub alone, see MirrorSource.hint
        """
        return self.source == 'mirror' or (self.source == 'auto' and bool(self.cdk))


def root():
    from alasio.ext import env
    return str(env.PROJECT_ROOT)


def folder():
    return os.path.join(root(), '.pack', 'mirror')


def read_json(file):
    """
    Returns:
        dict: {} if there is none that can be read
    """
    try:
        with open(file, encoding='utf-8') as f:
            data = json.load(f)
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def write_json(file, data):
    """Readable by the user of this PC only"""
    from alasio.ext.path.atomic import atomic_write_stream
    os.makedirs(os.path.dirname(file), exist_ok=True)
    atomic_write_stream(file, [json.dumps(data).encode()], mode=0o600)


def own_version():
    """
    Returns:
        str: 'v0.4.39', the name of a release at Mirror酱. '' for a test build, which has no place in the order
    """
    version = f'v{apc_version()}'
    return version if version_tuple(version) else ''


def newer(version, than):
    return version_tuple(version) > version_tuple(than)


def local_index():
    """
    Returns:
        PackDecodeBase: What the updater last installed, None if it is unknown. It is written at the end of an update:
            after one that was cut off by a crash it is behind the files
    """
    from alasio.deploy.pack.decode_base import PackDecodeBase, PackDecodeError
    try:
        with open(os.path.join(root(), '.pack', 'index.pack'), 'rb') as f:
            index = PackDecodeBase(f.read())
        index.validate_index()
    except (OSError, PackDecodeError):
        return None
    return index


def installed():
    """
    Returns:
        PackDecodeBase: local_index() if it is the one of the version that runs, else None
    """
    index = local_index()
    info = index and index.fileinfo.get('deploy/VERSION')
    if info is None or hashlib.sha1(f'{own_version()[1:]}\n'.encode()).digest() != info.sha1:
        # An update was cut off, this index belongs to the version before
        return None
    return index


def server_path(url):
    """
    Args:
        url (str): Of a request

    Returns:
        str: Its path on the update server, 'packrepo/latest.pack'. '' if it goes elsewhere
    """
    from module.gui.update_watch import mirror_urls
    for server in mirror_urls():
        base = server.rstrip('/').rpartition('/')[0] + '/'
        if url.startswith(base):
            return url[len(base):]
    return ''


async def only_https(request):
    if request.url.scheme not in SCHEMES:
        raise MirrorError('broken')


def http_client(timeout, connect=CONNECT_TIMEOUT):
    """
    One connection. A request that got through may have cost a download, only one that did not goes another way

    Args:
        timeout (float): Seconds between two parts of an answer
        connect (float): Seconds for a connection
    """
    network = Network(once=True, limits=httpx2.Limits(max_connections=1))
    return httpx2.AsyncClient(trust_env=False, follow_redirects=True, max_redirects=5, transport=network,
                              timeout=httpx2.Timeout(timeout, connect=connect),
                              event_hooks={'request': [only_https]})


class Answer:
    """What Mirror酱 says about the newest version"""

    def __init__(self, data):
        self.version = data['version_name']
        if not version_tuple(self.version):
            raise ValueError('No version')
        url, sha256, size = data.get('url'), data.get('sha256'), data.get('filesize')
        self.url = url if isinstance(url, str) else ''
        self.sha256 = sha256.strip().lower() if isinstance(sha256, str) else ''
        self.size = size if isinstance(size, int) else 0
        self.kind = 'incremental' if data.get('update_type') == 'incremental' else 'full'
        expires = data.get('cdk_expired_time')
        self.expires = expires if isinstance(expires, int) else 0

    def __repr__(self):
        return f'Answer({self.version}, {self.kind})'


class MirrorSource:
    def __init__(self):
        # The ZIP that is kept, and its version
        self.package = None
        self.version = ''
        # If the update asked for a file of the release that the ZIP does not have
        self.missed = False
        # Version of APC that Mirror酱 called the newest in this process
        self.current = ''
        # Newest version at Mirror酱 by its last answer, and when that was. '' if the last question got none
        self.newest = ''
        self.newest_at = 0
        # Called with the ModUpdateCheck after every question
        self.told = None
        # Set at the end of the task that asks and downloads, None if there is none
        self.work = None
        self.progress = 0
        # Last result, for the page: key of RESULTS, version and code
        self.result = ('', '', 0)
        # When the CDK ends, as Mirror酱 said in this process. Seconds since 1970, 0 if it did not
        self.expires = 0
        self._settings = None
        # What outlives the process. asked: version whose url was handed out. unsure: own version whose question left
        # and got no answer. full: own version that needs the whole ZIP. behind: own version that was given a url
        # though nothing is newer. version, sha256: of the kept ZIP
        self.state = {}

    @property
    def settings(self):
        """
        Returns:
            Settings:
        """
        if self._settings is None:
            self._settings = Settings.read()
        return self._settings

    def save_settings(self, settings):
        changed = settings.cdk != self.settings.cdk
        settings.save()
        self._settings = settings
        if changed:
            # What was wrong with the CDK before says nothing about this one
            self.expires = 0
            if self.result[0] in PLAYER_ACTS or self.result[0] == 'no_cdk':
                self.result = ('', '', 0)

    @property
    def zip_file(self):
        return os.path.join(folder(), 'update.zip')

    @property
    def state_file(self):
        return os.path.join(folder(), 'state.json')

    def say(self, key, version='', code=0):
        self.result = (key, version, code)
        logger.info(f'[Mirror] {key} {version}{f" ({code})" if code else ""}'.rstrip())

    def answer(self):
        """
        Returns:
            str: Newest version as Mirror酱 said a short time ago, '' if it did not or is not to be asked
        """
        fresh = time.time() - self.newest_at < ANSWER_KEEPS
        return self.newest if fresh and self.settings.source != 'github' else ''

    def message(self, lang):
        """
        Returns:
            str: The last result in words, '' if there is none
        """
        key, version, code = self.result
        if not key or (key in ('uptodate', 'newest') and self.newest and not self.answer()):
            return ''
        lang = lang if lang in _GITHUB else 'zh-CN' if lang == 'zh-TW' else 'en-US'
        text = RESULTS[key][lang].format(version=version.removeprefix('v'), code=code, percent=self.progress)
        if key in _FALLS_BACK:
            text += _GITHUB[lang]
        if key in _ONCE_MORE:
            text += _AGAIN[lang]
        return text

    # The kept ZIP

    def fresh(self):
        """
        Returns:
            bool: If a ZIP is here that waits to be installed, or was only installed in part
        """
        if self.package is None or self.settings.source == 'github':
            return False
        if version_tuple(self.version) != version_tuple(own_version()):
            return newer(self.version, own_version())
        index = local_index()
        return index is None or index.current_version != self.package.commit

    def drop(self):
        """Throw the ZIP away"""
        package, self.package, self.version = self.package, None, ''
        if package is not None:
            package.close()
        try:
            os.remove(self.zip_file)
        except OSError:
            pass

    # Reading a ZIP takes a thread. self.package only changes in the event loop, where everybody else looks at it

    async def open_kept(self):
        """
        The ZIP of an earlier process. The one of the version that runs is kept as well: the components of APC are
        updated after APC itself, that may be in the next process
        """
        self.state = read_json(self.state_file)
        version = str(self.state.get('version', ''))
        if not version_tuple(version) or newer(own_version(), version):
            self.drop()
            return

        def read():
            with open(self.zip_file, 'rb') as f:
                if hashlib.file_digest(f, 'sha256').hexdigest() != self.state.get('sha256'):
                    raise MirrorZipError('checksum')
            return MirrorZip(self.zip_file)
        try:
            self.package, self.version = await trio.to_thread.run_sync(read), version
        except (OSError, MirrorZipError) as e:
            logger.info(f'[Mirror] The kept download is not usable: {type(e).__name__}')
            self.drop()

    async def keep(self, part, answer):
        """
        Args:
            part (str): The finished download
            answer (Answer):

        Raises:
            MirrorZipError: If it is no update of APC, or another version than Mirror酱 says: APC never goes back
        """
        from alasio.ext.path.atomic import atomic_replace

        def examine():
            package = MirrorZip(part)
            try:
                if version_tuple(package.release) != version_tuple(answer.version):
                    raise MirrorZipError('another version')
                package.check_data()
            finally:
                package.close()

        def move():
            # It tries again on Windows, where a virus scanner may hold a new file
            atomic_replace(part, self.zip_file)
            return MirrorZip(self.zip_file)
        await trio.to_thread.run_sync(examine)
        self.drop()
        self.remember(version=answer.version, sha256=answer.sha256)
        self.package = await trio.to_thread.run_sync(move)
        self.version, self.missed = answer.version, False

    def remember(self, **state):
        self.state.update(state)
        write_json(self.state_file, self.state)

    # Asking and downloading

    async def prepare(self, mod, ask):
        """
        Before an update flow of Alasio begins with its own requests: ask, and wait for the download. The work is done
        by a task of its own. Who gives the flow up does not stop it, and an answer that may have cost a download is
        used.

        Args:
            mod (ModUpdateCheck): Of Alasio
            ask (Ask):
        """
        if ask.done:
            return
        ask.done = True
        if self.settings.mirror_first:
            self.start(mod, clicked=ask.flow == 'check')
            await self.finished(FETCH_WAIT)

    def start(self, mod, clicked=False):
        nursery = mod.check_module.nursery
        if self.work is None and nursery is not None and own_version():
            self.work = trio.Event()
            nursery.start_soon(self.run, mod, self.settings, clicked)

    async def finished(self, seconds=float('inf')):
        """Wait for the task that asks and downloads"""
        work = self.work
        if work is not None:
            with trio.move_on_after(seconds):
                await work.wait()

    def hint(self, mod):
        """
        自动 without a CDK, and GitHub did not answer: a call that costs nothing says if something is new, and that a
        CDK would get it
        """
        if RID and self.settings.source == 'auto' and not self.settings.cdk:
            self.start(mod)

    async def run(self, mod, settings, clicked):
        ASK.set(None)
        ready = False
        try:
            if self.package is None:
                await self.open_kept()
            if not self.fresh():
                await self.fetch(settings, clicked)
            ready = self.fresh()
        except MirrorError as e:
            self.say(e.key, self.result[1], e.code)
        except Exception as e:
            # Its text may have the url in it
            logger.warning(f'[Mirror] {type(e).__name__}')
            self.say('disk' if isinstance(e, OSError) else 'broken', self.result[1])
        finally:
            self.work.set()
            self.work = None
        if self.told is not None:
            try:
                self.told(mod)
            except Exception as e:
                # This task runs beside the checks of the updater, an error would end them all
                logger.warning(f'[Mirror] The update page was not told: {type(e).__name__}')
        if ready:
            self.say('ready', self.version)
            try:
                await self.show(mod)
            except Exception as e:
                logger.info(f'[Mirror] The update page does not know of it yet: {type(e).__name__}')

    async def fetch(self, settings, clicked):
        own, cdk = own_version(), settings.cdk
        self.current = self.newest = ''
        self.result = ('', '', 0)
        asked, whole = str(self.state.get('asked', '')), self.state.get('full') == own
        once = not clicked and newer(asked, own)
        unsure = not clicked and self.state.get('unsure') == own
        if cdk and (once or unsure or whole or self.state.get('behind') == own):
            answer = await self.ask(own, '')
            if unsure:
                if newer(answer.version, own):
                    # Its url may have been handed out
                    asked, once = answer.version, True
                self.remember(asked=asked, unsure='')
            if once and not newer(answer.version, asked):
                # Only a version that came after that one is worth another url
                raise self.failed('once', asked)
            if not newer(answer.version, own):
                self.up_to_date(own)
                return
        if cdk:
            # Before the question: APC may be closed while it is out. And a disk that cannot be written shows now, not
            # after a url was handed out
            self.remember(unsure=own)
        try:
            answer = await self.ask('' if whole else own, cdk)
        except MirrorError as e:
            if cdk and e.unsure:
                # Not with the CDK again: the question that costs nothing says if there was a url to hand out
                await self.fetch(settings, False)
                return
            if cdk:
                self.remember(unsure='')
            raise
        found = newer(answer.version, own)
        if cdk:
            url = {} if not answer.url else {'asked': answer.version} if found else {'behind': own}
            self.remember(unsure='', **url)
        self.expires = answer.expires
        if not found:
            self.up_to_date(own)
            return
        try:
            save_newest(answer.version.removeprefix('v'))
        except OSError as e:
            # Windows, while another process reads the file. It is for the texts alone, the url is good only now
            logger.info(f'[Mirror] The number of the newest version was not saved: {type(e).__name__}')
        if not cdk:
            self.say('no_cdk', answer.version)
            return
        if not answer.url:
            raise self.failed('no_url', answer.version)
        self.progress = 0
        self.say('fetching', answer.version)
        await self.download(answer)

    def up_to_date(self, own):
        self.current = own
        if installed() is None:
            # A copy the updater never installed, or not to the end: the number alone does not make it the newest
            self.say('newest', self.newest)
        else:
            self.say('uptodate', own)

    def failed(self, key, version):
        self.result = (key, version, 0)
        return MirrorError(key)

    async def ask(self, current_version, cdk):
        """
        Args:
            current_version (str): '' for the whole ZIP
            cdk (str): '' to learn the newest version only

        Returns:
            Answer:

        Raises:
            MirrorError: Never with another exception behind it, the text of that has the CDK in it
        """
        params = {'current_version': current_version, 'cdk': cdk, 'channel': 'stable', 'user_agent': 'apc'}
        body, sent = bytearray(), []

        async def trace(event, info):
            # Of httpcore. A proxy gets a CONNECT first, that is not the question
            if event.endswith('.send_request_headers.started') and info['request'].method != b'CONNECT':
                sent.append(event)
        try:
            with trio.fail_after(ASK_LIMIT):
                async with http_client(ASK_TIMEOUT) as client:
                    async with client.stream('GET', API.format(RID), params=params,
                                             extensions={'trace': trace}) as response:
                        async for chunk in response.aiter_bytes():
                            body += chunk
                            if len(body) > MAX_ANSWER:
                                raise MirrorError('network')
        except (httpx2.HTTPError, httpx2.InvalidURL, httpx2.StreamError, OSError, trio.TooSlowError):
            raise MirrorError('network', unsure=bool(sent)) from None
        try:
            data = json.loads(body)
            code = data['code']
            if code == 0:
                answer = Answer(data['data'])
                self.newest, self.newest_at = answer.version, int(time.time())
                return answer
        except (ValueError, KeyError, TypeError, AttributeError, RecursionError):
            # A page of a provider, or an error of the server: no answer to the question
            raise MirrorError('network') from None
        code = code if isinstance(code, int) else 0
        raise MirrorError(str(code) if str(code) in RESULTS else 'refused', code)

    async def download(self, answer):
        """
        Args:
            answer (Answer): With a url. It is good for one request

        Raises:
            MirrorError:
        """
        if not re.fullmatch('[0-9a-f]{64}', answer.sha256) or not 0 <= answer.size <= MAX_ZIP:
            raise MirrorError('content')
        os.makedirs(folder(), exist_ok=True)
        part = os.path.join(folder(), 'update.part')
        digest, size = hashlib.sha256(), 0
        try:
            with open(part, 'wb') as f:
                with trio.fail_after(FETCH_LIMIT):
                    async with http_client(30, FETCH_CONNECT_TIMEOUT) as client:
                        async with client.stream('GET', answer.url,
                                                 headers={'Accept-Encoding': 'identity'}) as response:
                            if response.status_code != 200:
                                raise MirrorError('broken')
                            async for chunk in response.aiter_raw(1 << 18):
                                size += len(chunk)
                                if size > (answer.size or MAX_ZIP):
                                    raise MirrorError('checksum')
                                digest.update(chunk)
                                await trio.to_thread.run_sync(f.write, chunk)
                                self.progress = size * 100 // answer.size if answer.size else 0
            if digest.hexdigest() != answer.sha256:
                raise MirrorError('checksum')
            await self.keep(part, answer)
            logger.info(f'[Mirror] Downloaded {answer.version}, {answer.kind}, {size / 1e6:.1f} MB')
        except (httpx2.HTTPError, httpx2.InvalidURL, httpx2.StreamError, trio.TooSlowError):
            raise MirrorError('broken') from None
        except MirrorZipError as e:
            logger.warning(f'[Mirror] The download is refused: {e}')
            raise MirrorError('content') from None
        finally:
            try:
                os.remove(part)
            except OSError:
                pass

    async def show(self, mod):
        """The update page offers what is here. The flow that waited for the download may be gone"""
        shown = ('idle', 'error', 'uptodate', 'available')
        if mod.info.state not in shown:
            return
        found = await (await mod.job()).check()
        if mod.info.state in shown and not found.uptodate():
            mod.set_state('available', current=found.local, latest=found.latest, checked_at=int(time.time()))

    def after(self):
        """After an update flow of Alasio: one that did not get what the ZIP lacks would not get it the next time"""
        if self.missed and self.fresh():
            version = self.version
            self.drop()
            self.say('lacks', version)
            try:
                self.remember(full=own_version(), version='', sha256='')
            except OSError as e:
                # The flow has a result or was given up, that must come through
                logger.warning(f'[Mirror] The state was not saved: {type(e).__name__}')

    # Answering for the update server

    def reply(self, url, header=None):
        """
        Args:
            url (str): Of a request the updater sends
            header (str): Its Range header

        Returns:
            tuple[int, bytes]: Status and body, None if the request goes to the network
        """
        path = server_path(url)
        if not path or self.settings.source == 'github':
            return None
        if path == 'packrepo/latest.pack':
            return (200, self.package.latest_pack) if self.fresh() else self.local_latest()
        # Another release may have other components of the same version. They are updated after APC itself
        if self.package is None or (path.startswith('packdep/') and
                                    version_tuple(self.version) != version_tuple(own_version())):
            return None
        try:
            reply = self.package.reply(path, header)
        except MirrorZipError as e:
            logger.warning(f'[Mirror] The kept download: {e}')
            reply = None
        # It is also asked for things that are never in a ZIP, and for the releases of GitHub
        self.missed = self.missed or (reply is None and path == f'packrepo/{self.package.commit}/full.pack')
        return reply

    def holds(self, index, block):
        """
        Args:
            index (PackDecodeBase): Of what is being installed
            block (StoredBlock): Of Alasio, a part of its full.pack

        Returns:
            bool: If it needs no network
        """
        package = self.package
        return package is not None and self.settings.source != 'github' and \
            package.holds(index, block.data_start, block.data_size)

    def local_latest(self):
        """
        Mirror酱 says this version is the newest. The updater then compares all files with their index and needs no
        network for it. With 自动 only a start believes that: GitHub may have a release some minutes earlier
        """
        if not self.current or self.current != own_version():
            return None
        ask = ASK.get()
        if self.settings.source != 'mirror' and (ask is None or ask.flow != 'start' or newer_version()):
            return None
        index = installed()
        if index is None:
            return None
        return 200, index.current_version.encode() + bytes.fromhex(index.index_checksum)


MIRROR = MirrorSource()


class MirrorTransport(httpx2.AsyncBaseTransport):
    """Between the HTTP client of the updater and the network"""

    def __init__(self, network):
        self.network = network

    async def handle_async_request(self, request):
        reply = MIRROR.reply(str(request.url), request.headers.get('Range'))
        if reply is None:
            return await self.network.handle_async_request(request)
        status, body = reply
        return httpx2.Response(status, content=body)

    async def aclose(self):
        await self.network.aclose()


def install():
    """Put Mirror酱 into the updater of Alasio, before its first flow runs. Nothing happens without a RID"""
    from alasio.backend.app.restart.restart_flow import FlowUpdate
    from alasio.backend.app.restart.restart_step import RestartStep
    from alasio.backend.app.restart.update_check import ModUpdateCheck, UpdateCheck
    from alasio.deploy.pack.local_probe import LocalProbe

    if not RID or hasattr(RestartStep.update_mods, 'apc_mirror'):
        return
    # It writes every url at the level INFO, in case anything ever listens
    logging.getLogger('httpx2').setLevel(logging.WARNING)
    get_job, check, update, flow_run, probe = \
        ModUpdateCheck.job, ModUpdateCheck.update_check, RestartStep.update_mods, FlowUpdate.run, LocalProbe.presence

    def client(self):
        if self._client is None:
            self._client = httpx2.AsyncClient(trust_env=False, transport=MirrorTransport(Network()))
        return self._client

    async def job(self):
        ask = ASK.get()
        if ask is not None and self.name == MOD:
            await MIRROR.prepare(self, ask)
        return await get_job(self)

    async def update_check(self):
        token = ASK.set(Ask('check'))
        try:
            message = await check(self)
        finally:
            ASK.reset(token)
        if self.name == MOD and self.info.state == 'error':
            MIRROR.hint(self)
        return message

    async def update_mods(self, names, flow=None):
        MIRROR.missed = False
        token = ASK.set(ASK.get() or Ask())
        try:
            return await update(self, names, flow=flow)
        finally:
            ASK.reset(token)
            MIRROR.after()

    async def run(self):
        # It looks if there still is an update before it stops the schedulers: the same question
        token = ASK.set(Ask('update'))
        try:
            return await flow_run(self)
        finally:
            ASK.reset(token)

    def presence(self, root):
        # It counts the files that are missing and takes the whole full.pack from the server if they are over 100. Only
        # those that need the server count
        self.blocks = [block for block in self.blocks if not MIRROR.holds(self.decoder, block)]
        return probe(self, root)

    client.apc_network = update_mods.apc_mirror = True
    UpdateCheck.client = client
    ModUpdateCheck.job = job
    ModUpdateCheck.update_check = update_check
    RestartStep.update_mods = update_mods
    FlowUpdate.run = run
    LocalProbe.presence = presence
