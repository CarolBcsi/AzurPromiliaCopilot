"""
What the update page says about a check or an update that failed, `/api/mod/apc/update/state`. Runs in the backend.

Alasio shows the text of the error in red under "更新失败", and a timeout has none. A player whose network does not
reach GitHub saw that without a word more, "RPC call timeout" from the page that waited 5 s for a check of 17 s, and
"所有插件已是最新" beside the button (12-26). Now a failure says in the words of the player what happened, what APC does
about it and what the player can do.
"""
import sys
import time
from functools import partial

import trio
from alasio.ext.starapi.router import APIRouter
from alasio.logger import logger
from starlette.requests import Request
from starlette.responses import JSONResponse

from module.gui import mirror_source
from module.gui.mirror_source import MIRROR, installed, newer, own_version
from module.gui.update_net import Failure, classify
from module.gui.update_watch import MOD
from module.update import last_check, newer_version, save_check

# Seconds a click on 检查更新 waits for its result. The page gives up after 5 s and says so in red, the check goes on
ANSWER_WAIT = 2
# States in which an update runs, or was asked for: what fails then is the update, not the check
UPDATING = {'queued', 'stopping', 'downloading', 'updating'}
SERVERS = {'raw.githubusercontent.com': 'GitHub', 'github.com': 'GitHub'}
# For {who}. Chinese and Japanese have a space beside a name in Latin letters, and none beside a bracket
NAMED = {'zh-CN': ' {name}（{host}）', 'en-US': '{name} ({host})', 'ja-JP': '{name}（{host}）'}
HOST = {'zh-CN': ' {host} ', 'en-US': '{host}', 'ja-JP': '{host} '}
UPDATE_SERVER = {'zh-CN': '更新服务器', 'en-US': 'the update server', 'ja-JP': '更新サーバー'}

REASONS = {
    'timeout': {'zh-CN': '{who}没有回应', 'en-US': '{who} does not answer', 'ja-JP': '{who}から応答がありません'},
    'dns': {'zh-CN': '找不到{who}的地址，可能没有联网，或者 DNS 有问题',
            'en-US': 'The address of {who} was not found. There may be no internet connection, or a problem with DNS',
            'ja-JP': '{who}のアドレスが見つかりません。インターネットに接続していないか、DNS に問題がある可能性が'
                     'あります'},
    'refused': {'zh-CN': '{who}的连接被拒绝，多半是被网络、防火墙或 hosts 文件拦住了',
                'en-US': 'The connection to {who} was refused, most likely by the network, a firewall or the hosts '
                         'file',
                'ja-JP': '{who}への接続が拒否されました。ネットワーク、ファイアウォール、hosts ファイルのいずれかで'
                         '遮断されている可能性があります'},
    'cut': {'zh-CN': '和{who}的连接中途断开了', 'en-US': 'The connection to {who} broke off',
            'ja-JP': '{who}との接続が途中で切れました'},
    'tls': {'zh-CN': '和{who}建立不了加密连接，多半是被网络拦住了',
            'en-US': 'No encrypted connection to {who} is possible, most likely the network blocks it',
            'ja-JP': '{who}と暗号化された接続を確立できません。ネットワークで遮断されている可能性があります'},
    'cert': {'zh-CN': '{who}的安全证书不对。请看看电脑的日期和时间准不准，有没有软件在拦截加密连接',
             'en-US': 'The certificate of {who} is wrong. Check the date and time of this PC, and whether some '
                      'software intercepts encrypted connections',
             'ja-JP': '{who}の証明書が正しくありません。PC の日付と時刻、暗号化された通信に割り込むソフトがないかを'
                      '確認してください'},
    'offline': {'zh-CN': '电脑好像没有联网', 'en-US': 'This PC seems to have no network',
                'ja-JP': 'この PC はネットワークに接続していないようです'},
    'http': {'zh-CN': '{who}回答了错误 {status}', 'en-US': '{who} answered with the error {status}',
             'ja-JP': '{who}がエラー {status} を返しました'},
    'content': {'zh-CN': '收到的不是 APC 的更新文件，可能被网络换成了别的网页（例如要先登录的 Wi-Fi）',
                'en-US': 'What arrived is no update of APC, maybe the page of a network that wants a login first',
                'ja-JP': '受信した内容は APC の更新ファイルではありません。ログインが必要なネットワークのページに'
                         '置き換えられた可能性があります'},
    'disk': {'zh-CN': '更新文件写不进硬盘，可能是硬盘满了，或者文件夹没有写入权限',
             'en-US': 'The update cannot be written to the disk. It may be full, or the folder is read-only',
             'ja-JP': '更新ファイルをディスクに書き込めません。空き容量がないか、フォルダーに書き込み権限がない'
                      '可能性があります'},
    'files': {'zh-CN': '有些文件没能更新，可能正被占用，或者被杀毒软件拦住了',
              'en-US': 'Some files were not updated. They may be in use, or blocked by an antivirus program',
              'ja-JP': '一部のファイルを更新できませんでした。使用中か、ウイルス対策ソフトに止められている可能性が'
                       'あります'},
    'parts': {'zh-CN': 'APC 依赖的组件没有更新成功', 'en-US': 'The components APC needs were not updated',
              'ja-JP': 'APC に必要なコンポーネントを更新できませんでした'},
    'late': {'zh-CN': 'APC 依赖的组件没有及时更新完', 'en-US': 'The components APC needs were not updated in time',
             'ja-JP': 'APC に必要なコンポーネントの更新が時間内に終わりませんでした'},
    'restart': {'zh-CN': '更新已经装好，重启 APC 后生效', 'en-US': 'The update is installed and takes effect after a '
                'restart of APC', 'ja-JP': '更新は適用済みです。APC を再起動すると有効になります'},
    'other': {'zh-CN': '出错了（{detail}）', 'en-US': 'An error occurred ({detail})',
              'ja-JP': 'エラーが発生しました（{detail}）'},
}
PROXY = {
    'dead': {'zh-CN': '系统代理（{address}）也连不上，代理软件好像没有打开',
             'en-US': 'The proxy of the system ({address}) cannot be reached either, the proxy software does not seem '
                      'to run',
             'ja-JP': 'システムのプロキシ（{address}）にも接続できません。プロキシソフトが起動していないようです'},
    'failed': {'zh-CN': '通过系统代理（{address}）也试过，没有成功',
               'en-US': 'It did not work through the proxy of the system ({address}) either',
               'ja-JP': 'システムのプロキシ（{address}）経由でも接続できませんでした'},
    'socks': {'zh-CN': '系统代理是 SOCKS 类型，更新只能用 HTTP 代理',
              'en-US': 'The proxy of the system is of the type SOCKS, an update can only use an HTTP proxy',
              'ja-JP': 'システムのプロキシは SOCKS ですが、更新に使えるのは HTTP プロキシのみです'},
}
# What APC does about it. The next check is 5 to 10 min after one by hand, 5 min after the others
REST = {
    'check': {'zh-CN': '不影响使用，APC 过 5 到 10 分钟会自动再试',
              'en-US': 'APC goes on working and tries again by itself in 5 to 10 minutes',
              'ja-JP': 'APC はこのまま使えます。5～10 分後に自動で再試行します'},
    'update': {'zh-CN': '现在的版本照常使用。可以再点「检查更新」重试，下次启动时也会自动再试',
               'en-US': 'The present version goes on working. "Check for updates" tries again, and so does the next '
                        'start',
               'ja-JP': '現在のバージョンはこのまま使えます。「更新を確認」で再試行でき、次回起動時にも自動で'
                        '再試行します'},
}
HEAD = {'zh-CN': '一直这样的话，下面的办法任选一个：', 'en-US': 'If it stays like this, one of these helps:',
        'ja-JP': '続く場合は、次のいずれかをお試しください：'}
HEAD_NEW = {'zh-CN': '想现在就更新到 {newest}，下面的办法任选一个：',
            'en-US': 'To get {newest} now, use one of these:',
            'ja-JP': '今すぐ {newest} に更新するには、次のいずれかを行ってください：'}
# Beside the button if the newest version is known without GitHub. Mirror酱 may say it, that costs nothing and needs no
# CDK (MirrorSource.hint): 'same', 'new', or 'unsure' for a copy whose own version is not known. 'seen': a check before
# this one found it, and maybe Mirror酱 does not have it yet
NO_ANSWER = {'zh-CN': 'GitHub 连不上；', 'en-US': 'GitHub cannot be reached; ', 'ja-JP': 'GitHub に接続できません。'}
BAD_ANSWER = {'zh-CN': 'GitHub 出错了；', 'en-US': 'GitHub had an error; ', 'ja-JP': 'GitHub でエラーが発生しました。'}
KNOWN = {
    'same': {'zh-CN': 'Mirror酱 显示已是最新版本（{own}）',
             'en-US': 'MirrorChyan says this is the newest version ({own})',
             'ja-JP': 'MirrorChyan によると最新バージョンです（{own}）'},
    'new': {'zh-CN': 'Mirror酱 显示最新版是 {newest}，你现在是 {own}',
            'en-US': 'MirrorChyan says {newest} is the newest version, this is {own}',
            'ja-JP': 'MirrorChyan によると最新は {newest}、現在は {own} です'},
    'seen': {'zh-CN': '已经有新版本 {newest}，你现在是 {own}', 'en-US': '{newest} is out, this is {own}',
             'ja-JP': '新しいバージョン {newest} があります。現在は {own} です'},
    'unsure': {'zh-CN': 'Mirror酱 显示最新版是 {newest}，读不出你现在的版本',
               'en-US': 'MirrorChyan says {newest} is the newest version, the version of this copy is unknown',
               'ja-JP': 'MirrorChyan によると最新は {newest} です。現在のバージョンは不明です'},
}
WAYS_OUT = {
    'mirror': {'zh-CN': '在下面的「更新来源」填写 Mirror酱 CDK，从国内下载更新',
               'en-US': 'Enter a MirrorChyan CDK under "Update source" below, it downloads from mainland China',
               'ja-JP': '下の「更新元」に MirrorChyan の CDK を入力し、中国本土のサーバーからダウンロードする'},
    'mirror_off': {'zh-CN': '把下面的「更新来源」改成「自动」，再填写 Mirror酱 CDK，从国内下载更新',
                   'en-US': 'Set "Update source" below to "Automatic" and enter a MirrorChyan CDK, it downloads from '
                            'mainland China',
                   'ja-JP': '下の「更新元」を「自動」にして MirrorChyan の CDK を入力し、中国本土のサーバーから'
                            'ダウンロードする'},
    'proxy_on': {'zh-CN': '有代理软件的话，打开它的「系统代理」，再点「检查更新」。APC 直连不上时会自动用它',
                 'en-US': 'If you have proxy software, switch on its "system proxy" and press "Check for updates". '
                          'APC uses it by itself when the direct way fails',
                 'ja-JP': 'プロキシソフトがあれば「システムプロキシ」をオンにして「更新を確認」を押す。'
                          '直接つながらないときに APC が自動で使います'},
    'proxy_env': {'zh-CN': '有代理的话，设置环境变量 HTTPS_PROXY 再重启 APC。APC 直连不上时会自动用它',
                  'en-US': 'If you have a proxy, set the environment variable HTTPS_PROXY and restart APC. It is used '
                           'when the direct way fails',
                  'ja-JP': 'プロキシがあれば、環境変数 HTTPS_PROXY を設定して APC を再起動する。'
                           '直接つながらないときに自動で使います'},
    'proxy_start': {'zh-CN': '打开代理软件，再点「检查更新」',
                    'en-US': 'Start the proxy software, then press "Check for updates"',
                    'ja-JP': 'プロキシソフトを起動し、「更新を確認」を押す'},
    'proxy_node': {'zh-CN': '在代理软件里换一个节点，再点「检查更新」',
                   'en-US': 'Choose another node in the proxy software, then press "Check for updates"',
                   'ja-JP': 'プロキシソフトで別のノードを選び、「更新を確認」を押す'},
    'proxy_http': {'zh-CN': '在代理软件里用 HTTP（混合）端口打开「系统代理」，再点「检查更新」',
                   'en-US': 'Switch on the "system proxy" of the proxy software with its HTTP (mixed) port, then press '
                            '"Check for updates"',
                   'ja-JP': 'プロキシソフトの HTTP（混合）ポートで「システムプロキシ」をオンにし、「更新を確認」を'
                            '押す'},
    # The link leads to GitHub, which this player may not reach: the steps are here as well
    'manual': {'zh-CN': '手动更新：关掉 APC，把新的安装包解压到一个新文件夹，再把旧文件夹里的 config 整个复制过去，'
                        '不要解压覆盖旧文件夹',
               'en-US': 'Update by hand: close APC, unzip the new package into a new folder, then copy the whole '
                        'folder config from the old one into it. Never unzip over the old folder',
               'ja-JP': '手動で更新する：APC を閉じ、新しいパッケージを新しいフォルダーに展開し、古いフォルダーの '
                        'config をまるごとコピーする。古いフォルダーに上書きで展開しない'},
}
STEPS = {'zh-CN': '下载和步骤（GitHub）', 'en-US': 'Download and steps (GitHub)',
         'ja-JP': 'ダウンロードと手順（GitHub）'}
# Another way to the server helps against these
_WAY = {'timeout', 'dns', 'refused', 'cut', 'tls', 'cert', 'parts', 'late'}
# A new package changes nothing about these
_NO_WAY = {'offline', 'disk', 'restart'}
_PROXY_WAY = {'dead': 'proxy_start', 'failed': 'proxy_node', 'socks': 'proxy_http'}
# How the texts begin that Alasio, and start_update.py, set without an error behind them
_TEXTS = {'Some files': 'files', 'Some dependencies': 'parts', 'The components': 'late', 'The update is': 'restart'}

router = APIRouter('/update')


def words(texts, lang, **values):
    lang = lang if lang in texts else 'zh-CN' if lang == 'zh-TW' else 'en-US'
    return texts[lang].format(**values)


def app_lang():
    """
    Returns:
        str: Language of the app, for the text a page without this route shows
    """
    from alasio.deploy.config.model import DeployConfig
    try:
        lang = DeployConfig().config.data.Webapp.Lang
    except Exception as e:
        # The state must not stay at "checking" for that
        logger.info(f'[Update] The language of the app is not known: {type(e).__name__}')
        return 'zh-CN'
    return 'zh-CN' if lang == 'system' else lang


def sentences(parts, lang):
    chinese = lang in ('zh-CN', 'zh-TW', 'ja-JP')
    return ('' if chinese else ' ').join(f'{part}{"。" if chinese else "."}' for part in parts)


def reasons(failure, lang):
    """
    Args:
        failure (Failure):
        lang (str): Of the page

    Returns:
        list[str]: What happened, and what is wrong with the proxy
    """
    host = failure.host
    who = words(UPDATE_SERVER, lang) if not host else \
        words(NAMED if host in SERVERS else HOST, lang, name=SERVERS.get(host), host=host)
    text = words(REASONS.get(failure.kind, REASONS['other']), lang, who=who, status=failure.status,
                 detail=failure.detail or failure.kind).strip()
    # Not the host in front of an English sentence
    out = [f'T{text[1:]}' if text.startswith('the ') else text]
    if failure.proxy in PROXY:
        text = words(PROXY[failure.proxy], lang, address=failure.address)
        out.append(text if failure.address else text.replace('（）', '').replace(' ()', ''))
    return out


def newest_known():
    """
    Returns:
        tuple[str, dict]: Of KNOWN and the numbers for it, '' and {} if nobody knows whether there is a new version
    """
    told, seen = MIRROR.answer().removeprefix('v'), newer_version()
    if not told and not seen:
        return '', {}
    own = own_version().removeprefix('v') if installed() is not None else ''
    if not own:
        return ('unsure', {'newest': told, 'own': own}) if told else ('', {})
    if seen and (not told or newer(seen, told)):
        return 'seen', {'newest': seen, 'own': own}
    return 'new' if newer(told, own) else 'same', {'newest': told, 'own': own}


def ways_out(failure, lang):
    """
    Returns:
        list[dict]: text, and link for the one that is explained in docs/INSTALL.md, the words of it
    """
    if failure.kind in _NO_WAY:
        return []
    settings, keys = MIRROR.settings, ['manual']
    if failure.kind in _WAY:
        keys.insert(0, _PROXY_WAY.get(failure.proxy) or
                    ('proxy_on' if sys.platform in ('win32', 'darwin') else 'proxy_env'))
    if mirror_source.RID and failure.kind in _WAY | {'http', 'content'} and \
            (settings.source == 'github' or not settings.cdk):
        # Its servers are in China, elsewhere the other ways are better
        keys.insert(0 if lang in ('zh-CN', 'zh-TW') else len(keys),
                    'mirror_off' if settings.source == 'github' else 'mirror')
    return [{'text': words(WAYS_OUT[key], lang)} | ({'link': words(STEPS, lang)} if key == 'manual' else {})
            for key in keys]


class Failed:
    """The failure an update state of Alasio stands for"""

    def __init__(self, failure, what, set_state, name=MOD):
        """
        Args:
            failure (Failure):
            what (str): 'check', 'update' or 'restart'
            set_state (Callable): With the text as `error`, returns the UpdateInfo
            name (str): Of the mod
        """
        self.failure = failure
        self.what = what
        self.name = name
        self.set_state = set_state
        # UpdateInfo it belongs to: with the next state it is over
        self.info = None

    def show(self):
        self.info = self.set_state(error=self.text(app_lang()))

    def known(self):
        return newest_known() if self.what == 'check' and self.name == MOD else ('', {})

    def rest(self, lang):
        return [words(REST[self.what], lang)] if self.what in REST else []

    def text(self, lang):
        key, numbers = self.known()
        answer = [words(KNOWN[key], lang, **numbers)] if key else []
        return sentences(reasons(self.failure, lang) + answer + self.rest(lang), lang)

    def view(self, lang):
        key, numbers = self.known()
        # With the newest version nothing is to be done
        ways = [] if key == 'same' else ways_out(self.failure, lang)
        out = {
            'failed': self.what,
            'reason': sentences(reasons(self.failure, lang), lang),
            'rest': sentences(self.rest(lang), lang),
            'head': '' if not ways else words(HEAD_NEW, lang, **numbers) if key in ('new', 'seen') else
            words(HEAD, lang),
            'ways': ways,
        }
        if key:
            github = BAD_ANSWER if self.failure.kind in ('http', 'content', 'other') else NO_ANSWER
            out |= {'known': 'new' if key == 'seen' else key, 'newest': numbers['newest'],
                    'line': words(github, lang) + words(KNOWN[key], lang, **numbers)}
        return out


def view(lang):
    """
    Args:
        lang (str): Of the page

    Returns:
        dict[str, dict]: By mod. checked: seconds since 1970 of the last check that got an answer, 0 if there was none.
            failed, reason, rest, head, ways: only if the last one failed. known, newest, line: only if the newest
            version is known all the same
    """
    from alasio.backend.app.restart.update_check import UPDATE_CHECK
    out = {}
    for name, mod in UPDATE_CHECK.mods.items():
        out[name] = {'checked': max(mod.info.checked_at, last_check() if name == MOD else 0)}
        failed = getattr(mod, 'apc_failed', None)
        if failed is not None and failed.info is mod.info:
            out[name] |= failed.view(lang)
            if name == MOD and MIRROR.answer():
                out[name]['checked'] = max(out[name]['checked'], MIRROR.newest_at)
    return out


def mirror_told(mod):
    """
    Mirror酱 was asked, after GitHub maybe. The page looks here again when the state changes, its text does

    Args:
        mod (ModUpdateCheck): Of Alasio
    """
    if MIRROR.newest:
        save_check(MIRROR.newest_at)
        failed = getattr(mod, 'apc_failed', None)
        if failed is not None and failed.info is mod.info:
            failed.show()


@router.get('/state')
async def update_state(request: Request):
    return JSONResponse(view(request.query_params.get('lang', '')), headers={'Cache-Control': 'no-store'})


def install():
    """After mirror_source.install(), what that adds to a check by hand takes its time as well"""
    from alasio.backend.app.restart.update_check import ModUpdateCheck

    MIRROR.told = mirror_told
    if hasattr(ModUpdateCheck.set_state, 'apc_reason'):
        return
    set_state, check, request_check = \
        ModUpdateCheck.set_state, ModUpdateCheck.update_check, ModUpdateCheck._request_check

    def state_with_reason(self, state, current=None, latest=None, checked_at=None, error=''):
        if state == 'uptodate' or (state == 'available' and latest is not None):
            # The update at the start says so without a time
            checked_at = checked_at or int(time.time())
            if self.name == MOD:
                save_check(checked_at)
        if state not in ('error', 'restart-required'):
            return set_state(self, state, current, latest, checked_at, error)
        # Alasio, and fetch_later(), call this where they handle the error, and only have its text for it
        exception = sys.exc_info()[1]
        if exception is not None:
            failure = classify(exception)
        else:
            failure = Failure(next((kind for text, kind in _TEXTS.items() if error.startswith(text)), 'other'),
                              detail=error)
        what = 'restart' if state == 'restart-required' else 'update' if self.info.state in UPDATING else 'check'
        if what == 'restart':
            failure = Failure('restart')
        elif failure.kind in ('files', 'parts', 'late'):
            what = 'update'
        self.apc_failed = Failed(failure, what, partial(set_state, self, state, current, latest, checked_at),
                                 self.name)
        self.apc_failed.show()
        return self.info

    async def check_with_reason(self):
        try:
            return await request_check(self)
        except Exception as e:
            if not str(e):
                # Alasio writes it into the log
                e.args = (str(classify(e)),)
            raise

    async def update_check(self):
        nursery, answer, done = self.check_module.nursery, [], trio.Event()
        if nursery is None:
            return await check(self)

        async def run():
            try:
                answer.append(await check(self))
            except Exception as e:
                logger.error(f'[Update] The check ended with {type(e).__name__}')
            finally:
                done.set()
        nursery.start_soon(run)
        with trio.move_on_after(ANSWER_WAIT):
            await done.wait()
        # The state of the mod tells the rest
        return answer[0] if answer else ''

    state_with_reason.apc_reason = True
    ModUpdateCheck.set_state = state_with_reason
    ModUpdateCheck._request_check = check_with_reason
    ModUpdateCheck.update_check = update_check
