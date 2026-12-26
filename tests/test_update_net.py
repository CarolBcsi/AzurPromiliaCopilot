"""The way to the update servers and the words of a failure, with the updater of Alasio and local servers"""
import base64
import json
import os
import re
import socket
import ssl
import subprocess
import sys
import threading
import time
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from types import SimpleNamespace
from urllib.parse import unquote, urlsplit

import httpx2
import pytest
import trio
from alasio.backend.app.restart import restart_step, update_check
from alasio.backend.app.restart.restart_step import RestartStep
from alasio.backend.app.restart.update_check import UPDATE_CHECK, ModUpdateCheck, UpdateCheck
from alasio.deploy.httpclient.client_base import HttpClientBase
from alasio.deploy.httpclient.probe_mirrors import Mirrors
from alasio.deploy.pack.decode_base import PackDecodeError
from alasio.ext import env
from alasio.ext.path import PathStr
from alasio.ext.starapi.router import StarAPI
from alasio.logger import logger
from starlette.testclient import TestClient

from module.gui import mirror_source, start_update, update_net, update_page
from module.gui.mirror_source import MIRROR, Settings
from module.gui.update_net import Failure, Network, address_of, classify, open_url, system_proxy
from module.gui.update_page import PROXY, REASONS, REST, WAYS_OUT
from module.update import last_check

COMMIT = 'a' * 40
LATEST = COMMIT.encode() + bytes(20)
SERVER = 'http://packs.invalid'
SECRET = 'geheim'
APP_LANG = update_page.app_lang


class Server:
    """The update server, and a proxy that leads to it"""

    def __init__(self):
        self.asked = []
        self.wait = 0
        self.status = 200
        self.body = LATEST
        self.cut = False
        server = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_GET(self):
                try:
                    server.serve(self)
                except OSError:
                    pass

            def do_CONNECT(self):
                time.sleep(server.wait)
                self.send_error(502)
        self.http = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
        self.http.daemon_threads = True
        self.port = self.http.server_port
        self.url = f'http://127.0.0.1:{self.port}'
        threading.Thread(target=self.http.serve_forever, args=(0.02,), daemon=True).start()

    def serve(self, handler):
        # A proxy gets the whole url
        self.asked.append(urlsplit(handler.path).netloc or 'direct')
        time.sleep(self.wait)
        handler.send_response(self.status)
        handler.send_header('Content-Length', str(len(self.body)))
        handler.end_headers()
        handler.wfile.write(self.body[:5] if self.cut else self.body)
        if self.cut:
            handler.close_connection = True

    def close(self):
        self.http.shutdown()
        self.http.server_close()


@pytest.fixture
def server():
    server = Server()
    yield server
    server.close()


def free_port():
    with socket.socket() as s:
        s.bind(('127.0.0.1', 0))
        return s.getsockname()[1]


@pytest.fixture(autouse=True)
def dns(monkeypatch):
    """A name nobody knows, without the wait for a server that says so"""
    real = socket.getaddrinfo

    def getaddrinfo(host, *args, **kwargs):
        if host in ('packs.invalid', b'packs.invalid'):
            raise socket.gaierror(-2, 'Name or service not known')
        return real(host, *args, **kwargs)
    monkeypatch.setattr(socket, 'getaddrinfo', getaddrinfo)


@pytest.fixture(autouse=True)
def proxy(monkeypatch):
    """What the system says about its proxy, empty at first"""
    proxies = {}
    monkeypatch.setitem(update_net.SETTINGS, sys.platform, 'test')
    monkeypatch.setattr(urllib.request, 'getproxies_test', lambda: proxies, raising=False)
    monkeypatch.setattr(urllib.request, 'proxy_bypass_test', lambda host: False, raising=False)
    monkeypatch.setattr(update_net, 'WAYS', update_net.Ways())
    return proxies


def get(*urls, once=False, timeout=2, **options):
    """
    Returns:
        list: The status of every answer, or the error
    """
    out = []

    async def main():
        async with httpx2.AsyncClient(transport=Network(once=once, **options), timeout=timeout) as client:
            for url in urls:
                try:
                    out.append((await client.get(url)).status_code)
                except httpx2.HTTPError as e:
                    out.append(e)
    trio.run(main)
    return out


# The way

def test_direct_first(server, proxy):
    proxy['http'] = f'http://127.0.0.1:{free_port()}'
    # A proxy that is gone costs nothing as long as the direct way works
    assert get(f'{server.url}/x', f'{server.url}/x') == [200, 200]
    assert server.asked == ['direct', 'direct']


def test_through_the_proxy(server, proxy):
    proxy['http'] = f'http://user:{SECRET}@127.0.0.1:{server.port}'
    with logger.mock_capture_writer() as capture:
        assert get(f'{SERVER}/a', f'{SERVER}/b') == [200, 200]
    assert server.asked == ['packs.invalid'] * 2
    # The way is kept: the second request did not try the other one, and one line says so
    lines = [line for line in capture.fd.logs if 'proxy' in line]
    assert len(lines) == 1 and f'127.0.0.1:{server.port}' in lines[0] and SECRET not in ''.join(capture.fd.logs)
    assert update_net.WAYS.proxy_first('packs.invalid')


def test_the_proxy_is_closed_later(server, proxy, monkeypatch):
    proxy['http'] = f'http://127.0.0.1:{server.port}'
    assert get(f'{server.url}/a') == [200]
    # As if it had been the way before
    update_net.WAYS.prefer('127.0.0.1')
    proxy['http'] = f'http://127.0.0.1:{free_port()}'
    server.asked.clear()
    assert get(f'{server.url}/b', f'{server.url}/c') == [200, 200]
    assert server.asked == ['direct', 'direct'] and not update_net.WAYS.proxy_first('127.0.0.1')


@pytest.mark.parametrize('address, how', [('free', 'dead'), ('refuses', 'failed'), ('hangs', 'failed')])
def test_proxy_does_not_help(server, proxy, monkeypatch, address, how):
    monkeypatch.setattr(update_net, 'PROXY_WAIT', 0.3)
    if address == 'refuses':
        # Not what a proxy says to CONNECT
        server.status = 502
    server.wait = 1 if address == 'hangs' else 0
    port = free_port() if address == 'free' else server.port
    proxy['https'] = f'http://user:{SECRET}@127.0.0.1:{port}'
    first, second = get('https://packs.invalid/a', 'https://packs.invalid/b')
    assert isinstance(first, httpx2.ConnectError)
    failure = classify(first)
    assert (failure.kind, failure.proxy, failure.address) == ('dns', how, f'127.0.0.1:{port}')
    # Alasio sends it three times: the proxy is left alone, and still named
    assert classify(second).proxy == how and len(server.asked) == 0
    assert SECRET not in str(first) and 'packs.invalid' in str(first)


def test_what_the_system_says(proxy, monkeypatch):
    url = httpx2.URL('https://raw.githubusercontent.com/x')
    assert system_proxy(url) == ''
    proxy['http'] = 'http://127.0.0.1:1'
    assert system_proxy(url) == ''
    proxy['https'] = '127.0.0.1:7890'
    assert system_proxy(url) == 'http://127.0.0.1:7890'
    monkeypatch.setattr(urllib.request, 'proxy_bypass_test', lambda host: host == url.host)
    assert system_proxy(url) == ''
    monkeypatch.setattr(urllib.request, 'proxy_bypass_test', lambda host: False)
    # Windows with nothing but "socks=127.0.0.1:1080", macOS with SOCKS alone
    proxy['https'] = 'socks4://127.0.0.1:1080'
    assert system_proxy(url) == 'socks'
    del proxy['https']
    proxy['socks'] = 'http://127.0.0.1:1080'
    assert system_proxy(url) == 'socks'


def test_variables_after_the_start(tmp_path, monkeypatch):
    """12-26: Linux has nothing but HTTPS_PROXY, and Alasio drops it before the first request"""
    # The module level, which every process of APC runs
    with open(os.path.join(os.path.dirname(os.path.dirname(__file__)), 'gui.py'), encoding='utf-8') as f:
        start = f.read().split("if __name__ == '__main__':")[0]
    script = tmp_path / 'start.py'
    script.write_text(f'{start}import json\nprint(json.dumps(dict(os.environ)))', encoding='utf-8')
    system = {key: value for key, value in os.environ.items() if not key.upper().endswith('_PROXY')}
    system.update(https_proxy=f'http://u:{SECRET}@127.0.0.1:7890', NO_PROXY='localhost,.cn')
    for _ in range(2):
        # The child of a process that dropped them has them as well
        system = json.loads(subprocess.run([sys.executable, str(script)], env=system, capture_output=True, check=True,
                                           timeout=60).stdout.splitlines()[-1])
    # urllib takes every name with _PROXY at the end for its own, and would not look into the registry of Windows then
    assert not [key for key in system if key.upper().endswith('_PROXY')]
    for key in ('APC_PROXY_HTTPS', 'APC_PROXY_NO'):
        monkeypatch.setenv(key, system[key])
    assert system_proxy(httpx2.URL('https://raw.githubusercontent.com/x')) == f'http://u:{SECRET}@127.0.0.1:7890'
    assert system_proxy(httpx2.URL('https://files.example.cn/x')) == ''


def test_address_without_the_password():
    assert address_of(f'http://user:{SECRET}@10.0.0.1:7890/') == '10.0.0.1:7890'
    assert address_of(f'http://user:{SECRET}@proxy.example') == 'proxy.example'
    assert address_of('http://x:port') == ''


PASSWORD = base64.b64encode(f'u:{SECRET}'.encode()).decode()


def log(errors):
    # No frame of the test itself, that knows the password
    for error in errors:
        try:
            raise error
        except httpx2.TransportError as e:
            logger.exception(e)


@pytest.mark.parametrize('kind', ['cannot be read', 'no port', 'slash in the password', 'refuses', 'silent',
                                  'breaks off'])
def test_the_password_is_in_no_log(world, server, proxy, monkeypatch, kind):
    """Players put their logs into public issues, and Alasio logs an error with the values of every frame"""
    proxy['https'] = proxy['http'] = f'http://u:{SECRET}@127.0.0.1:{server.port}'
    if kind == 'cannot be read':
        def bypass(host):
            settings = proxy['https']
            raise RuntimeError(settings)
        monkeypatch.setattr(urllib.request, 'proxy_bypass_test', bypass)
    elif kind == 'no port':
        proxy['https'] = proxy['http'] = f'http://u:{SECRET}@127.0.0.1:99999'
    elif kind == 'slash in the password':
        proxy['https'] = proxy['http'] = f'http://u:12/{SECRET}@127.0.0.1:{server.port}'
    elif kind == 'silent':
        monkeypatch.setattr(update_net, 'PROXY_WAIT', 0.2)
        server.wait = 0.5
    elif kind == 'breaks off':
        server.cut = True
    server.status = 200 if kind == 'breaks off' else 502
    # The CONNECT for https is refused by this server, http goes through
    world.url = SERVER if kind == 'breaks off' else SERVER.replace('http:', 'https:')
    with logger.mock_capture_writer() as capture:
        mod = world.run(click)
        for once in (False, True):
            log(get(f'{world.url}/a', f'{world.url}/b', once=once))
    # What was wrong with the direct way, not with reading the settings
    assert mod.apc_failed.failure.kind == 'dns'
    everything = '\n'.join([*capture.fd.logs, mod.info.error, json.dumps(update_page.view('zh-CN'))])
    assert 'Traceback' in everything
    assert SECRET not in everything and PASSWORD not in everything


def test_a_question_to_mirror_is_not_given_up_early(server, proxy, monkeypatch):
    """It may have cost a download, and would be asked again"""
    monkeypatch.setattr(update_net, 'PROXY_WAIT', 0.2)
    server.wait = 0.5
    proxy['http'] = server.url
    assert get(f'{SERVER}/a', once=True) == [200] and len(server.asked) == 1
    monkeypatch.setattr(update_net, 'WAYS', update_net.Ways())
    assert isinstance(get(f'{SERVER}/a')[0], httpx2.ConnectError)


def test_a_body_that_breaks_off_leads_to_the_other_way(server, proxy):
    server.cut = True
    first = get(f'{server.url}/a')[0]
    assert classify(first).kind == 'cut' and '127.0.0.1' in str(first)
    proxy['http'] = server.url
    for _ in range(2):
        assert classify(get(f'{server.url}/a')[0]).kind == 'cut'
    assert server.asked == ['direct', f'127.0.0.1:{server.port}', 'direct']


def test_a_question_to_mirror_arrives_once(server, proxy, monkeypatch):
    """An answer may have cost a download: what may have arrived is not sent again another way"""
    monkeypatch.setattr(update_net, 'READ_WAIT', 0)
    proxy['http'] = server.url
    server.wait = 1
    error = get(f'{server.url}/a', once=True, timeout=0.3)[0]
    assert isinstance(error, httpx2.ReadTimeout) and server.asked == ['direct']
    # The proxy was the way before, and does not answer in time
    update_net.WAYS.prefer('127.0.0.1')
    update_net.WAYS.worked.add(('127.0.0.1', server.url))
    server.asked.clear()
    error = get(f'{server.url}/a', once=True, timeout=0.3)[0]
    assert isinstance(error, httpx2.ReadTimeout) and server.asked == [f'127.0.0.1:{server.port}']
    # One that never left is
    server.wait = 0
    server.asked.clear()
    assert get(f'{SERVER}/a', once=True) == [200] and server.asked == ['packs.invalid']


def test_slow_answer(server, monkeypatch):
    server.wait = 0.6
    monkeypatch.setattr(update_net, 'READ_WAIT', 3)
    assert get(f'{server.url}/a', timeout=0.2) == [200]


def test_open_url(server, proxy):
    with open_url(f'{server.url}/a', 2) as response:
        assert response.read() == LATEST
    with pytest.raises(OSError):
        open_url(f'{SERVER}/a', 2)
    proxy['http'] = server.url
    with open_url(f'{SERVER}/a', 2) as response:
        assert response.read() == LATEST
    assert server.asked == ['direct', 'packs.invalid']
    server.status = 404
    with pytest.raises(OSError):
        open_url(f'{server.url}/a', 2)
    assert server.asked[2:] == ['direct']


# The kind of a failure

def test_kinds_of_real_errors(server, monkeypatch):
    refused, dns = get(f'http://127.0.0.1:{free_port()}/', f'{SERVER}/')
    assert classify(refused).kind == 'refused' and classify(dns).kind == 'dns'
    # A test network may know at once that there is no way to it
    assert classify(get('http://192.0.2.1/', timeout=0.5)[0]).kind in ('timeout', 'offline')
    # It speaks no TLS
    assert classify(get(f'https://127.0.0.1:{server.port}/')[0]).kind in ('tls', 'cut')
    monkeypatch.setattr(update_net, 'READ_WAIT', 0)
    server.wait = 1
    assert classify(get(f'{server.url}/', timeout=0.2)[0]).kind == 'timeout'


class Group(Exception):
    def __init__(self, exceptions):
        super().__init__('group')
        self.exceptions = exceptions


def behind(error, *causes):
    """An error of trio with the ones of every address behind it"""
    error.__cause__ = causes[0] if len(causes) == 1 else Group(causes)
    return error


@pytest.mark.parametrize('error, kind', [
    (behind(httpx2.ConnectError(''), ssl.SSLCertVerificationError('x')), 'cert'),
    (behind(httpx2.ConnectError(''), ssl.SSLEOFError('x')), 'tls'),
    (behind(httpx2.ConnectError(''), behind(OSError('all attempts failed'), OSError(101, 'x'), OSError(101, 'x'))),
     'offline'),
    (behind(httpx2.ConnectError(''), behind(OSError('all attempts failed'), TimeoutError(),
                                             ConnectionRefusedError(111, 'x'))), 'refused'),
    (httpx2.ConnectTimeout(''), 'timeout'), (httpx2.RemoteProtocolError('x'), 'cut'),
    (PackDecodeError('x'), 'content'), (PermissionError(13, 'x'), 'disk'), (ValueError('x'), 'other'),
])
def test_kinds(error, kind):
    failure = classify(error)
    assert failure.kind == kind and failure.kind in REASONS and str(failure)


# The updater of Alasio

class World:
    """The updater of an APC whose update server is at `url`"""

    def __init__(self, url):
        self.url = url
        self.pushed = []

    def run(self, flow, scope=None):
        """
        Args:
            flow (Callable): Async, gets the RestartStep and the ModUpdateCheck

        Returns:
            ModUpdateCheck:
        """
        entry = SimpleNamespace(mirrors=Mirrors.from_input(f'{self.url}/packrepo'), pack_deps=())
        check = UpdateCheck()
        mod = ModUpdateCheck(check, SimpleNamespace(name='apc', root=PathStr(str(env.PROJECT_ROOT)), entry=entry))
        check.mods = UPDATE_CHECK.mods = {'apc': mod}
        step = RestartStep(worker_manager=SimpleNamespace(), update_check=check,
                           daily=SimpleNamespace(note_full_update=lambda: None))

        async def main():
            with trio.fail_after(30):
                async with trio.open_nursery() as nursery:
                    check._nursery = nursery
                    await flow(step, mod)
                    mod.stop_check_loop()
                await check.client().aclose()
        trio.run(main)
        return mod


@pytest.fixture
def world(tmp_path, monkeypatch, server):
    (tmp_path / 'config').mkdir()
    monkeypatch.setattr(env, 'PROJECT_ROOT', PathStr(str(tmp_path)))
    monkeypatch.setattr(update_check, 'has_supervisor', lambda: True)
    monkeypatch.setattr(HttpClientBase, 'RETRY_BACKOFF', 0.01, raising=False)
    monkeypatch.setattr(restart_step, 'logger', start_update.StepLogger())
    monkeypatch.setattr(UPDATE_CHECK, 'mods', {})
    monkeypatch.setattr(update_page, 'app_lang', lambda: 'zh-CN')
    # Mirror酱 has its own tests, a hint would ask it
    monkeypatch.setattr(MIRROR, 'hint', lambda mod: None)
    monkeypatch.setattr(MIRROR, '_settings', Settings())
    for cls, name in ((UpdateCheck, 'client'), (ModUpdateCheck, 'set_state'), (ModUpdateCheck, 'update_check'),
                      (ModUpdateCheck, '_request_check')):
        monkeypatch.setattr(cls, name, getattr(cls, name))
    world = World(server.url)
    monkeypatch.setattr(ModUpdateCheck, 'push', lambda self, info: world.pushed.append(info))
    update_net.install()
    update_page.install()
    return world


async def click(step, mod):
    """检查更新, and wait for the end of it"""
    mod._checked_mono = -1000.
    assert await mod.update_check() == ''
    while mod.info.state == 'checking':
        await trio.sleep(0.01)


async def start(step, mod):
    await step.update_mods(['apc'])


def test_a_check_that_fails(world):
    world.url = SERVER
    with logger.mock_capture_writer() as capture:
        mod = world.run(click)
    assert [info.state for info in world.pushed] == ['checking', 'error']
    # For a page that does not know the reasons, and one line of the log
    text = mod.info.error
    assert text == ('找不到 packs.invalid 的地址，可能没有联网，或者 DNS 有问题。'
                    '不影响使用，APC 过 5 到 10 分钟会自动再试。')
    assert [line for line in capture.fd.logs if 'Failed to check "apc": name not found (packs.invalid)' in line]
    view = update_page.view('en-US')['apc']
    assert view['failed'] == 'check' and view['checked'] == 0
    assert view['reason'].startswith('The address of packs.invalid') and 'by itself' in view['rest']
    # Mirror酱 downloads from China: last for a page in English
    assert [bool(way.get('link')) for way in view['ways']] == [False, True, False]
    assert 'MirrorChyan' in view['ways'][-1]['text']
    assert 'Mirror酱' in update_page.view('zh-CN')['apc']['ways'][0]['text']
    # The next state ends it
    mod.set_state('checking')
    assert update_page.view('en-US') == {'apc': {'checked': 0}}


def test_a_timeout_is_never_an_empty_line(world, server, monkeypatch):
    monkeypatch.setattr(update_net, 'READ_WAIT', 0.2)
    monkeypatch.setattr(HttpClientBase, 'PROBE_TIMEOUT', 0.2)
    monkeypatch.setattr('alasio.deploy.httpclient.client_async.AsyncHttpClient.PROBE_TIMEOUT', 0.2)
    server.wait = 1
    for flow in (click, start):
        with logger.mock_capture_writer() as capture:
            mod = world.run(flow)
        assert mod.info.state == 'error' and '127.0.0.1 没有回应' in mod.info.error
        assert not [line for line in capture.fd.logs if re.search(r'(check|update) "apc":\s*$', line)]
        assert [line for line in capture.fd.logs if '"apc": no answer (127.0.0.1)' in line]


def test_an_answer_that_is_no_update(world, server):
    server.status = 404
    assert '127.0.0.1 回答了错误 404' in world.run(click).info.error
    # The page of a hotel
    server.status, server.body = 200, b'<html>'
    mod = world.run(click)
    assert '不是 APC 的更新文件' in mod.info.error and mod.apc_failed.what == 'check'


def test_a_check_that_works(world, server):
    world.run(click)
    assert world.pushed[-1].state == 'available' and world.pushed[-1].latest_version == COMMIT
    assert time.time() - last_check() < 60
    assert update_page.view('zh-CN')['apc'] == {'checked': world.pushed[-1].checked_at}
    # Offline after a restart: the page knows how old the last answer is
    world.url = SERVER
    world.run(start)
    assert update_page.view('zh-CN')['apc']['checked'] == last_check() > 0


def test_a_slow_check_does_not_keep_the_page_waiting(world, server, monkeypatch):
    """The page shows "RPC call timeout" after 5 s"""
    monkeypatch.setattr(update_page, 'ANSWER_WAIT', 0.1)
    server.wait = 1
    seen = []

    async def flow(step, mod):
        begin = trio.current_time()
        mod._checked_mono = -1000.
        seen.append(await mod.update_check())
        seen.append((trio.current_time() - begin < 0.9, mod.info.state))
        # Another click says that one runs, 取消 ends it
        seen.append(await mod.update_check())
        assert mod.cancel_check()
        await trio.sleep(0.05)
        seen.append(mod.info.state)
        await click(step, mod)
        seen.append(mod.info.state)
    world.run(flow)
    assert seen == ['', (True, 'checking'), update_check.BUSY_MESSAGE, 'idle', 'available']


def test_an_update_that_fails(world):
    failures = []

    async def flow(step, mod):
        for state, error in (('downloading', httpx2.ReadError('x')), ('idle', PermissionError(13, 'x'))):
            mod.set_state(state)
            try:
                raise error
            except Exception as e:
                mod.set_state('error', error=str(e))
            failures.append((mod.apc_failed.what, mod.apc_failed.failure.kind))
        for state, text in (('error', 'Some files failed to update, retry the update'),
                            ('error', 'Some dependencies failed to update, retry the update'),
                            ('error', 'The components it needs were not updated in time, restart APC to retry'),
                            ('error', 'another text'),
                            ('restart-required', 'The update is applied, a backend restart is required: x')):
            mod.set_state('idle')
            mod.set_state(state, error=text)
            assert text not in mod.info.error or text == 'another text'
            failures.append((mod.apc_failed.what, mod.apc_failed.failure.kind))
    world.run(flow)
    assert failures == [('update', 'cut'), ('check', 'disk'), ('update', 'files'), ('update', 'parts'),
                        ('update', 'late'), ('check', 'other'), ('restart', 'restart')]


# The words

def test_the_proxy_has_the_name_the_player_knows(monkeypatch):
    # The switch of the proxy software on Windows and macOS, the variable on Linux
    for platform, name, other in (('win32', '「系统代理」', 'HTTPS_PROXY'), ('darwin', '「系统代理」', 'HTTPS_PROXY'),
                                  ('linux', 'HTTPS_PROXY', '「系统代理」')):
        monkeypatch.setattr(update_page.sys, 'platform', platform)
        text = ''.join(way['text'] for way in update_page.ways_out(Failure('timeout', proxy='none'), 'zh-CN'))
        assert name in text and other not in text


@pytest.mark.parametrize('proxy, source, cdk, platform, expected', [
    ('none', 'auto', '', 'win32', ['mirror', 'proxy_on', 'manual']),
    ('none', 'auto', '', 'linux', ['mirror', 'proxy_env', 'manual']),
    ('none', 'auto', '', 'darwin', ['mirror', 'proxy_on', 'manual']),
    ('dead', 'mirror', 'x', 'win32', ['proxy_start', 'manual']),
    ('failed', 'github', 'x', 'darwin', ['mirror_off', 'proxy_node', 'manual']),
    ('socks', 'auto', 'x', 'win32', ['proxy_http', 'manual']),
])
def test_what_the_player_can_do(monkeypatch, proxy, source, cdk, platform, expected):
    monkeypatch.setattr(MIRROR, '_settings', Settings(source, cdk))
    monkeypatch.setattr(update_page.sys, 'platform', platform)
    ways = update_page.ways_out(Failure('timeout', 'raw.githubusercontent.com', proxy=proxy), 'zh-CN')
    assert [way['text'] for way in ways] == [WAYS_OUT[key]['zh-CN'] for key in expected]
    # Without Mirror酱 in APC nothing speaks of it
    monkeypatch.setattr(mirror_source, 'RID', '')
    ways = update_page.ways_out(Failure('timeout', proxy=proxy), 'zh-CN')
    assert not [way for way in ways if 'Mirror' in way['text']]


def test_words():
    for texts in (*REASONS.values(), *PROXY.values(), *REST.values(), *WAYS_OUT.values()):
        assert set(texts) == {'zh-CN', 'en-US', 'ja-JP'} and not any(text.endswith(('。', '.')) for text in
                                                                     texts.values())
    for lang in ('zh-CN', 'zh-TW', 'en-US', 'ja-JP', 'es-ES'):
        for kind in REASONS:
            for proxy in ('', 'none', *PROXY):
                failed = update_page.Failed(Failure(kind, 'raw.githubusercontent.com', 404, 'X', proxy, '1.2.3.4:5'),
                                            'check', None)
                text = failed.text(lang)
                assert '{' not in text and '。。' not in text and '..' not in text, text
                assert json.dumps(failed.view(lang))
                assert ('1.2.3.4:5' in text) == (proxy in ('dead', 'failed'))
    assert 'GitHub（raw.githubusercontent.com）没有回应' in \
        update_page.Failed(Failure('timeout', 'raw.githubusercontent.com'), 'check', None).text('zh-CN')
    # A proxy that has no address
    assert '（）' not in update_page.Failed(Failure('timeout', proxy='failed'), 'check', None).text('zh-CN')


@pytest.mark.parametrize('newest, own, known, pill, line', [
    ('v0.4.48', 'v0.4.46', 'new', '0.4.48', 'GitHub 连不上；Mirror酱 显示最新版是 0.4.48，你现在是 0.4.46'),
    ('v0.4.46', 'v0.4.46', 'same', '0.4.46', 'GitHub 连不上；Mirror酱 显示已是最新版本（0.4.46）'),
    # Mirror酱 gets a release some minutes later
    ('v0.4.45', 'v0.4.46', 'same', '0.4.45', 'GitHub 连不上；Mirror酱 显示已是最新版本（0.4.46）'),
    # A check before this one found 0.4.48, Mirror酱 does not have it yet
    ('v0.4.46', 'v0.4.46', 'seen', '0.4.48', 'GitHub 连不上；已经有新版本 0.4.48，你现在是 0.4.46'),
    # A copy the updater did not install
    ('v0.4.46', '', 'unsure', '0.4.46', 'GitHub 连不上；Mirror酱 显示最新版是 0.4.46，读不出你现在的版本'),
])
def test_mirror_knows_the_newest_version(world, monkeypatch, newest, own, known, pill, line):
    """12-26: "nobody knows whether there is a new version" stood above "Mirror酱：已是最新版本" """
    monkeypatch.setattr(update_page, 'own_version', lambda: own or newest)
    monkeypatch.setattr(update_page, 'installed', lambda: own or None)
    monkeypatch.setattr(MIRROR, 'newest', '')
    monkeypatch.setattr(MIRROR, 'newest_at', 0)
    seen = ['']
    monkeypatch.setattr(update_page, 'newer_version', lambda: seen[0])
    world.url = SERVER
    mod = world.run(click)
    before = update_page.view('zh-CN')['apc']
    assert 'known' not in before and before['checked'] == 0
    # Its answer comes later: the state is pushed once more, the page looks again
    MIRROR.newest, MIRROR.newest_at = newest, int(time.time())
    if known == 'seen':
        seen[0], known = pill, 'new'
    pushed = len(world.pushed)
    MIRROR.told(mod)
    assert len(world.pushed) == pushed + 1 and line.partition('；')[2] in world.pushed[-1].error
    view = update_page.view('zh-CN')['apc']
    assert (view['known'], view['newest'], view['line']) == (known, pill, line)
    assert view['reason'] == before['reason'] and view['checked'] == MIRROR.newest_at == last_check()
    if known == 'same':
        assert view['ways'] == [] and view['head'] == ''
    else:
        assert view['ways'] == before['ways'] and (pill in view['head']) == (known == 'new')
    for lang in ('en-US', 'ja-JP', 'zh-TW'):
        assert pill in update_page.view(lang)['apc']['line'] or known == 'same'
    # An update that broke off is something else, and nobody asked Mirror酱 with the source GitHub
    monkeypatch.setattr(mod.apc_failed, 'what', 'update')
    assert 'known' not in update_page.view('zh-CN')['apc']
    monkeypatch.setattr(mod.apc_failed, 'what', 'check')
    monkeypatch.setattr(MIRROR, '_settings', Settings('github'))
    assert ('known' in update_page.view('zh-CN')['apc']) == bool(seen[0])
    monkeypatch.setattr(MIRROR, '_settings', Settings())
    # Hours later nobody knows, the card of Mirror酱 does not say so either. A version that is out stays out
    MIRROR.newest_at -= 7 * 3600
    monkeypatch.setattr(MIRROR, 'result', ('uptodate', own, 0))
    assert ('known' in update_page.view('zh-CN')['apc']) == bool(seen[0]) and MIRROR.message('zh-CN') == ''
    MIRROR.newest_at = int(time.time())
    assert MIRROR.message('zh-CN')
    # The next state is over it, a late answer does not bring the failure back
    mod.set_state('uptodate')
    MIRROR.told(mod)
    assert mod.info.state == 'uptodate' and 'known' not in update_page.view('zh-CN')['apc']


def test_the_language_cannot_be_read(world, monkeypatch):
    def broken():
        raise ValueError
    monkeypatch.setattr(update_page, 'app_lang', APP_LANG)
    monkeypatch.setattr('alasio.deploy.config.model.DeployConfig', broken)
    world.url = SERVER
    mod = world.run(click)
    assert mod.info.state == 'error' and '找不到' in mod.info.error


def test_route(world, server):
    world.url = SERVER
    world.run(click)
    app = StarAPI()
    app.add_router('/api/mod/apc', update_page.router)
    with TestClient(app, backend='trio') as client:
        answer = client.get('/api/mod/apc/update/state', params={'lang': 'ja-JP'})
        assert answer.headers['cache-control'] == 'no-store' and 'アドレス' in answer.json()['apc']['reason']


def test_link_to_the_steps():
    """The page and the window know one address, the chapter must keep its name"""
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    with open(os.path.join(root, 'deploy', 'patches', '0034-frontend-update-reasons.patch'), encoding='utf-8') as f:
        anchors = re.findall(r'^\+.*docs/INSTALL\.md#([%\w]+)', f.read(), re.M)
    with open(os.path.join(root, 'docs', 'INSTALL.md'), encoding='utf-8') as f:
        chapters = re.findall(r'^## (.+)$', f.read(), re.M)
    assert len(anchors) == 3 and {unquote(anchor) for anchor in anchors} == {'升级'} and '升级' in chapters
