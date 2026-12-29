"""
Updates from Mirror酱 (module/gui/mirror_source.py) with the real jobs of Alasio. A local server plays all three: the
api of Mirror酱, the place its urls point at, and GitHub.
"""
import contextlib
import hashlib
import json
import logging
import os
import re
import stat
import subprocess
import sys
import threading
import time
import zipfile
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from types import SimpleNamespace
from urllib.parse import parse_qs, urlsplit

import pytest
import trio
from alasio.backend.app.restart import restart_step, update_check
from alasio.backend.app.restart.restart_flow import FlowUpdate
from alasio.backend.app.restart.restart_step import RestartStep
from alasio.backend.app.restart.update_check import ModUpdateCheck, UpdateCheck
from alasio.deploy.httpclient.client_base import HttpClientBase
from alasio.deploy.httpclient.probe_mirrors import Mirrors
from alasio.deploy.pack.decode_base import PackDecodeBase
from alasio.deploy.pack.job import DeployJob
from alasio.deploy.pack.job_base import JobBase
from alasio.deploy.pack.local_probe import REQUEST_BUDGET, LocalProbe
from alasio.ext import env
from alasio.ext.path import PathStr
from alasio.ext.starapi.router import StarAPI
from alasio.logger import logger
from starlette.testclient import TestClient

from deploy import build_mirror_zip
from module.gui import mirror_api, mirror_source, start_update, update_net, update_watch
from module.gui.mirror_source import ASK, MIRROR, RESULTS, Ask, MirrorSource, Settings
from module.gui.mirror_zip import CHANGES, MirrorZip, MirrorZipError, data_name

CDK = 'cdk-7f3a9c-secret'
TOKEN = 'one-time-token-51c2'
SECRETS = (CDK, TOKEN)
FILES = {
    '0.4.39': {'gui.py': 'print(1)\n', 'module/a.py': 'a = 1\n', 'module/gone.py': 'old\n', 'README.md': 'same\n'},
    '0.4.40': {'gui.py': 'print(2)\n', 'module/a.py': 'a = 1\n', 'module/new.py': 'b = 2\n' * 500,
               'README.md': 'same\n'},
    # More new files than the updater of Alasio fetches one by one, and one that only moved
    '0.4.41': {'gui.py': 'print(3)\n', 'module/moved.py': 'a = 1\n', 'README.md': 'same\n',
               **{f'assets/{i}.txt': f'{i}\n' for i in range(REQUEST_BUDGET + 30)}},
}


@pytest.fixture(scope='module')
def releases(tmp_path_factory):
    """
    Returns:
        dict[str, SimpleNamespace]: {version: packs, latest, files of the ZIP}
    """
    from alasio.deploy_dev.pack.pack_full import GitRepo, PackFull
    from alasio.deploy_dev.pack.pack_update import PackUpdate
    # The encoder reads .gitattributes of the Alasio checkout, an installed one has none
    alasio = tmp_path_factory.mktemp('alasio')
    (alasio / '.gitattributes').write_text('* text=auto eol=lf\n')
    patch = pytest.MonkeyPatch()
    patch.setattr(env, 'ALASIO_ROOT', PathStr(str(alasio)))
    repo = str(tmp_path_factory.mktemp('repo'))

    def git(*args):
        subprocess.run(['git', '-C', repo, '-c', 'commit.gpgsign=false', '-c', 'user.name=t',
                        '-c', 'user.email=t@localhost', *args], check=True, capture_output=True)
    git('init', '-q')
    out, commits = {}, []
    for version, files in FILES.items():
        for name in os.listdir(repo):
            if name != '.git':
                git('rm', '-rqf', '--ignore-unmatch', name)
        for path, text in {**files, 'deploy/VERSION': f'{version}\n'}.items():
            file = os.path.join(repo, path)
            os.makedirs(os.path.dirname(file), exist_ok=True)
            with open(file, 'w', newline='\n') as f:
                f.write(text)
        git('add', '-A')
        git('commit', '-qm', version)
        pack = PackFull(GitRepo(repo).read_lazy())
        # The component is a pack of the same kind
        packs = dict.fromkeys(('packrepo', 'packdep/alasio'), b''.join(pack.iter_pack_data()))
        latest = pack.latest_pack()
        updates = {commit: b''.join(PackUpdate(pack, commit).iter_pack_data()) for commit in commits}
        commits.append(pack.current_version)
        out[version] = SimpleNamespace(version=version, packs=packs, latest=latest, updates=updates,
                                       files=build_mirror_zip.cut(packs, latest))
    patch.undo()
    return out


def incremental(old, new):
    files = {name: data for name, data in new.files.items() if old.files.get(name) != data}
    changes = {'added': [name for name in files if name not in old.files],
               'modified': [name for name in files if name in old.files],
               'deleted': [name for name in old.files if name not in new.files]}
    return {**files, CHANGES: json.dumps(changes).encode()}


def zip_bytes(tmp_path, files):
    file = str(tmp_path / 'made.zip')
    with zipfile.ZipFile(file, 'w') as z:
        for name, data in files.items() if isinstance(files, dict) else files:
            z.writestr(zipfile.ZipInfo(name), data)
    with open(file, 'rb') as f:
        return f.read()


class Server:
    """Mirror酱 at /api/, its download at /file/, GitHub at /github/"""

    def __init__(self):
        self.asked, self.fetched, self.github = [], [], []
        # For an answer that does not come as long as the test runs
        self.closed = threading.Event()
        self.reply = lambda params: (200, {'code': 8001, 'msg': 'none', 'data': None})
        self.body = b''
        # 'ok', 'drip', 'cut', 'moved'
        self.mode = 'ok'
        self.online = {}
        server = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_GET(self):
                try:
                    server.serve(self, urlsplit(self.path))
                except OSError:
                    pass
        self.http = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
        self.http.daemon_threads = True
        self.url = f'http://127.0.0.1:{self.http.server_port}'
        threading.Thread(target=self.http.serve_forever, args=(0.02,), daemon=True).start()

    def close(self):
        self.closed.set()
        self.http.shutdown()
        self.http.server_close()

    def serve(self, handler, url):
        if url.path.startswith('/api/'):
            params = {key: value[0] for key, value in parse_qs(url.query, keep_blank_values=True).items()}
            self.asked.append(params)
            status, data = self.reply(params)
            self.send(handler, status, data if isinstance(data, bytes) else json.dumps(data).encode())
        elif url.path.startswith('/file/'):
            self.fetched.append((url.query, handler.headers.get('Range')))
            if self.mode == 'moved' and url.query:
                handler.send_response(302)
                handler.send_header('Location', '/file/there')
                handler.send_header('Content-Length', '0')
                handler.end_headers()
                return
            if self.mode == 'drip':
                handler.send_response(200)
                handler.send_header('Content-Length', str(len(self.body)))
                handler.end_headers()
                for i in range(len(self.body)):
                    handler.wfile.write(self.body[i:i + 1])
                    handler.wfile.flush()
                    time.sleep(0.05)
                return
            self.send(handler, 200, self.body, cut=self.mode == 'cut')
        else:
            path = url.path.removeprefix('/github/')
            self.github.append(path)
            data = self.online.get(path)
            if data is None:
                self.send(handler, 404, b'')
                return
            match = re.fullmatch(r'bytes=(\d+)-(\d+)', handler.headers.get('Range') or '')
            if match:
                self.send(handler, 206, data[int(match[1]):int(match[2]) + 1])
            else:
                self.send(handler, 200, data)

    @staticmethod
    def send(handler, status, data, cut=False):
        handler.send_response(status)
        handler.send_header('Content-Length', str(len(data)))
        handler.end_headers()
        handler.wfile.write(data[:len(data) // 2] if cut else data)
        if cut:
            handler.close_connection = True

    def github_has(self, release):
        self.online = {'packrepo/latest.pack': release.latest}
        commit = PackDecodeBase(release.packs['packrepo']).current_version
        self.online[f'packrepo/{commit}/full.pack'] = release.packs['packrepo']

    def mirror_has(self, version, body, sha256='', **data):
        """What Mirror酱 answers: the url only for a CDK and only if there is something newer"""
        self.body = body

        def reply(params):
            out = {'version_name': version, 'version_number': 1, 'channel': 'stable', 'os': '', 'arch': '',
                   'release_note': '', 'custom_data': '', **data}
            if params['cdk'] and params['current_version'] != version:
                out |= {'url': f'{self.url}/file/x?t={TOKEN}', 'filesize': len(body), 'update_type': 'incremental',
                        'sha256': sha256 or hashlib.sha256(body).hexdigest(), 'cdk_expired_time': 1800000000}
            return 200, {'code': 0, 'msg': 'success', 'data': out}
        self.reply = reply


class World:
    """An installed APC 0.4.39, its updater, and the server"""

    def __init__(self, root, server, releases):
        self.root, self.server = root, server
        self.old, self.new = releases['0.4.39'], releases['0.4.40']
        self.commit = {v: PackDecodeBase(r.packs['packrepo']).current_version for v, r in releases.items()}
        trio.run(DeployJob(root=root).unpack, self.old.packs['packrepo'])

    def tree(self):
        out = {}
        for folder, _, files in os.walk(self.root):
            for name in files:
                path = os.path.relpath(os.path.join(folder, name), self.root).replace(os.sep, '/')
                if not path.startswith(('.pack/', 'config/')):
                    with open(os.path.join(self.root, path), encoding='utf-8', newline='') as f:
                        out[path] = f.read()
        return out

    def version(self):
        """The version that is installed, with every file as it was released"""
        tree = self.tree()
        for version, files in FILES.items():
            if tree == {**files, 'deploy/VERSION': f'{version}\n'}:
                return version
        return tree

    def settings(self, source='mirror', cdk=CDK):
        MIRROR.save_settings(Settings(source, cdk))

    def run(self, flow, restart=True):
        """
        Args:
            flow (Callable): Async, gets the RestartStep and the ModUpdateCheck
            restart (bool): If APC was started just now, else it is the same process as before

        Returns:
            ModUpdateCheck:
        """
        if restart:
            self.restart()
        entry = SimpleNamespace(mirrors=Mirrors.from_input(f'{self.server.url}/github/packrepo'), pack_deps=())
        check = UpdateCheck()
        mod = ModUpdateCheck(check, SimpleNamespace(name='apc', root=PathStr(self.root), entry=entry))
        check.mods = {'apc': mod}
        step = RestartStep(worker_manager=SimpleNamespace(), update_check=check,
                           daily=SimpleNamespace(note_full_update=lambda: None))

        async def main():
            with trio.fail_after(60):
                async with trio.open_nursery() as nursery:
                    check._nursery = nursery
                    await flow(step, mod)
                    # The checks every 5 minutes, a check by hand starts them again
                    mod.stop_check_loop()
                await check.client().aclose()
        trio.run(main)
        return mod

    @staticmethod
    def restart():
        if MIRROR.package is not None:
            MIRROR.package.close()
        MIRROR.__init__()

    @staticmethod
    async def start(step, mod):
        await step.update_mods(['apc'])

    @staticmethod
    async def check(step, mod):
        mod._checked_mono = -1000.
        await mod.update_check()

    def cdks(self):
        return [params['cdk'] for params in self.server.asked]


@pytest.fixture
def server():
    server = Server()
    yield server
    server.close()


@pytest.fixture
def world(tmp_path, monkeypatch, server, releases):
    root = str(tmp_path / 'apc')
    os.makedirs(os.path.join(root, 'config'))
    monkeypatch.setattr(env, 'PROJECT_ROOT', PathStr(root))
    monkeypatch.setattr(mirror_source, 'RID', 'TEST')
    monkeypatch.setattr(mirror_source, 'API', f'{server.url}/api/{{}}/latest')
    monkeypatch.setattr(mirror_source, 'SCHEMES', ('http',))
    monkeypatch.setattr(update_watch, 'mirror_urls', lambda: [f'{server.url}/github/packrepo'])
    monkeypatch.setattr(update_check, 'has_supervisor', lambda: True)
    monkeypatch.setattr(ModUpdateCheck, 'push', lambda self, info: None)
    monkeypatch.setattr(HttpClientBase, 'RETRY_BACKOFF', 0.01, raising=False)
    monkeypatch.setattr(restart_step, 'logger', start_update.StepLogger())
    for cls, name in ((UpdateCheck, 'client'), (ModUpdateCheck, 'job'), (ModUpdateCheck, 'update_check'),
                      (RestartStep, 'update_mods'), (FlowUpdate, 'run'), (LocalProbe, 'presence')):
        monkeypatch.setattr(cls, name, getattr(cls, name))
    mirror_source.install()
    World.restart()
    yield World(root, server, releases)
    World.restart()


@pytest.fixture
def small(world, tmp_path):
    """Mirror酱 has 0.4.40 and hands out the incremental ZIP"""
    world.server.mirror_has('v0.4.40', zip_bytes(tmp_path, incremental(world.old, world.new)))
    world.settings()
    return world


# The ZIP

def test_zip_answers_as_the_update_server(world, tmp_path):
    file = str(tmp_path / 'out' / 'a.zip')
    build_mirror_zip.write_zip(file, world.new.files)
    build_mirror_zip.check(file, world.new.packs)
    first = open(file, 'rb').read()
    build_mirror_zip.write_zip(file, world.new.files)
    assert open(file, 'rb').read() == first
    mirror = MirrorZip(file)
    commit = world.commit['0.4.40']
    assert mirror.release == '0.4.40' and mirror.commit == commit
    assert mirror.reply(f'packrepo/{commit}/update_{"a" * 40}.pack') == (404, b'')
    # What it does not know is not refused, the update server may
    for path, header in ((f'packrepo/{commit}/full.pack', None), (f'packrepo/{commit}/full.pack', 'bytes=1-2'),
                         (f'packrepo/{"a" * 40}/full.pack', 'bytes=0-63'), ('manifest.json', None),
                         (f'packdep/other/{commit}/full.pack', 'bytes=0-63')):
        assert mirror.reply(path, header) is None
    mirror.close()


def test_build_script(world, tmp_path, monkeypatch, capsys):
    # The folder deploy/build_packs.py writes
    site, commit, old = tmp_path / 'site', world.commit['0.4.40'], world.commit['0.4.39']
    for name, data in {
        'manifest.json': json.dumps({'version': commit, 'label': 'v0.4.40'}).encode(),
        'packrepo/latest.pack': world.new.latest, f'packrepo/{commit}/full.pack': world.new.packs['packrepo'],
        f'packrepo/{commit}/update_{old}.pack': world.new.updates[old],
        'packdep/alasio/2.0.7/full.pack': world.new.packs['packdep/alasio'],
    }.items():
        (site / name).parent.mkdir(parents=True, exist_ok=True)
        (site / name).write_bytes(data)
    (tmp_path / 'channel.json').write_text(json.dumps({'line': [{'version': old, 'label': 'v0.4.39'}]}))
    monkeypatch.setattr(sys, 'argv', ['x', '--site', str(site), '--out', str(tmp_path / 'out'),
                                      '--channel', str(tmp_path / 'channel.json')])
    build_mirror_zip.main()
    file = str(tmp_path / 'out' / 'AzurPromiliaCopilot-update-v0.4.40.zip')
    with zipfile.ZipFile(file) as z:
        assert {name: z.read(name) for name in z.namelist()} == world.new.files
    # What it counts is what an incremental ZIP has, without the components
    _, count, size = next(build_mirror_zip.new_since(str(site), world.new.packs, world.new.files))
    changed = {name: data for name, data in incremental(world.old, world.new).items() if name.startswith('packrepo/')}
    assert (count, size) == (len(changed), sum(map(len, changed.values())))
    assert f'new since v0.4.39: {count} files' in capsys.readouterr().out


FOREIGN = ['../evil.txt', '/etc/evil', 'C:\\evil', 'packrepo\\..\\evil', 'packrepo/../evil', 'packrepo/data/../../evil',
           'gui.py', 'packrepo/data/' + 'a' * 39, 'packrepo/data/' + 'A' * 40, '//host/evil',
           'packdep/../evil/index.pack', 'packrepo/data/' + 'a' * 40 + '/', 'evil/', '../']


@pytest.mark.parametrize('name', FOREIGN)
def test_foreign_path(small, tmp_path, name):
    small.server.mirror_has('v0.4.40', zip_bytes(tmp_path, {**small.new.files, name: b'' if name[-1] == '/' else b'x'}))
    before = {str(path) for path in tmp_path.rglob('*')}
    small.server.github_has(small.new)
    mod = small.run(small.start)
    # Nothing of it is used, and nothing is written outside of the install
    assert MIRROR.result[0] == 'content' and MIRROR.package is None
    assert mod.info.state == 'uptodate' and small.version() == '0.4.40' and small.server.github
    assert not [path for path in {str(path) for path in tmp_path.rglob('*')} - before
                if not path.startswith(small.root)]
    assert not os.path.exists(MIRROR.zip_file)


@pytest.mark.parametrize('changes', [
    b'no json', b'[]', b'{"deleted": 5}', b'{"deleted": ["../../x"]}', b'{"added": ["packrepo/latest.pack", "/x"]}',
    b'{"deleted_dir": [".."]}', b'{"modified": [null]}',
])
def test_foreign_changes(tmp_path, world, changes):
    zip_bytes(tmp_path, {**world.new.files, CHANGES: changes})
    with pytest.raises(MirrorZipError):
        MirrorZip(str(tmp_path / 'made.zip'))


def test_damaged_zip(tmp_path, world):
    files, other = dict(world.new.files), world.old.files
    data = next(name for name in files if '/data/' in name)
    # One bit: a fixed byte is the right one now and then, the checksum is another one in every run
    index = bytearray(files['packrepo/index.pack'])
    index[-1] ^= 1
    for wrong in ({name: files[name] for name in files if name != 'packrepo/latest.pack'},
                  {name: files[name] for name in files if name != 'packrepo/index.pack'},
                  {**files, 'packrepo/latest.pack': other['packrepo/latest.pack']},
                  {**files, 'packrepo/latest.pack': b'short'},
                  {**files, 'packrepo/index.pack': bytes(index)},
                  [*files.items(), (data, files[data])]):
        zip_bytes(tmp_path, wrong)
        with pytest.raises(MirrorZipError):
            MirrorZip(str(tmp_path / 'made.zip'))
    (tmp_path / 'made.zip').write_bytes(b'<html>')
    with pytest.raises(MirrorZipError):
        MirrorZip(str(tmp_path / 'made.zip'))


# Installing

def test_incremental_update(small):
    # GitHub answers nothing at all, and is not even asked
    mod = small.run(small.start)
    assert mod.info.state == 'uptodate' and small.version() == '0.4.40'
    assert small.server.github == []
    assert small.server.asked == [{'current_version': 'v0.4.39', 'cdk': CDK, 'channel': 'stable', 'user_agent': 'apc'}]
    # One request for the file, no part of it
    assert small.server.fetched == [(f't={TOKEN}', None)]
    with open(os.path.join(small.root, 'config', 'update.json')) as f:
        assert json.load(f)['newest'] == '0.4.40'


def test_whole_zip_and_moved_url(small, tmp_path):
    small.server.mirror_has('v0.4.40', zip_bytes(tmp_path, small.new.files))
    small.server.mode = 'moved'
    small.run(small.start)
    assert small.version() == '0.4.40' and small.server.github == [] and len(small.server.fetched) == 2


@pytest.mark.parametrize('kind', ['incremental', 'whole', 'almost nothing here'])
def test_many_new_files(small, tmp_path, releases, kind):
    # Alasio takes the whole pack from the server when over 100 files are missing. That one is on GitHub
    new = releases['0.4.41']
    if kind == 'almost nothing here':
        for name in ('gui.py', 'module/a.py', 'module/gone.py'):
            os.remove(os.path.join(small.root, name))
    files = incremental(small.old, new) if kind == 'incremental' else new.files
    small.server.mirror_has('v0.4.41', zip_bytes(tmp_path, files))
    mod = small.run(small.start)
    assert mod.info.state == 'uptodate' and small.version() == '0.4.41' and small.server.github == []


def test_what_counts_as_missing(small, tmp_path, releases):
    def one_large_download(version):
        index = PackDecodeBase(releases[version].packs['packrepo'])
        return LocalProbe(index).presence(small.root).prefer_full_pack()
    assert one_large_download('0.4.41')
    small.run(small.check)
    # The update page asks for what is never in a ZIP. That says nothing about the ZIP
    for path in ('manifest.json', f'packrepo/{MIRROR.package.commit}/history.pack', 'packdep/alasio/2/full.pack'):
        assert MIRROR.reply(f'{small.server.url}/github/{path}') is None and not MIRROR.missed
    # The ZIP of 0.4.40 is here, it is no help for another release
    assert MIRROR.version == 'v0.4.40' and one_large_download('0.4.41')
    small.server.mirror_has('v0.4.41', zip_bytes(tmp_path, incremental(small.old, releases['0.4.41'])))
    MIRROR.drop()
    small.run(small.check)
    assert MIRROR.version == 'v0.4.41' and not one_large_download('0.4.41')
    small.settings('github')
    assert one_large_download('0.4.41')


@pytest.mark.parametrize('source', ['mirror', 'auto'])
def test_already_installed(small, source):
    small.settings(source)
    small.run(small.start)
    small.server.asked.clear()
    small.server.fetched.clear()
    # The next process runs the new version: one question, no download, all files are compared without GitHub
    mod = small.run(small.start)
    assert MIRROR.result == ('uptodate', 'v0.4.40', 0) and mod.info.state == 'uptodate'
    assert len(small.server.asked) == 1 and small.server.fetched == [] and small.server.github == []


def test_mirror_is_behind(small, tmp_path):
    # GitHub had 0.4.40 earlier, Mirror酱 still has the version before
    small.run(small.start)
    small.server.mirror_has('v0.4.39', zip_bytes(tmp_path, small.old.files))
    small.run(small.start)
    assert small.version() == '0.4.40' and len(small.server.fetched) == 1
    # It gave a url for the older version, that may have been one of the downloads of the day. Not a second time
    assert MIRROR.result[0] == 'uptodate' and small.cdks() == [CDK, CDK]
    for flow in (small.start, small.check):
        small.run(flow)
        assert small.cdks()[-1] == '' and MIRROR.result[0] == 'uptodate'


def test_wrong_version_in_the_zip(small, tmp_path):
    small.server.mirror_has('v0.4.41', zip_bytes(tmp_path, small.old.files))
    small.run(small.start)
    assert MIRROR.result[:2] == ('content', 'v0.4.41') and small.version() == '0.4.39'


def test_components_come_from_the_zip(small):
    small.run(small.start)
    mirror, commit = MIRROR, small.commit['0.4.40']
    url = f'{small.server.url}/github/packdep/alasio/{commit}/full.pack'
    assert mirror.reply(url, 'bytes=0-63') == (206, small.new.packs['packdep/alasio'][:64])
    # Not those of a release that does not run: the same version may have other files there
    mirror.version = 'v0.4.41'
    assert mirror.reply(url, 'bytes=0-63') is None


def test_a_component_that_fails_costs_no_download(small):
    # APC itself is new, a component needs GitHub and GitHub is away
    small.run(small.start)
    url = f'{small.server.url}/github/packdep/alasio/{small.commit["0.4.40"]}/full.pack'
    assert MIRROR.reply(url, 'bytes=1-2') is None
    MIRROR.after()
    MIRROR.missed = True
    MIRROR.after()
    small.run(small.start)
    assert 'full' not in MIRROR.state and small.cdks() == [CDK, CDK] and len(small.server.fetched) == 1
    assert small.server.asked[-1]['current_version'] == 'v0.4.40'


def test_github_breaks_off_while_a_zip_is_kept(small, releases):
    # The ZIP of the version that runs has nothing to do with the update from GitHub
    small.run(small.start)
    small.server.reply = refuses(7001)
    small.server.online = {'packrepo/latest.pack': releases['0.4.41'].latest}
    mod = small.run(small.start)
    assert mod.info.state == 'error' and small.server.github and small.version() == '0.4.40'
    assert MIRROR.result[0] == '7001' and 'full' not in MIRROR.state and MIRROR.package is not None


# What a player changed

def edit(world):
    with open(os.path.join(world.root, 'README.md'), 'w') as f:
        f.write('mine\n')


def test_changed_file_comes_from_github(small):
    # README.md is the same in both releases, so the incremental ZIP does not have it
    edit(small)
    small.server.github_has(small.new)
    mod = small.run(small.start)
    assert small.version() == '0.4.40' and mod.info.state == 'uptodate'
    assert small.server.github == [f'packrepo/{small.commit["0.4.40"]}/full.pack']


def test_changed_file_without_github(small, tmp_path):
    edit(small)
    mod = small.run(small.start)
    # Nothing is replaced, and the ZIP is not tried at every start
    assert mod.info.state == 'error' and small.tree()['gui.py'] == 'print(1)\n'
    assert MIRROR.result[0] == 'lacks' and not os.path.exists(MIRROR.zip_file)
    assert '完整的更新包' in MIRROR.message('zh-CN')
    small.server.mirror_has('v0.4.40', zip_bytes(tmp_path, small.new.files))
    small.run(small.start)
    assert small.cdks() == [CDK, ''] and len(small.server.fetched) == 1
    # The click asks for all files
    mod = small.run(small.check)
    assert small.server.asked[-1]['current_version'] == '' and small.server.asked[-1]['cdk'] == CDK
    assert mod.info.state == 'available'
    small.run(small.start, restart=False)
    assert small.version() == '0.4.40' and len(small.server.fetched) == 2


@pytest.mark.parametrize('disk_full', [False, True])
def test_changed_file_and_github_too_slow(small, monkeypatch, disk_full):
    # A start gives up while it waits for the one file. The next start must not wait for it again
    edit(small)
    serve, gate = small.server.serve, threading.Event()

    def slow(handler, url):
        if url.path.startswith('/github/'):
            gate.wait(20)
        serve(handler, url)
    small.server.serve = slow

    async def give_up(step, mod):
        with trio.move_on_after(3) as scope:
            await step.update_mods(['apc'])
        assert scope.cancelled_caught
        gate.set()
    if disk_full:
        write = mirror_source.write_json

        def full(file, data):
            if 'full' in data:
                raise OSError('disk full')
            write(file, data)
        monkeypatch.setattr(mirror_source, 'write_json', full)
    small.run(give_up)
    assert small.version() != '0.4.40' and MIRROR.result[0] == 'lacks' and MIRROR.package is None


@pytest.mark.parametrize('kept', [True, False])
def test_update_that_was_cut_off(small, monkeypatch, kept):
    # The PC went off after the last file and before the index of the updater: the version is new, the index is not
    def off(self):
        raise OSError('power')
    with monkeypatch.context() as patch:
        patch.setattr(JobBase, 'replace_index', off)
        mod = small.run(small.start)
    assert mod.info.state == 'error' and mirror_source.own_version() == 'v0.4.40'
    small.server.asked.clear()
    if not kept:
        MIRROR.package.close()  # A power loss also closes the ZIP. Windows cannot remove an open file
        os.remove(MIRROR.zip_file)
        small.server.github_has(small.new)
    mod = small.run(small.start)
    assert mod.info.state == 'uptodate' and small.version() == '0.4.40'
    assert mirror_source.local_index().current_version == small.commit['0.4.40']
    # Finished with what is here. Without it "up to date" is not believed, the old index would bring back old files
    assert (len(small.server.asked), bool(small.server.github)) == ((0, False) if kept else (1, True))


# Sources

def test_github_alone(small):
    small.settings('github')
    small.server.github_has(small.new)
    small.run(small.check)
    small.run(small.start)
    assert small.version() == '0.4.40' and small.server.asked == []


def test_auto_without_cdk(small):
    small.settings('auto', '')
    small.server.github_has(small.new)
    small.run(small.start)
    assert small.version() == '0.4.40' and small.server.asked == []


def test_auto_without_cdk_and_github(small):
    # A free question tells that there is something, and what a CDK is good for
    small.settings('auto', '')
    mod = small.run(small.check)
    assert mod.info.state == 'error' and small.cdks() == [''] and small.server.fetched == []
    assert MIRROR.result == ('no_cdk', 'v0.4.40', 0) and '填写 Mirror酱 CDK' in MIRROR.message('zh-CN')


def test_mirror_without_cdk(small):
    small.settings('mirror', '')
    small.server.github_has(small.new)
    small.run(small.start)
    assert small.version() == '0.4.40' and small.cdks() == [''] and small.server.fetched == []


def test_auto_believes_github_for_a_click(small, tmp_path):
    # Mirror酱 gets a release some minutes later. A start is content with it, the button is not
    small.settings('auto')
    small.server.mirror_has('v0.4.39', b'')
    small.server.github_has(small.new)
    small.run(small.start)
    assert small.version() == '0.4.39' and small.server.github == []

    async def click(step, mod):
        ASK.set(Ask('update'))
        await step.update_mods(['apc'])
    small.run(click)
    assert small.version() == '0.4.40'


# Failures

def refuses(code, status=403):
    return lambda params: (status, {'code': code, 'msg': f'about {params["cdk"]}', 'data': None})


@pytest.mark.parametrize('code, words', [
    (7001, '已过期'), (7002, '不对'), (7003, '明天再试'), (7004, '类型'), (7005, '联系 Mirror酱 客服'),
    (8001, '暂时没有'), (1, '错误码 1'), (-1, '错误码 -1'), (8004, '错误码 8004'),
])
def test_codes(small, code, words):
    small.server.reply = refuses(code)
    small.server.github_has(small.new)
    mod = small.run(small.start)
    # One question for the whole flow, then GitHub
    assert mod.info.state == 'uptodate' and small.version() == '0.4.40' and small.cdks() == [CDK]
    assert MIRROR.result[2] == code and words in MIRROR.message('zh-CN')
    assert MIRROR.message('zh-CN').endswith('。现在改从 GitHub 更新')


@pytest.mark.parametrize('reply', [
    (200, b'<html>login of the hotel</html>'), (502, b''), (200, b'[]'), (200, b'{"code": 0}'),
    (200, {'code': 0, 'data': {'version_name': 'latest'}}), (200, {'code': 0, 'data': None}),
    (200, b'x' * (mirror_source.MAX_ANSWER + 1)),
])
def test_no_answer(small, reply):
    small.server.reply = lambda params: reply
    small.server.github_has(small.new)
    small.run(small.start)
    # Never "up to date"
    assert MIRROR.result[0] == 'network' and small.version() == '0.4.40'


def test_mirror_cannot_be_reached(small, monkeypatch):
    monkeypatch.setattr(mirror_source, 'API', 'http://127.0.0.1:9/{}')
    small.server.github_has(small.new)
    small.run(small.start)
    assert MIRROR.result[0] == 'network' and small.version() == '0.4.40'


def test_mirror_does_not_answer(small, monkeypatch):
    monkeypatch.setattr(mirror_source, 'ASK_TIMEOUT', 1.5)
    monkeypatch.setattr(update_net, 'READ_WAIT', 1.5)
    small.server.reply = lambda params: small.server.closed.wait(20) and (200, b'{}')
    small.server.github_has(small.new)
    small.run(small.start)
    assert MIRROR.result[0] == 'network' and small.version() == '0.4.40'


def slow_answer(server, times):
    """The first questions with a CDK arrive, and the line breaks before the answer does"""
    reply = server.reply

    def slow(params):
        if params['cdk'] and len([asked for asked in server.asked if asked['cdk']]) <= times:
            server.closed.wait(20)
        return reply(params)
    server.reply = slow


def test_a_cut_question_costs_one_download(small, monkeypatch):
    # The url may have been handed out: no start asks for another one
    monkeypatch.setattr(mirror_source, 'ASK_TIMEOUT', 1.5)
    monkeypatch.setattr(update_net, 'READ_WAIT', 1.5)
    slow_answer(small.server, 1)
    small.run(small.start)
    # The question that is free says at once what it was about
    assert small.cdks() == [CDK, ''] and MIRROR.result[:2] == ('once', 'v0.4.40')
    small.run(small.start)
    assert small.cdks() == [CDK, '', ''] and MIRROR.result[0] == 'once' and small.version() == '0.4.39'
    assert '算一次当日下载次数' in MIRROR.message('zh-CN')
    # The player may
    assert small.run(small.check).info.state == 'available' and small.cdks()[-1] == CDK
    assert MIRROR.result[0] == 'ready' and not MIRROR.state['unsure']


def test_a_cut_question_without_news_costs_nothing(small, monkeypatch, tmp_path):
    monkeypatch.setattr(mirror_source, 'ASK_TIMEOUT', 1.5)
    monkeypatch.setattr(update_net, 'READ_WAIT', 1.5)
    body = small.server.body
    small.server.mirror_has('v0.4.39', b'')
    slow_answer(small.server, 1)
    small.run(small.start)
    assert small.cdks() == [CDK, ''] and MIRROR.result == ('uptodate', 'v0.4.39', 0) and not MIRROR.state['unsure']
    # The next release comes by itself
    small.server.mirror_has('v0.4.40', body)
    small.run(small.start)
    assert small.cdks() == [CDK, '', CDK] and small.version() == '0.4.40'


def test_a_cut_question_and_no_line_at_all(small, monkeypatch):
    # Even the free question gets no answer: it is asked first the next time, after a restart as well
    monkeypatch.setattr(mirror_source, 'ASK_TIMEOUT', 1.5)
    monkeypatch.setattr(update_net, 'READ_WAIT', 1.5)
    reply, small.server.reply = small.server.reply, lambda params: small.server.closed.wait(20) and (200, b'{}')
    small.run(small.start)
    assert small.cdks() == [CDK, ''] and MIRROR.result[0] == 'network' and MIRROR.state['unsure'] == 'v0.4.39'
    small.server.reply = reply
    small.run(small.start)
    assert small.cdks() == [CDK, '', ''] and MIRROR.result[:2] == ('once', 'v0.4.40')
    # A question that never left is asked again as always
    monkeypatch.setattr(mirror_source, 'API', 'http://127.0.0.1:9/{}')
    MIRROR.remember(asked='')
    small.run(small.start)
    assert MIRROR.result[0] == 'network' and not MIRROR.state['unsure']


def test_closed_while_the_question_is_out(small):
    slow_answer(small.server, 1)

    async def close(step, mod):
        # APC is closed, or killed
        mod.check_module.nursery.start_soon(step.update_mods, ['apc'])
        while not small.server.asked:
            await trio.sleep(0.01)
        mod.check_module.nursery.cancel_scope.cancel()
    small.run(close)
    assert small.cdks() == [CDK]
    small.run(small.start)
    assert small.cdks() == [CDK, ''] and MIRROR.result[:2] == ('once', 'v0.4.40')


def test_the_number_cannot_be_saved(small, monkeypatch):
    # Windows, while another process has config/update.json open. The url is good for one request, it is used
    def held(version):
        raise PermissionError(13, 'x')
    monkeypatch.setattr(mirror_source, 'save_newest', held)
    small.run(small.start)
    assert small.version() == '0.4.40' and small.cdks() == [CDK] and MIRROR.state['asked'] == 'v0.4.40'


def test_an_error_of_the_page_does_not_end_the_checks(small):
    small.settings('auto', '')

    async def check(step, mod):
        def told(mod):
            raise RuntimeError
        MIRROR.told = told
        await small.check(step, mod)
        await MIRROR.finished()
    # It would come out of the nursery here
    assert small.run(check).info.state == 'error' and MIRROR.result[:2] == ('no_cdk', 'v0.4.40')


def test_a_copy_without_a_known_version(small):
    # The number says it is the newest, but nobody knows which files are here
    small.settings('auto', '')
    small.server.mirror_has('v0.4.39', b'')
    os.remove(os.path.join(small.root, '.pack', 'index.pack'))
    small.run(small.check)
    assert MIRROR.result[:2] == ('newest', 'v0.4.39') and '已是最新' not in MIRROR.message('zh-CN')


@pytest.mark.parametrize('kind, result', [('sha256', 'checksum'), ('no sha256', 'content'), ('cut', 'broken'),
                                          ('size', 'checksum'), ('no url', 'no_url'), ('not https', 'broken')])
def test_download_fails_once(small, monkeypatch, kind, result):
    body = small.server.body
    if kind == 'sha256':
        small.server.mirror_has('v0.4.40', body, sha256='0' * 64)
    elif kind == 'no sha256':
        small.server.mirror_has('v0.4.40', body, sha256='unknown')
    elif kind == 'cut':
        small.server.mode = 'cut'
    elif kind == 'size':
        reply = small.server.reply

        def shorter(params):
            status, data = reply(params)
            if 'url' in data['data']:
                data['data']['filesize'] = 10
            return status, data
        small.server.reply = shorter
    elif kind == 'no url':
        small.server.reply = lambda params: (200, {'code': 0, 'data': {'version_name': 'v0.4.40'}})
    elif kind == 'not https':
        http = mirror_source.http_client

        def client(timeout, *args):
            # The api is https, the url it returns is not
            monkeypatch.setattr(mirror_source, 'SCHEMES', ('http',) if timeout == mirror_source.ASK_TIMEOUT else
                                ('https',))
            return http(timeout, *args)
        monkeypatch.setattr(mirror_source, 'http_client', client)
    small.run(small.start)
    assert MIRROR.result[:2] == (result, 'v0.4.40') and small.version() == '0.4.39'
    assert os.listdir(mirror_source.folder()) in ([], ['state.json']) if os.path.exists(mirror_source.folder()) \
        else kind == 'no url'
    fetched = len(small.server.fetched)
    assert fetched == (0 if kind in ('no sha256', 'no url', 'not https') else 1)
    if kind == 'no url':
        return
    # The url was one of the downloads of the day: no start asks for another
    for _ in range(2):
        small.run(small.start)
    assert small.cdks() == [CDK, '', ''] and MIRROR.result[0] == 'once'
    assert '算一次当日下载次数' in MIRROR.message('zh-CN')
    # The player may
    monkeypatch.setattr(mirror_source, 'SCHEMES', ('http',))
    small.server.mode = 'ok'
    small.server.mirror_has('v0.4.40', body)
    if kind == 'not https':
        monkeypatch.setattr(mirror_source, 'http_client', http)
    mod = small.run(small.check)
    assert small.cdks()[-1] == CDK and mod.info.state == 'available' and MIRROR.result[0] == 'ready'


@pytest.mark.parametrize('kind', ['no pack', 'too long', 'another file'])
def test_a_file_that_does_not_unpack(small, tmp_path, kind):
    # The ZIP and its checksum are right, a file in it is not. It would stop every update from here on
    files = incremental(small.old, small.new)
    name = data_name('packrepo', 'module/new.py')
    files[name] = {'no pack': bytes(len(files[name])), 'too long': files[name] + b'\0',
                   'another file': files[data_name('packrepo', 'gui.py')]}[kind]
    small.server.mirror_has('v0.4.40', zip_bytes(tmp_path, files))
    small.server.github_has(small.new)
    mod = small.run(small.start)
    assert MIRROR.result[0] == 'content' and MIRROR.package is None
    assert mod.info.state == 'uptodate' and small.version() == '0.4.40' and small.server.github


def test_no_question_if_nothing_can_be_saved(small, monkeypatch):
    # Without the note that a url was handed out, every start would ask for another
    def full(file, data):
        raise OSError('disk full')
    monkeypatch.setattr(mirror_source, 'write_json', full)
    small.server.github_has(small.new)
    small.run(small.start)
    assert small.server.asked == [] and MIRROR.result[0] == 'disk' and small.version() == '0.4.40'


def test_a_newer_version_is_asked_for(small, monkeypatch, releases, tmp_path):
    small.server.mode = 'cut'
    small.run(small.start)
    # 0.4.41 is out: the free question says so, the second one gets it
    small.server.mirror_has('v0.4.41', b'x')
    small.run(small.start)
    assert small.cdks() == [CDK, '', CDK] and MIRROR.state['asked'] == 'v0.4.41'


def test_dripping_download(small, monkeypatch):
    monkeypatch.setattr(mirror_source, 'FETCH_WAIT', 0.5)
    fail_after, limits = trio.fail_after, []

    @contextlib.contextmanager
    def kept(seconds):
        with fail_after(seconds) as scope:
            if seconds == mirror_source.FETCH_LIMIT:
                limits.append(scope)
            yield scope
    monkeypatch.setattr(trio, 'fail_after', kept)
    small.server.mode = 'drip'
    small.server.github_has(small.new)
    done = {}

    async def start(step, mod):
        await step.update_mods(['apc'])
        # GitHub took over while the other one still ran
        done.update(version=small.version(), result=MIRROR.result[0], work=MIRROR.work is not None)
        # The half hour is over
        limits[0].deadline = trio.current_time()
    small.run(start)
    assert done == {'version': '0.4.40', 'result': 'fetching', 'work': True}
    assert MIRROR.result[0] == 'broken' and MIRROR.package is None


def test_a_flow_that_is_given_up_costs_no_download(small, monkeypatch):
    # As a start that may not wait any longer, see module/gui/start_update.py
    gate = threading.Event()
    serve = small.server.serve

    def slow(handler, url):
        if url.path.startswith('/file/'):
            gate.wait(20)
        serve(handler, url)
    small.server.serve = slow

    async def give_up(step, mod):
        with trio.move_on_after(0.5) as scope:
            await step.update_mods(['apc'])
        assert scope.cancelled_caught
        mod.set_state('idle')
        assert small.version() == '0.4.39'
        gate.set()
        await MIRROR.finished()
    mod = small.run(give_up)
    # The page offers it, the next start installs it, and nobody was asked again
    assert mod.info.state == 'available' and mod.info.latest_version == small.commit['0.4.40']
    assert MIRROR.message('zh-CN').startswith('0.4.40 已从 Mirror酱 下载好')
    small.run(small.start)
    assert small.version() == '0.4.40' and len(small.server.asked) == 1 and len(small.server.fetched) == 1
    assert small.server.github == []


def test_kept_zip_damaged_or_old(small, tmp_path):
    small.run(small.check)
    with open(MIRROR.zip_file, 'r+b') as f:
        f.write(b'broken')
    small.run(small.start)
    # Not installed, and not asked for again
    assert small.version() == '0.4.39' and small.cdks() == [CDK, ''] and not os.path.exists(MIRROR.zip_file)
    # Another source brought APC further than the kept ZIP
    small.run(small.check)
    with open(os.path.join(small.root, 'deploy', 'VERSION'), 'w') as f:
        f.write('0.4.41\n')
    World.restart()
    trio.run(MIRROR.open_kept)
    assert MIRROR.package is None and not os.path.exists(MIRROR.zip_file)


# When it is asked

def test_automatic_checks_do_not_ask(small):
    async def loop(step, mod):
        for _ in range(3):
            mod._checked_mono = -1000.
            await mod._run_update_check()
    small.server.github_has(small.new)
    mod = small.run(loop)
    assert mod.info.state == 'available' and small.server.asked == []


def test_one_question_per_flow(small, monkeypatch):
    # The button looks twice, and a daily restart may follow in the same flow
    small.server.reply = refuses(7003)

    async def flow(self):
        for _ in range(3):
            await mod_check.job()
        await step_.update_mods(['apc'])
    small.server.github_has(small.new)
    mod_check = step_ = None

    async def click(step, mod):
        nonlocal mod_check, step_
        mod_check, step_ = mod, step
        token = ASK.set(Ask('update'))
        await flow(None)
        ASK.reset(token)
    small.run(click)
    assert small.cdks() == [CDK] and small.version() == '0.4.40'


def test_check_then_update(small):
    mod = small.run(small.check)
    assert mod.info.state == 'available' and mod.info.latest_version == small.commit['0.4.40']
    small.run(small.start, restart=False)
    assert small.version() == '0.4.40' and len(small.server.asked) == 1 and small.server.github == []


def test_a_test_build_does_not_ask(small):
    with open(os.path.join(small.root, 'deploy', 'VERSION'), 'w') as f:
        f.write('0.4.39+1a2b3c4\n')
    small.run(small.start)
    assert small.server.asked == []


def test_nothing_without_a_rid(monkeypatch, tmp_path):
    monkeypatch.setattr(env, 'PROJECT_ROOT', PathStr(str(tmp_path)))
    assert mirror_source.RID == '' or re.fullmatch(r'[A-Za-z0-9_-]+', mirror_source.RID)
    monkeypatch.setattr(mirror_source, 'RID', '')
    before = UpdateCheck.client, ModUpdateCheck.job, RestartStep.update_mods, FlowUpdate.run
    mirror_source.install()
    assert before == (UpdateCheck.client, ModUpdateCheck.job, RestartStep.update_mods, FlowUpdate.run)
    source = MirrorSource()
    monkeypatch.setattr(mirror_source, 'MIRROR', source)
    source.hint(None)
    assert not source.fresh() and source.work is None and source.message('zh-CN') == ''
    assert mirror_api.view('zh-CN') == {'enabled': False}
    assert os.listdir(tmp_path) == []


# The limits of a start

def test_zip_is_installed_with_the_time_of_an_install(small, monkeypatch):
    entered = []
    monkeypatch.setattr(start_update.UpdateRun, 'current', SimpleNamespace(
        enter=entered.append, replace=lambda job, commit, replace: replace(job, commit), given_up=False))
    from alasio.deploy.pack.job_reset import ResetJob
    for cls, name in ((RestartStep, 'full_update'), (RestartStep, 'update_mod_dep'), (JobBase, 'replace'),
                      (ResetJob, '_validate_file'), (DeployJob, 'alocked'), (DeployJob, '_get_update_pack'),
                      (restart_step, 'logger')):
        monkeypatch.setattr(cls, name, getattr(cls, name))
    if not hasattr(RestartStep.full_update, 'apc_limited'):
        start_update.install()
    small.run(small.start)
    # The comparison of all files takes longer than a start waits for a download
    assert small.version() == '0.4.40' and entered[0] == 'install'


def test_what_the_player_must_do_is_told(monkeypatch):
    source = MirrorSource()
    source.result = ('7001', '', 7001)
    for lang, word in (('zh-CN', '已过期'), ('zh-TW', '已过期'), ('en-US', 'expired'), ('ja-JP', '有効期限'),
                       ('de-DE', 'expired')):
        assert word in source.message(lang)


def test_words():
    for key, texts in RESULTS.items():
        assert set(texts) == {'zh-CN', 'en-US', 'ja-JP'}
        for lang in texts:
            source = MirrorSource()
            source.result = (key, 'v0.4.40', 42)
            text = source.message(lang)
            assert text and '{' not in text and 'v0.4.40' not in text and '。。' not in text and '..' not in text


# Secrets

SCENARIOS = {
    'ok': lambda s: None,
    'refused': lambda s: setattr(s.server, 'reply', refuses(7002)),
    'garbage': lambda s: setattr(s.server, 'reply', lambda params: (200, f'x{params}'.encode())),
    'cut': lambda s: setattr(s.server, 'mode', 'cut'),
    'moved': lambda s: setattr(s.server, 'mode', 'moved'),
    'gone': lambda s: s.server.close(),
    'bad zip': lambda s: s.server.mirror_has('v0.4.40', b'zip'),
}


@pytest.mark.parametrize('scenario', SCENARIOS)
def test_secrets_stay_secret(small, monkeypatch, caplog, capfd, scenario):
    caplog.set_level(logging.DEBUG)
    # With the traceback of Alasio, the values of every frame are in it
    monkeypatch.setattr(restart_step, 'logger', logger)
    SCENARIOS[scenario](small)
    with logger.mock_capture_writer() as capture:
        small.run(small.start)
        small.run(small.check)
    out = capfd.readouterr()
    everything = '\n'.join([*capture.fd.logs, caplog.text, out.out, out.err, MIRROR.message('zh-CN'),
                            repr(MIRROR.settings), repr(vars(MIRROR))])
    assert '[Mirror]' in everything
    for secret in SECRETS:
        assert secret not in everything
    # On the disk only the file for it has the CDK, nothing has the url
    for folder, _, files in os.walk(small.root):
        for name in files:
            with open(os.path.join(folder, name), 'rb') as f:
                data = f.read()
            assert TOKEN.encode() not in data and (CDK.encode() not in data or name == 'update_source.json')


# The page

@pytest.fixture
def page(world):
    app = StarAPI()
    app.add_router('/api/mod/apc', mirror_api.router)
    with TestClient(app, backend='trio') as client:
        yield client


URL = '/api/mod/apc/mirror/settings'


def test_settings_of_the_page(page, world):
    first = page.get(URL).json()
    assert first == {'enabled': True, 'source': 'auto', 'has_cdk': False, 'expires': 0, 'busy': False, 'message': '',
                     'page': 'https://mirrorchyan.com/?source=apc_update_page'}
    with logger.mock_capture_writer() as capture:
        saved = page.post(URL, json={'cdk': f' {CDK}\n'})
    assert saved.json() == {**first, 'has_cdk': True} and CDK not in saved.text and not capture.fd.any_contains(CDK)
    file = os.path.join(world.root, 'config', 'update_source.json')
    assert sys.platform == 'win32' or stat.S_IMODE(os.stat(file).st_mode) == 0o600
    # The source alone leaves the CDK, and the next process has both
    assert page.post(URL, json={'source': 'mirror'}).json()['has_cdk']
    World.restart()
    assert (MIRROR.settings.source, MIRROR.settings.cdk) == ('mirror', CDK)
    MIRROR.result = ('7001', '', 7001)
    assert 'expired' in page.get(URL, params={'lang': 'en-US'}).json()['message']
    # Another CDK is another story
    assert page.post(URL, json={'cdk': ''}).json() == {**first, 'source': 'mirror'}


@pytest.mark.parametrize('body', [b'x', b'[]', b'{"source": "x"}', b'{"cdk": 5}', b'{"cdk": null}', b'{"source": []}',
                                  '{"cdk": "密码"}'.encode(), b'{"cdk": "a b"}', b'{"cdk": "' + b'a' * 201 + b'"}'])
def test_settings_refused(page, world, body):
    assert page.post(URL, content=body).status_code == 400
    assert not os.path.exists(os.path.join(world.root, 'config', 'update_source.json'))


def test_page_without_a_rid(page, monkeypatch):
    monkeypatch.setattr(mirror_source, 'RID', '')
    assert page.get(URL).json() == {'enabled': False}
    assert page.post(URL, json={'cdk': CDK}).status_code == 404
