"""
The emulator APC opens by itself (#85). The consoles are real programs here: a script on Linux, and on the Windows
runner of the CI an .exe compiled from fake_console.cs. No emulator is involved, what the real ones answer is taken
from the documents named in module/device/emulator.py.
"""
import json
import os
import re
import stat
import subprocess
import time
from pathlib import Path
from types import SimpleNamespace

import psutil
import pytest
from alasio.device.search import search as alasio_search
from alasio.device.search.base import EmulatorInstance, EmuStr
from alasio.ext import env

from module.device import connection, emulator
from module.device.config import DeviceConfig
from module.device.connection import Connection
from module.device.device import Device
from module.device.emulator import (
    BOOTING, OPEN, RUNNING, STOPPED, BlueStacks5, Emulator, EmulatorStarter, LDPlayer, Look, MEmuPlayer, MuMuPlayer12,
    NoxPlayer, PlayerUnread, find_emulator, list_emulators, list_programs, shown)
from module.exception import EmulatorNotRunningError, EmulatorStartError, NeedPlayerError, TaskStop
from module.explain import explain

WINDOWS = os.name == 'nt'
FAKE_CONSOLE = r'''#!/usr/bin/env python3
import re, shutil, subprocess, sys, time
from pathlib import Path
exe = Path(sys.argv[0])
line = ' '.join(sys.argv[1:])
key = str(exe) + '.' + re.sub('[^A-Za-z0-9]+', '_', line)
with open(exe.parent / 'calls.txt', 'a') as f:
    f.write(f'{exe.name} {line}\n')
if Path(key + '.out').exists():
    sys.stdout.buffer.write(Path(key + '.out').read_bytes())
    sys.stdout.flush()
if Path(key + '.slow').exists():
    time.sleep(3)
if Path(key + '.do').exists():
    for row in Path(key + '.do').read_text().splitlines():
        shutil.copy(*(exe.parent / name for name in row.split('>')))
if Path(key + '.child').exists():
    subprocess.Popen(['sleep', '20'])
if Path(key + '.stay').exists():
    time.sleep(60)
'''


@pytest.fixture(scope='session')
def fake_exe(tmp_path_factory):
    if not WINDOWS:
        return FAKE_CONSOLE.encode()
    csc = Path(os.environ['WINDIR'], 'Microsoft.NET', 'Framework64', 'v4.0.30319', 'csc.exe')
    out = tmp_path_factory.mktemp('csc') / 'fake.exe'
    subprocess.run([str(csc), '/nologo', f'/out:{out}', str(Path(__file__).with_name('fake_console.cs'))], check=True)
    return out.read_bytes()


class Folder:
    """The folder of an emulator with its programs"""

    def __init__(self, path, fake_exe):
        self.path, self.fake_exe = path, fake_exe
        path.mkdir(parents=True)

    def program(self, name):
        file = self.path / name
        file.write_bytes(self.fake_exe)
        file.chmod(file.stat().st_mode | stat.S_IXUSR)
        return file

    def file(self, exe, args, ext, content=''):
        content = content if isinstance(content, bytes) else content.encode()
        (self.path / f'{exe}.{re.sub("[^A-Za-z0-9]+", "_", args)}.{ext}').write_bytes(content)

    @property
    def calls(self):
        file = self.path / 'calls.txt'
        return file.read_text().splitlines() if file.exists() else []


@pytest.fixture
def folder(tmp_path, fake_exe):
    # As it is on most computers: spaces, and a folder with other letters
    return Folder(tmp_path / 'Program Files' / '模拟器 1', fake_exe)


@pytest.fixture
def windows(monkeypatch):
    if not WINDOWS:
        monkeypatch.setattr(env, 'WINDOWS', True)
        monkeypatch.setattr(emulator, 'NO_WINDOW', 0)
        monkeypatch.setattr(emulator, 'DETACHED', 0)


def wait_for(func, seconds=10):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if func():
            return True
        time.sleep(0.05)
    return False


def fails(key, func, *args, **kwargs):
    with pytest.raises(EmulatorStartError) as e:
        func(*args, **kwargs)
    assert e.value.key == key


class Players:
    """The processes of BlueStacks and MuMu"""

    def __init__(self):
        self.rows, self.killed = {}, []

    def add(self, pid, *answers, name='HD-Player.exe', exe=''):
        """
        Args:
            answers (list[str] | Exception): Its command line at the first look, at the second, and so on
            exe (str): '' if that is not known either
        """
        row = SimpleNamespace(
            pid=pid, info={'name': name}, reads=0, exe=lambda: exe, is_running=lambda: self.rows.get(pid) is row)

        def cmdline():
            row.reads += 1
            answer = answers[min(row.reads, len(answers)) - 1]
            if isinstance(answer, Exception):
                raise answer
            return answer

        row.cmdline = cmdline
        self.rows[pid] = row


@pytest.fixture
def players(monkeypatch):
    players = Players()
    monkeypatch.setattr(emulator, 'READ_PAUSE', 0)
    monkeypatch.setattr(psutil, 'process_iter', lambda attrs: iter(list(players.rows.values())))
    monkeypatch.setattr(subprocess, 'run', lambda cmd, **kwargs: (
        players.killed.append(cmd), SimpleNamespace(returncode=0))[1])
    return players


def mumu_info(**kwargs):
    return json.dumps({
        'adb_host_ip': '127.0.0.1', 'adb_port': 16416, 'error_code': 0, 'headless_pid': 4321, 'index': '1',
        'is_android_started': True, 'is_main': False, 'is_process_started': True, 'name': 'x', 'pid': 1234,
        'player_state': 'start_finished', **kwargs}, indent=2)


MUMU_CLOSED = json.dumps({'error_code': 0, 'index': '1', 'is_android_started': False, 'is_process_started': False})


class TestConsoles:
    """What each console says, and that a command names one instance"""

    @pytest.fixture
    def mumu(self, folder, windows):
        folder.program('MuMuManager.exe')
        return MuMuPlayer12('127.0.0.1:16416', 'MuMuPlayer-12.0-1', folder.path / 'MuMuNxMain.exe')

    @pytest.mark.parametrize('text, look', [
        (mumu_info(), Look(RUNNING, 4321, '127.0.0.1:16416')),
        # Another port, the usual one was taken
        (mumu_info(adb_port=16417), Look(RUNNING, 4321, '127.0.0.1:16417')),
        (mumu_info(is_android_started=False, player_state='starting_rom'), Look(BOOTING, 4321, '127.0.0.1:16416')),
        ('{"index": "1", "is_process_started": true, "is_android_started": false}', Look(BOOTING)),
        (MUMU_CLOSED, Look(STOPPED)),
        # Lines of its log around the answer, the answer for several
        (f'[info] 模拟器\n{MUMU_CLOSED}\n', Look(STOPPED)),
        (f'{{"0": {mumu_info()}, "1": {MUMU_CLOSED}}}', Look(STOPPED)),
    ])
    def test_mumu(self, mumu, folder, text, look):
        folder.file('MuMuManager.exe', 'info -v 1', 'out', text)
        assert mumu.look() == look

    @pytest.mark.parametrize('text', ['', 'unknown command', '{}', '{"error_code": -200}', '[1]', '{"1": 2}'])
    def test_mumu_without_an_answer(self, mumu, folder, text):
        folder.file('MuMuManager.exe', 'info -v 1', 'out', text)
        with pytest.raises(EmulatorStartError) as e:
            mumu.look()
        assert e.value.key == 'emulator_fails'

    def test_mumu_commands(self, mumu, folder):
        mumu.open()
        mumu.close()
        assert folder.calls == ['MuMuManager.exe control -v 1 launch', 'MuMuManager.exe control -v 1 shutdown']

    @pytest.fixture
    def hung(self, mumu, players, monkeypatch):
        """
        Instance 1 whose console hangs: 101 its machine, 102 a console that hangs, 103 its window, 104 the service
        """
        folder = str(mumu.folder).replace('\\', '/')
        self.window = f'{os.path.dirname(folder)}/nx_device/12.0/shell/MuMuNxDevice.exe'
        self.manager = f'{folder}/MuMuManager.exe'
        self.machine = 'C:/Program Files/MuMuVMMVbox/Hypervisor/MuMuVMMHeadless.exe'
        players.add(101, [self.machine, '--comment', 'MuMuPlayer-12.0-1'], name='MuMuVMMHeadless.exe')
        players.add(102, [self.manager, 'info', '-v', '1'], name='MuMuManager.exe')
        players.add(103, [self.window], name='MuMuNxDevice.exe')
        players.add(104, psutil.AccessDenied(104), name='MuMuVMMSVC.exe')
        # Windows of version 5 all instances are opened in, and another program
        players.add(105, [f'{folder}/MuMuNxMain.exe'], name='MuMuNxMain.exe')
        players.add(106, ['python.exe', '-v', '1', 'MuMuPlayer-12.0-1'], name='python.exe')
        mumu.hung = True
        monkeypatch.setattr(emulator, 'list_emulators', lambda path='': list(self.installed))
        # Version 4 and 5 in one folder are one installation, other instances and names are no matter
        beside = os.path.join(os.path.dirname(folder.replace('/', os.sep)), 'shell', 'MuMuPlayer.exe')
        self.installed = [mumu, MuMuPlayer12('', mumu.name, beside),
                          MuMuPlayer12('', 'MuMuPlayer-12.0-0', 'D:/Other/shell/MuMuPlayer.exe')]
        self.other = MuMuPlayer12('', mumu.name, 'D:/Other/shell/MuMuPlayer.exe')

        def killed(force=True):
            players.killed.clear()
            mumu.close(force=force)
            assert all(cmd[0] == 'taskkill' and cmd[3:] == ['/F'] for cmd in players.killed)
            return [int(cmd[2]) for cmd in players.killed]
        return killed

    def test_mumu_that_hangs(self, hung):
        assert hung() == [101, 102, 103, 104]

    @pytest.mark.parametrize('name, answer', [
        ('MuMuVMMHeadless.exe', ['C:/x/MuMuVMMHeadless.exe', '--comment', 'MuMuPlayer-12.0-0']),
        ('MuMuVMMHeadless.exe', ['C:/x/MuMuVMMHeadless.exe', '--comment', 'MuMuPlayer-12.0-11']),
        ('MuMuVMMHeadless.exe', ['C:/x/MuMuVMMHeadless.exe', '--comment', 'x', '--like', 'MuMuPlayer-12.0-1']),
        ('NemuHeadless.exe', ['C:/x/NemuHeadless.exe', '--comment', 'nemu-12.0-x64-default']),
        # Run by an administrator or another user, gone empty: nobody knows whose it is
        ('MuMuVMMHeadless.exe', psutil.AccessDenied(201)), ('MuMuVMMHeadless.exe', OSError(299, 'x')),
        ('MuMuVMMHeadless.exe', []), ('MuMuNxDevice.exe', psutil.AccessDenied(201)),
        ('MuMuManager.exe', psutil.AccessDenied(201)),
        # Opened a moment ago, its machine is not there yet
        ('MuMuPlayer.exe', ['C:/MuMu/shell/MuMuPlayer.exe', '-v', '0']), ('MuMuNxDevice.exe', ['WINDOW']),
        ('MuMuNxDevice.exe', ['WINDOW', '-v', '2']),
        ('MuMuNxDevice.exe', ['WINDOW', '-v', '1']),
        ('MuMuManager.exe', ['MANAGER', 'control', '-v', '2', 'launch']),
        # Another installation
        ('MuMuPlayer.exe', ['D:/MuMu Global/shell/MuMuPlayer.exe', '-v', '1'])])
    def test_mumu_that_hangs_beside_another(self, hung, players, name, answer):
        """Only the machine and the console of this instance. The rest may carry the other one"""
        if isinstance(answer, list):
            answer = [{'WINDOW': self.window, 'MANAGER': self.manager}.get(arg, arg) for arg in answer]
        players.add(201, answer, name=name)
        assert hung() == [101, 102]
        # The machine has ended: nothing more than before
        del players.rows[101]
        assert hung() == [102]

    @pytest.mark.parametrize('cmd', [
        ['MANAGER', 'info', '-v', '2'], ['D:/Other/MuMuManager.exe', 'info', '-v', '1'], ['MuMuManager.exe', '-v', '1'],
        ['MANAGER', 'info', '-v', 'all'], ['MANAGER', 'info', '-v']])
    def test_mumu_consoles_of_others(self, hung, players, cmd):
        players.add(201, [self.manager if arg == 'MANAGER' else arg for arg in cmd], name='MuMuManager.exe')
        assert hung() == [101, 102, 103, 104]

    def test_mumu_without_its_machine(self, hung, players):
        del players.rows[101]
        # Whose window that is, is not known
        assert hung() == [102]
        del players.rows[103]
        assert hung() == [102, 104]

    def test_a_window_with_the_number(self, hung, players):
        """It may show other instances as well: left open beside one"""
        players.add(103, [self.window, '-v', '1'], name='MuMuNxDevice.exe')
        assert hung() == [101, 102, 103, 104]
        players.add(201, [self.machine, '--comment', 'MuMuPlayer-12.0-0'], name='MuMuVMMHeadless.exe')
        assert hung() == [101, 102]

    @pytest.mark.parametrize('both', [False, True])
    def test_another_installation_with_this_name(self, hung, players, mumu, both):
        """Which one a machine belongs to is not known, also if only one runs"""
        if both:
            players.add(201, [self.machine, '--comment', 'MuMuPlayer-12.0-1'], name='MuMuVMMHeadless.exe')
        else:
            self.installed.append(self.other)
        assert hung() == [102]
        with pytest.raises(emulator.ConsoleTimeout):
            mumu.machine_pid()

    def test_a_search_that_fails(self, hung, monkeypatch):
        def fail(path=''):
            raise OSError('registry')
        monkeypatch.setattr(emulator, 'list_emulators', fail)
        assert hung() == [102]

    @pytest.mark.parametrize('allowed', [False, True])
    @pytest.mark.parametrize('opened', [False, True])
    def test_the_machine_of_another_installation(
            self, hung, mumu, players, clock, project, monkeypatch, allowed, opened):
        """Its console hangs, before or after APC opened it, and only the machine of the other one runs"""
        self.installed.append(self.other)
        for pid in (102, 103, 104):
            del players.rows[pid]
        launched = []

        def run(*args, **kwargs):
            if opened and not launched:
                return MUMU_CLOSED
            raise emulator.ConsoleTimeout('MuMuManager.exe info -v 1 does not end')
        monkeypatch.setattr(mumu, 'run', run)
        monkeypatch.setattr(mumu, 'open', lambda: launched.append(1))
        starter = EmulatorStarter(lambda serial: False, config_name='apc')
        starter.is_up()
        with pytest.raises(EmulatorStartError):
            starter.open(mumu, mumu.serial, restart_opened=allowed)
        assert players.killed == [] and len(launched) == opened
        assert starter.opened.last(mumu.serial) is None

    def test_mumu_that_answers_is_not_killed(self, hung, folder, mumu):
        folder.file('MuMuManager.exe', 'info -v 1', 'out', mumu_info())
        assert mumu.look().pid == 4321
        assert hung() == [] and folder.calls[-1] == 'MuMuManager.exe control -v 1 shutdown'
        mumu.hung = True
        assert hung(force=False) == []

    @pytest.fixture
    def warnings(self, monkeypatch):
        lines = []
        monkeypatch.setattr(emulator.logger, 'warning', lambda text: lines.append(str(text)))
        return lines

    @pytest.mark.parametrize('refused', [['101'], ['101', '102', '103', '104']])
    def test_a_machine_that_can_not_be_ended(self, hung, folder, mumu, players, monkeypatch, warnings, refused):
        """What it runs on stays, the log does not say it is closed, and its console is asked once more"""
        tried = []
        monkeypatch.setattr(subprocess, 'run', lambda cmd, **kwargs: (
            tried.append(cmd[2]), SimpleNamespace(returncode=int(cmd[2] in refused)))[1])
        mumu.close(force=True)
        assert tried == ['101', '102']
        assert 'MuMuVMMHeadless.exe 101 not ended: taskkill 1' in warnings[0]
        assert '已强制关闭' not in '\n'.join(warnings)
        assert folder.calls == ['MuMuManager.exe control -v 1 shutdown']

    def test_asked_once_more_it_still_hangs(self, hung, folder, mumu, players, monkeypatch, warnings):
        """That costs the time of one command"""
        monkeypatch.setattr(emulator, 'CONSOLE_TIMEOUT', 0.5)
        folder.file('MuMuManager.exe', 'control -v 1 shutdown', 'slow')
        players.rows.clear()
        since = time.monotonic()
        assert hung() == [] and time.monotonic() - since < 2.5
        assert 'go on without its answer' in warnings[-1]

    def test_what_the_player_reads(self, hung, folder, players, warnings):
        assert hung() == [101, 102, 103, 104] and folder.calls == []
        assert len(warnings) == 1 and warnings[0].endswith('已强制关闭这一个')
        players.add(201, [self.machine, '--comment', 'MuMuPlayer-12.0-0'], name='MuMuVMMHeadless.exe')
        assert hung() == [101, 102]
        assert warnings[1].endswith('已强制关闭这一个，其他开着的模拟器没有动')

    def test_a_console_ended_and_still_listed(self, hung, players):
        """Its command line is gone by then, that is nobody else's"""
        players.add(102, [self.manager, 'info', '-v', '1'], psutil.AccessDenied(102), name='MuMuManager.exe')
        assert hung() == [101, 102, 103, 104]

    @pytest.mark.parametrize('name', ['MuMuPlayer-12.0-0', 'MuMuPlayer-12.0-1'])
    def test_one_opened_meanwhile(self, hung, players, monkeypatch, name):
        """While the machine is ended: what all share stays"""
        run = subprocess.run

        def end(cmd, **kwargs):
            players.add(201, [self.machine, '--comment', name], name='MuMuVMMHeadless.exe')
            return run(cmd, **kwargs)
        monkeypatch.setattr(subprocess, 'run', end)
        assert hung() == [101, 102]

    def test_a_console_without_an_answer(self, mumu, folder, players, monkeypatch):
        monkeypatch.setattr(emulator, 'CONSOLE_TIMEOUT', 0.5)
        folder.file('MuMuManager.exe', 'info -v 1', 'stay')
        assert mumu.look() == Look(OPEN, 0, hung=True) and mumu.hung
        players.add(201, ['x', '--comment', 'MuMuPlayer-12.0-0'], name='MuMuVMMHeadless.exe')
        assert mumu.look() == Look(OPEN, 0, hung=True)
        players.add(101, ['x', '--comment', 'MuMuPlayer-12.0-1'], name='MuMuVMMHeadless.exe')
        assert mumu.look() == Look(OPEN, 101, hung=True)
        players.add(101, psutil.AccessDenied(101), name='MuMuVMMHeadless.exe')
        with pytest.raises(PlayerUnread):
            mumu.look()

    @pytest.fixture
    def ld(self, folder, windows):
        folder.program('ldconsole.exe')
        return LDPlayer('127.0.0.1:5557', 'leidian1', folder.path / 'dnplayer.exe')

    @pytest.mark.parametrize('row, look', [
        ('1,LDPlayer-1,0,0,0,-1,-1,1280,720,240', Look(STOPPED)),
        ('1,LDPlayer-1,1312,2624,0,5012,-1,1280,720,240', Look(BOOTING, 5012)),
        ('1,LDPlayer-1,1312,2624,1,5012,7000,1280,720,240', Look(RUNNING, 7000)),
        # Seven columns in older versions, and names a player gives
        ('1,雷电,一号, 1,1312,2624,1,5012,7000', Look(RUNNING, 7000)),
    ])
    @pytest.mark.parametrize('coding', ['utf-8', 'gbk'])
    def test_ld(self, ld, folder, monkeypatch, row, look, coding):
        monkeypatch.setattr(emulator.locale, 'getpreferredencoding', lambda *args: 'gbk')
        rows = f'0,雷电模拟器,9,9,1,11,12,1280,720,240\r\n{row}\r\n10,LDPlayer-10,9,9,1,11,12,1280,720,240\r\n'
        folder.file('ldconsole.exe', 'list2', 'out', rows.encode(coding))
        assert ld.look() == look

    def test_ld_commands(self, ld, folder):
        ld.open()
        ld.close()
        assert folder.calls == ['ldconsole.exe launch --index 1', 'ldconsole.exe quit --index 1']
        with pytest.raises(EmulatorStartError):
            ld.look()

    def test_an_old_name_of_a_console(self, folder, windows):
        folder.program('dnconsole.exe')
        LDPlayer('127.0.0.1:5555', 'leidian0', folder.path / 'dnplayer.exe').open()
        assert folder.calls == ['dnconsole.exe launch --index 0']

    def test_no_console(self, folder, windows):
        with pytest.raises(EmulatorStartError) as e:
            LDPlayer('127.0.0.1:5555', 'leidian0', folder.path / 'dnplayer.exe').look()
        assert e.value.key == 'emulator_fails'

    @pytest.mark.parametrize('name, row, look', [
        ('MEmu', '0,MEmu,0,0,0', Look(STOPPED)),
        ('MEmu', '0,MEmu,0,0,-1,1024', Look(STOPPED)),
        ('MEmu_1', '1,逍遥, 二号,132442,0,900', Look(BOOTING, 900)),
        ('MEmu_1', '1,MEmu1,132442,1,900,2048', Look(RUNNING, 900)),
    ])
    def test_memu(self, folder, windows, name, row, look):
        folder.program('memuc.exe')
        folder.file('memuc.exe', 'listvms', 'out', f'7,MEmu7,132442,1,1,2048\n{row}\n')
        memu = MEmuPlayer('127.0.0.1:21513', name, folder.path / 'MEmu.exe')
        assert memu.look() == look
        memu.open()
        assert wait_for(lambda: len(folder.calls) == 2)
        memu.close()
        assert wait_for(lambda: len(folder.calls) == 3)
        assert folder.calls[1:] == [f'memuc.exe start -n {name}', f'memuc.exe stop -n {name}']

    @pytest.mark.parametrize('name, row, look', [
        ('nox', 'nox,夜神模拟器,2032678,1704928,3567547，7456', Look(OPEN, 7456)),
        ('Nox_2', 'Nox_2,夜神模拟器2,0,0,0,-1', Look(STOPPED)),
        ('Nox_2', 'Nox_22,夜神模拟器2,1,1,1,55', Look(STOPPED)),
    ])
    def test_nox(self, folder, windows, name, row, look):
        folder.program('NoxConsole.exe')
        folder.program('Nox.exe')
        folder.file('NoxConsole.exe', 'list', 'out', row + '\n')
        nox = NoxPlayer('127.0.0.1:62001', name, folder.path / 'Nox.exe')
        assert nox.look() == look
        nox.open()
        assert wait_for(lambda: len(folder.calls) == 2)
        nox.close()
        assert wait_for(lambda: len(folder.calls) == 3)
        assert folder.calls[1:] == [f'Nox.exe -clone:{name}', f'Nox.exe -clone:{name} -quit']

    def test_nox_without_a_list(self, folder, windows):
        """What the versions say that list only the running ones, when there is none, is not known"""
        folder.program('NoxConsole.exe')
        nox = NoxPlayer('127.0.0.1:62001', 'nox', folder.path / 'Nox.exe')
        assert nox.look() == Look(STOPPED)
        folder.file('NoxConsole.exe', 'list', 'out', 'no instance is running\n')
        assert nox.look() == Look(STOPPED)

    def test_bluestacks(self, folder, windows, players):
        """There is no console, the player itself says in its command line which instance it is"""
        path = str(folder.path / 'HD-Player.exe')
        other = str(folder.path.parent / 'BlueStacks_cn' / 'HD-Player.exe')
        players.add(1, ['python.exe', '--instance', 'Pie64'], name='python.exe')
        players.add(2, [path, '--instance', 'Pie64_1'])
        players.add(3, [path])
        players.add(4, [path, '--instance'])
        players.add(5, [other, '--instance', 'Pie64'])
        players.add(7, psutil.NoSuchProcess(7))
        players.add(9, [], name=None)
        blue = BlueStacks5('127.0.0.1:5555', 'Pie64', path)
        assert blue.look() == Look(STOPPED)
        blue.close()
        players.add(6, [path.replace('/', '\\'), '--instance', '"Pie64"', '--hidden'])
        assert blue.look() == Look(OPEN, 6)
        blue.close()
        blue.close(force=True)
        assert players.killed == [['taskkill', '/PID', '6'], ['taskkill', '/PID', '6', '/F']]
        del players.rows[6]
        assert blue.look() == Look(STOPPED)
        blue.close()
        assert len(players.killed) == 2

    @pytest.mark.parametrize('nothing', [psutil.AccessDenied(6), OSError(299, 'ReadProcessMemory'), []])
    def test_a_bluestacks_that_can_not_be_read(self, folder, windows, players, nothing):
        """That is not one that is closed"""
        path = str(folder.path / 'HD-Player.exe')
        mine = [path, '--instance', 'Pie64']
        players.add(2, [path, '--instance', 'Pie64_1'])
        players.add(6, nothing, mine)
        assert BlueStacks5('', 'Pie64', path).look() == Look(OPEN, 6)
        # Another one is not taken for it
        players.add(6, nothing, [path, '--instance', 'Pie64_2'])
        assert BlueStacks5('', 'Pie64', path).look() == Look(STOPPED)
        # Known once, it is not read again
        blue = BlueStacks5('', 'Pie64', path)
        players.add(6, mine, nothing)
        assert [blue.look() for _ in range(3)] == [Look(OPEN, 6)] * 3
        blue.close()
        assert players.killed == [['taskkill', '/PID', '6']]
        # Never to be read: it is asked a few times, and not closed
        blue = BlueStacks5('', 'Pie64', path)
        players.add(6, nothing)
        fails('emulator_admin', blue.look)
        assert players.rows[6].reads == emulator.READS
        blue.close(force=True)
        assert len(players.killed) == 1
        # The one it is looked for is there
        players.add(8, mine)
        assert blue.look() == Look(OPEN, 8)
        # Of another BlueStacks, its file tells
        other = folder.path.parent / 'BlueStacks_cn'
        other.mkdir()
        del players.rows[8]
        players.add(6, nothing, exe=str(other / 'HD-Player.exe'))
        assert blue.look() == Look(STOPPED)
        players.add(6, nothing, exe=path)
        fails('emulator_admin', blue.look)

    @pytest.mark.skipif(not WINDOWS, reason='real processes with the command line of Windows')
    def test_bluestacks_processes(self, folder):
        """One of two running players is closed"""
        folder.program('HD-Player.exe')
        players = [BlueStacks5('127.0.0.1:5555', name, folder.path / 'HD-Player.exe') for name in ('Pie64', 'Pie64_1')]
        try:
            for player in players:
                folder.file('HD-Player.exe', f'--instance {player.name}', 'stay')
                player.open()
            assert wait_for(lambda: all(player.look().state == OPEN for player in players))
            looks = [player.look() for player in players]
            other = folder.path.parent / 'BlueStacks_cn'
            other.mkdir()
            process = psutil.Process(looks[0].pid)
            assert not players[1].is_elsewhere(process)
            assert BlueStacks5('', 'Pie64', other / 'HD-Player.exe').is_elsewhere(process)
            players[1].close(force=True)
            assert wait_for(lambda: players[1].look().state == STOPPED)
            assert players[0].look() == looks[0]
            # Also for one that has to read them
            assert [BlueStacks5('', player.name, player.path).look() for player in players] == [looks[0], Look(STOPPED)]
        finally:
            players[0].close(force=True)
            players[1].close(force=True)

    def test_the_emulator_a_console_opened_holds_its_output(self, ld, folder):
        """With a pipe the command would end with the emulator"""
        folder.file('ldconsole.exe', 'launch --index 1', 'child')
        start = time.monotonic()
        ld.open()
        assert time.monotonic() - start < 10

    def test_a_console_that_hangs(self, ld, folder, monkeypatch):
        monkeypatch.setattr(emulator, 'CONSOLE_TIMEOUT', 1)
        folder.file('ldconsole.exe', 'list2', 'stay')
        with pytest.raises(EmulatorStartError) as e:
            ld.look()
        assert e.value.key == 'emulator_fails'

    def test_a_command_that_takes_long(self, ld, folder, monkeypatch):
        """Whether the emulator comes up is seen later, the console may finish what it does"""
        monkeypatch.setattr(emulator, 'CONSOLE_TIMEOUT', 1)
        folder.file('ldconsole.exe', 'launch --index 1', 'slow')
        folder.file('ldconsole.exe', 'launch --index 1', 'do', 'calls.txt>done.txt\n')
        ld.open()
        done = folder.path / 'done.txt'
        assert not done.exists()
        assert wait_for(done.exists)
        assert folder.calls == ['ldconsole.exe launch --index 1']

    def test_a_shutdown_that_comes_late(self, ld, folder, monkeypatch, project):
        """The console hangs over it and goes on after APC opened the emulator again: that would close the new one"""
        monkeypatch.setattr(emulator, 'CONSOLE_TIMEOUT', 0.5)
        folder.file('ldconsole.exe', 'quit --index 1', 'stay')
        ld.close()
        console, = ld.late
        assert console.poll() is None, 'it is not ended before the emulator is opened'
        opened = []
        monkeypatch.setattr(emulator, 'serial_in_files', lambda e: '')
        monkeypatch.setattr(ld, 'look', lambda: Look(RUNNING if opened else STOPPED))
        monkeypatch.setattr(ld, 'open', lambda: opened.append(console.wait(timeout=20)))
        starter = EmulatorStarter(lambda serial: bool(opened), config_name='apc')
        assert starter.open(ld, ld.serial) == ld.serial
        assert len(opened) == 1 and ld.late == []

    @pytest.mark.parametrize('winerror, key', [(740, 'emulator_admin'), (5, 'emulator_fails')])
    def test_administrator(self, ld, monkeypatch, winerror, key):
        def refuse(*args, **kwargs):
            error = OSError('refused')
            error.winerror = winerror
            raise error

        monkeypatch.setattr(subprocess, 'Popen', refuse)
        for func in (ld.look, lambda: ld.spawn('dnplayer.exe')):
            with pytest.raises(EmulatorStartError) as e:
                func()
            assert e.value.key == key


def instance(serial, name, path):
    return EmulatorInstance(serial=f'127.0.0.1:{serial}', name=name, path=EmuStr.new(path))


MUMU = 'C:/Program Files/Netease/MuMu/nx_main/MuMuNxMain.exe'
MUMU0, MUMU1 = instance(16384, 'MuMuPlayer-12.0-0', MUMU), instance(16416, 'MuMuPlayer-12.0-1', MUMU)
LD0, LD1 = (instance(5555 + 2 * i, f'leidian{i}', 'D:/LDPlayer9/dnplayer.exe') for i in (0, 1))
BLUE = instance(5555, 'Pie64', 'C:/Program Files/BlueStacks_nxt/HD-Player.exe')
BLUE4 = instance(5555, 'Android', 'C:/Program Files/BlueStacks/Bluestacks.exe')
OLD = instance(7555, '', 'E:/MuMu/emulator/nemu/EmulatorShell/NemuPlayer.exe')


class TestFind:
    @pytest.fixture(autouse=True)
    def computer(self, windows, monkeypatch):
        self.found = []
        monkeypatch.setattr(emulator, 'installed', lambda path='': self.found)

    def find(self, *args, **kwargs):
        found = find_emulator(*args, **kwargs)
        return found and found.name

    def test_the_one_with_the_address(self):
        self.found = [MUMU0, MUMU1, LD0, OLD]
        assert self.find('127.0.0.1:16416') == 'MuMuPlayer-12.0-1'
        assert self.find('localhost:5555') == 'leidian0'
        # Nothing fits, and one APC can not open
        assert self.find('127.0.0.1:62001') is None
        assert self.find('127.0.0.1:7555') is None

    def test_the_only_one(self):
        self.found = [MUMU0, instance(1, 'MuMuPlayer-12.0-base', MUMU)]
        assert self.find('auto') == 'MuMuPlayer-12.0-0'

    # Also one that APC can not open: it may be the one in use
    @pytest.mark.parametrize('serial, found', [
        ('auto', [MUMU0, MUMU1]), ('127.0.0.1:5555', [LD0, BLUE, LD1]),
        ('auto', [MUMU0, OLD]), ('127.0.0.1:5555', [LD0, BLUE4, MUMU0])])
    def test_several_fit(self, serial, found):
        self.found = found
        with pytest.raises(EmulatorStartError) as e:
            self.find(serial)
        assert e.value.key == 'several_emulators'
        assert found[0].name in str(e.value) and found[1].name in str(e.value)

    def test_the_player_chooses(self):
        self.found = [MUMU0, MUMU1, LD0, LD1, BLUE]
        assert self.find('127.0.0.1:5555', kind='BlueStacks5') == 'Pie64'
        assert self.find('127.0.0.1:5555', kind='LDPlayer9') == 'leidian0'
        assert self.find('auto', kind='BlueStacks5') == 'Pie64'
        assert self.find('auto', name='mumuplayer-12.0-1') == 'MuMuPlayer-12.0-1'
        assert self.find('auto', kind='MuMuPlayer12', name=' 1 ') == 'MuMuPlayer-12.0-1'
        # The number is no name, and there are two of it
        with pytest.raises(EmulatorStartError):
            self.find('auto', name='1')
        assert self.find('127.0.0.1:5557', name='1') == 'leidian1'
        self.found.append(BLUE4)
        assert self.find('127.0.0.1:5555', kind='LDPlayer9') == 'leidian0'
        # Its port has moved since the address was saved
        assert self.find('127.0.0.1:59999', name='Pie64') == 'Pie64'
        assert self.find('auto', name='Pie6') is None

    def test_one_instance_of_two_programs(self):
        self.found = [BLUE, instance(5555, 'Pie64', 'C:/Program Files/BlueStacks_nxt/Bluestacks.exe')]
        assert self.find('auto') == 'Pie64'

    def test_two_versions_of_one_emulator(self, tmp_path):
        """An update may leave the program of the version before. The one with a console is used"""
        root = tmp_path / 'MuMuPlayer-12.0'
        programs = [root / 'shell' / 'MuMuPlayer.exe', root / 'nx_main' / 'MuMuNxMain.exe']
        for program in programs:
            program.parent.mkdir(parents=True)
        self.found = [instance(16384, 'MuMuPlayer-12.0-0', str(program)) for program in programs]
        assert Path(find_emulator('auto').path) == programs[1]
        (root / 'shell' / 'MuMuManager.exe').touch()
        assert Path(find_emulator('auto').path) == programs[0]
        (root / 'nx_main' / 'MuMuManager.exe').touch()
        assert Path(find_emulator('auto').path) == programs[1]

    def test_the_one_opened_for_the_address_before(self):
        """Its port has moved in its files too, and the player says nothing about it"""
        self.found = [MUMU1, LD0]
        key = find_emulator('127.0.0.1:16416').key
        assert self.find('127.0.0.1:16384', last=key) == MUMU1.name
        assert self.find('127.0.0.1:5555', last=key) == LD0.name
        assert self.find('127.0.0.1:16384', last=('MuMuPlayer12', 'other', 'c:/')) is None

    def test_not_this_computer(self, monkeypatch):
        monkeypatch.setattr(emulator, 'installed', None)
        assert self.find('192.168.1.5:5555', name='0') is None
        monkeypatch.setattr(env, 'WINDOWS', False)
        assert self.find('auto') is None

    def test_numbers(self):
        for name, number in (('nox', 0), ('Nox_1', 1), ('MEmu', 0), ('MEmu_3', 3)):
            cls = NoxPlayer if 'ox' in name else MEmuPlayer
            assert cls('', name, 'x').index == number


def test_folder_of_the_player(folder, tmp_path):
    main = folder.path / 'nx_main'
    main.mkdir()
    exe = main / 'MuMuNxMain.exe'
    exe.touch()
    for text in (folder.path, main, exe, main / 'MuMuManager.exe', f' "{folder.path}" '):
        assert [Path(file) for file in list_programs(str(text))] == [exe]
    # The folder of the vendor, with two of its emulators
    vendor = tmp_path / 'leidian'
    programs = [vendor / name / 'dnplayer.exe' for name in ('LDPlayer4', 'LDPlayer9')]
    for program in programs:
        program.parent.mkdir(parents=True)
        program.touch()
    assert [Path(file) for file in list_programs(str(vendor))] == programs
    assert list_programs(str(tmp_path / 'config')) == list_programs(str(tmp_path / 'nothing')) == []


def test_no_name_of_the_user_in_the_log(monkeypatch):
    monkeypatch.setattr(os.path, 'expanduser', lambda path: 'C:\\Users\\Somebody')
    assert shown('c:/users/somebody/LDPlayer9') == '~/LDPlayer9'
    assert shown('C:/Users/Somebody2/LDPlayer9') == 'C:/Users/Somebody2/LDPlayer9'
    assert 'Somebody' not in str(LDPlayer('127.0.0.1:5555', 'leidian0', 'C:\\Users\\Somebody\\LD\\dnplayer.exe'))


@pytest.mark.skipif(not WINDOWS, reason='the search of Alasio needs the registry')
class TestSearch:
    """The search of Alasio, with patch 0032"""

    @pytest.mark.parametrize('record', [True, False])
    def test_the_default_instance_of_mumu(self, folder, record):
        (folder.path / 'nx_main').mkdir()
        (folder.path / 'nx_main' / 'MuMuNxMain.exe').touch()
        for name in ('MuMuPlayer-12.0-0', 'MuMuPlayer-12.0-base'):
            vm = folder.path / 'vms' / name
            vm.mkdir(parents=True)
            (vm / f'{name}.nemu').write_text(
                '<Forwarding name="ADB_PORT" proto="1" hostip="127.0.0.1" hostport="16384" guestport="5555"/>'
                if record else '<VirtualBox></VirtualBox>')
        found, = list_emulators(str(folder.path))
        assert (found.TYPE, found.name, found.serial, found.index) == (
            'MuMuPlayer12', 'MuMuPlayer-12.0-0', '127.0.0.1:16384', 0)

    def test_the_whole_computer(self):
        assert isinstance(list_emulators(), list)


class FakeEmulator(Emulator):
    """An emulator that takes its time"""
    TYPE = 'LDPlayer9'

    def __init__(self, clock, state=STOPPED, boot=40, pid=0):
        super().__init__('127.0.0.1:5555', 'leidian0', 'D:/LDPlayer9/dnplayer.exe')
        self.clock, self.boot, self.pid = clock, boot, pid
        self.calls = []
        # Seconds after its start: when Android is up, when ADB answers. None: never
        self.adb = 0
        self.started = None if state == STOPPED else clock.now - 1000
        self.stuck = False
        self.moves_to = ''
        # Its console does not know about Android
        self.only_open = False

    def look(self):
        if self.started is None:
            return Look(STOPPED)
        if self.only_open:
            return Look(OPEN, self.pid)
        up = self.boot is not None and self.clock.now - self.started >= self.boot
        return Look(RUNNING if up else BOOTING, self.pid, self.moves_to)

    def open(self):
        self.calls.append('open')
        self.started, self.stuck = self.clock.now, False

    def close(self, force=False):
        self.calls.append('force' if force else 'close')
        self.started = None

    def answers(self, serial):
        return self.adb is not None and not self.stuck and serial == (self.moves_to or self.serial) \
            and None not in (self.started, self.boot) and self.clock.now - self.started >= self.boot + self.adb


@pytest.fixture
def clock(monkeypatch):
    clock = SimpleNamespace(now=5000., stop_at=None)

    def pause(seconds):
        clock.now += seconds
        if clock.stop_at is not None and clock.now >= clock.stop_at:
            raise TaskStop

    monkeypatch.setattr(emulator, 'time', SimpleNamespace(
        monotonic=lambda: clock.now, time=lambda: clock.now, sleep=pause))
    # Of the processes: old ones, or as a test says
    clock.created = {}
    monkeypatch.setattr(emulator, 'created', lambda pid: clock.created.get(pid, 100.) if pid else 0.)
    monkeypatch.setattr(EmulatorStarter, 'pause', staticmethod(pause))
    # Its files, only an installed one has some
    monkeypatch.setattr(emulator, 'serial_in_files', lambda e: '')
    return clock


@pytest.fixture
def project(tmp_path, monkeypatch):
    (tmp_path / 'config').mkdir()
    monkeypatch.setattr(env, 'PROJECT_ROOT', str(tmp_path))
    return tmp_path


class TestStarter:
    @pytest.fixture(autouse=True)
    def config(self, project):
        self.config = 'apc'

    def starter(self, fake):
        return EmulatorStarter(fake.answers, config_name=self.config)

    def test_a_closed_one_is_opened(self, clock):
        fake = FakeEmulator(clock)
        assert self.starter(fake).open(fake, '127.0.0.1:5555') == '127.0.0.1:5555'
        assert fake.calls == ['open'] and 40 <= clock.now - 5000 < 50

    def test_a_bluestacks_that_can_not_be_read(self, clock, players, monkeypatch):
        """Nothing is opened, closed or counted, it may be the one that is open"""
        opened = []
        monkeypatch.setattr(BlueStacks5, 'open', opened.append)
        path = 'C:/Program Files/BlueStacks_nxt/HD-Player.exe'
        mine, refused = [path, '--instance', 'Pie64'], psutil.AccessDenied(6)
        for answers in ((refused,), (refused, mine)):
            players.add(6, *answers)
            # The player opened it a moment ago
            blue, up_at = BlueStacks5('127.0.0.1:5555', 'Pie64', path), clock.now + 60
            starter = EmulatorStarter(lambda serial: clock.now > up_at, config_name=self.config)
            assert starter.open(blue) == '127.0.0.1:5555'
            assert opened == players.killed == [] and starter.starts == 0
        # Nothing answers, and still nobody knows which one it is
        players.add(6, refused)
        blue, start = BlueStacks5('127.0.0.1:5555', 'Pie64', path), clock.now
        starter = EmulatorStarter(lambda serial: False, config_name=self.config)
        fails('emulator_admin', starter.open, blue, minutes=5, restart_opened=True)
        assert clock.now - start >= 300
        assert opened == players.killed == [] and starter.starts == 0

    def test_its_port_moved(self, clock):
        fake = FakeEmulator(clock)
        fake.moves_to = '127.0.0.1:58526'
        assert self.starter(fake).open(fake, '127.0.0.1:5555') == '127.0.0.1:58526'

    def test_one_that_boots_is_waited_for(self, clock):
        fake = FakeEmulator(clock, state=BOOTING, boot=1100)
        assert self.starter(fake).open(fake)
        assert fake.calls == [] and clock.now < 5110

    @pytest.mark.parametrize('allowed', [False, True])
    @pytest.mark.parametrize('only_open', [False, True])
    def test_one_the_player_restarts(self, clock, allowed, only_open):
        """It worked a minute ago and boots now, that is no hanging one"""
        fake = FakeEmulator(clock, state=BOOTING, boot=1200, pid=7)
        fake.only_open, clock.created[7] = only_open, clock.now - 20
        starter = self.starter(fake)
        starter.is_up()
        assert starter.open(fake, restart_opened=allowed)
        assert fake.calls == [] and 200 <= clock.now - 5000 < 210

    @pytest.mark.parametrize('only_open', [False, True])
    def test_a_moment_without_adb(self, clock, only_open):
        fake = FakeEmulator(clock, pid=7)
        assert self.starter(fake).open(fake)
        fake.calls.clear()
        fake.only_open = only_open
        since = clock.now
        starter = EmulatorStarter(lambda serial: clock.now - since > 40 and fake.answers(serial), config_name='apc')
        starter.is_up()
        assert starter.open(fake)
        assert fake.calls == []
        # A minute is no moment. How long it is open tells whether it may be booting
        fake.stuck, since = True, clock.now
        assert starter.open(fake)
        assert fake.calls == ['close', 'open'] and clock.now - since < 120

    def test_the_player_is_faster(self, clock):
        """While APC still waits for the one it opened, he opens it anew"""
        fake = FakeEmulator(clock, pid=7)
        starter = self.starter(fake)
        assert starter.open(fake)
        starter.is_up()
        fake.stuck, fake.calls, since = True, [], clock.now
        look = fake.look
        fake.look = lambda: (setattr(fake, 'pid', 8 if clock.now - since > 30 else 7), look())[1]
        fails('emulator_hung', starter.open, fake)
        assert fake.calls == []

    def test_the_keys_come_late(self, clock):
        """Android refuses the key while it boots"""
        fake = FakeEmulator(clock, pid=7)

        def answers(serial):
            if fake.look().state == BOOTING or fake.stuck:
                raise NeedPlayerError('adb_rejected')
            return fake.answers(serial)

        starter = EmulatorStarter(answers, config_name='apc')
        assert starter.open(fake)
        # Or for good, then only the player can help. It is still the one APC opened
        for state, calls in ((RUNNING, []), (STOPPED, ['open'])):
            fake = FakeEmulator(clock, state=state, pid=8)
            open_it = fake.open
            fake.open = lambda: (open_it(), setattr(fake, 'stuck', True))  # noqa: B023
            fake.stuck = True
            with pytest.raises(NeedPlayerError) as e:
                EmulatorStarter(answers, config_name='apc').open(fake)
            assert e.value.key == 'adb_rejected' and fake.calls == calls
        assert starter.opened.find(fake, fake.look())

    def test_which_address_it_was_opened_for(self, clock):
        fake = FakeEmulator(clock, pid=7)
        fake.moves_to = '127.0.0.1:58526'
        starter = self.starter(fake)
        assert starter.opened.last('127.0.0.1:5555') is None
        starter.open(fake, '127.0.0.1:5555')
        opened = self.starter(fake).opened
        assert opened.last('127.0.0.1:5555') == opened.last('127.0.0.1:58526') == fake.key
        assert opened.last('127.0.0.1:16384') is None

    def test_without_adb_nothing_is_closed(self, clock):
        for state, calls in ((RUNNING, []), (STOPPED, ['open'])):
            fake = FakeEmulator(clock, state=state)
            fake.adb = None
            start = clock.now
            fails('emulator_no_adb', self.starter(fake).open, fake, restart_opened=True)
            assert fake.calls == calls
            # Android is up, more waiting would not turn it on
            assert clock.now - start < 120

    @pytest.mark.parametrize('allowed', [False, True])
    def test_one_the_player_opened(self, clock, allowed):
        fake = FakeEmulator(clock, state=RUNNING, pid=os.getpid())
        fake.stuck = True
        starter = self.starter(fake)
        starter.is_up()
        if allowed:
            assert starter.open(fake, restart_opened=True)
            assert fake.calls == ['close', 'open']
        else:
            fails('emulator_hung', starter.open, fake)
            assert fake.calls == []

    def test_one_apc_opened(self, clock):
        """Also after APC itself was restarted, and not if the player opened it anew"""
        fake = FakeEmulator(clock, pid=os.getpid())
        assert self.starter(fake).open(fake)
        fake.stuck, fake.calls = True, []
        assert self.starter(fake).open(fake)
        assert fake.calls == ['close', 'open']
        fake.stuck, fake.calls = True, []
        fake.pid = os.getppid()
        starter = self.starter(fake)
        starter.is_up()
        fails('emulator_hung', starter.open, fake)
        # Another config knows nothing about it
        fake.pid, self.config = os.getpid(), 'other'
        starter = self.starter(fake)
        starter.is_up()
        fails('emulator_hung', starter.open, fake)
        assert fake.calls == []

    @pytest.mark.parametrize('boot', [None, 100000])
    def test_one_that_never_comes_up(self, clock, boot):
        fake = FakeEmulator(clock, boot=boot)
        starter = self.starter(fake)
        fails('emulator_fails', starter.open, fake, minutes=2)
        assert fake.calls == ['open', 'close', 'open', 'close', 'open']
        assert clock.now - 5000 < 3 * 140
        # The next tries of the scheduler do not open it again
        fake.started = None
        for _ in range(3):
            clock.now += 1200
            fails('emulator_fails', starter.open, fake)
        assert fake.calls.count('open') == 3
        # The player got it running. Half an hour later it is another outage
        fake.boot = 40
        starter.is_up()
        clock.now += 600
        fails('emulator_fails', starter.open, fake)
        starter.is_up()
        clock.now += 1900
        starter.is_up()
        assert starter.open(fake)
        assert fake.calls.count('open') == 4

    def test_one_that_does_not_open_at_all(self, clock):
        fake = FakeEmulator(clock)
        fake.open = lambda: fake.calls.append('open')
        fails('emulator_fails', self.starter(fake).open, fake, minutes=30)
        assert fake.calls == ['open'] * 3 and clock.now - 5000 < 3 * 130

    def test_a_console_that_goes_silent(self, clock):
        """ADB decides"""
        fake = FakeEmulator(clock)
        look, open_it = fake.look, fake.open

        def silent():
            raise EmulatorStartError('emulator_fails', 'no answer')

        def go():
            open_it()
            fake.look = silent

        fake.open = go
        answers = lambda serial: look().state == RUNNING  # noqa: E731
        starter = EmulatorStarter(answers)
        assert starter.open(fake)
        assert fake.calls == ['open']
        # The same while it is closed
        starter.is_up()
        fake.look, starter.answers = look, lambda serial: False
        close = fake.close
        fake.close = lambda force=False: (close(force), setattr(fake, 'look', silent))
        fails('emulator_hung', starter.open, fake, restart_opened=True)
        assert fake.calls == ['open', 'close', 'force']

    def test_one_that_can_not_be_closed(self, clock):
        fake = FakeEmulator(clock, state=RUNNING)
        fake.stuck = True
        fake.close = lambda force=False: fake.calls.append('force' if force else 'close')
        starter = self.starter(fake)
        starter.is_up()
        fails('emulator_hung', starter.open, fake, restart_opened=True)
        assert fake.calls == ['close', 'force']

    @pytest.fixture
    def hanging(self, clock):
        """An emulator whose console hangs until it is closed by force, and that does not answer"""
        fake = FakeEmulator(clock, pid=7)
        look, close = fake.look, fake.close

        def end(force=False):
            close(force)
            fake.hung = fake.hung and not force
        fake.look = lambda: Look(OPEN, fake.pid if fake.started else 0, hung=True) if fake.hung else look()
        fake.close, fake.hung = end, False
        return fake

    def hang(self, fake):
        fake.stuck, fake.hung, fake.calls = True, True, []

    def test_a_console_that_hangs(self, clock, hanging):
        """The one APC opened is closed by force, also after APC itself was restarted"""
        assert self.starter(hanging).open(hanging, '127.0.0.1:5555')
        self.hang(hanging)
        since = clock.now
        assert self.starter(hanging).open(hanging, '127.0.0.1:5555') == '127.0.0.1:5555'
        assert hanging.calls == ['force', 'open'] and clock.now - since < 120

    def test_a_console_that_hangs_on_the_one_of_the_player(self, clock, hanging):
        """He closed the one of APC and opened it anew for the same address: another process, not to be closed"""
        assert self.starter(hanging).open(hanging, '127.0.0.1:5555')
        self.hang(hanging)
        hanging.pid = 8
        fails('emulator_hung', self.starter(hanging).open, hanging, '127.0.0.1:5555')
        assert hanging.calls == []
        assert self.starter(hanging).open(hanging, '127.0.0.1:5555', restart_opened=True)
        assert hanging.calls == ['force', 'open']

    def test_a_slow_computer_is_no_hanging_one(self, clock, hanging):
        """Opened a moment ago, the console too slow to answer: it has all the minutes to boot"""
        assert self.starter(hanging).open(hanging)
        clock.created[7] = hanging.started = clock.now
        hanging.boot, hanging.hung, hanging.calls = 200, True, []
        starter = self.starter(hanging)
        starter.is_up()
        assert starter.open(hanging, restart_opened=True)
        assert hanging.calls == []

    def test_a_console_that_answers_again(self, clock, hanging):
        """It hung at the first look only: closed like any other"""
        assert self.starter(hanging).open(hanging)
        self.hang(hanging)
        since, look = clock.now, hanging.look
        hanging.look = lambda: (setattr(hanging, 'hung', clock.now - since < 30), look())[1]
        assert self.starter(hanging).open(hanging)
        assert hanging.calls == ['close', 'open']

    def test_a_console_that_hangs_without_a_machine(self, clock, hanging):
        """Nothing to close: it is opened, and what APC opened in vain is ended"""
        hanging.hung = True
        assert self.starter(hanging).open(hanging)
        assert hanging.calls == ['open']
        hanging.started, hanging.boot = None, None
        hanging.calls.clear()
        fails('emulator_fails', self.starter(hanging).open, hanging, minutes=2)
        assert hanging.calls == ['open', 'force', 'open', 'close', 'open']

    @pytest.mark.parametrize('both', [False, True])
    def test_a_slow_console_and_no_adb(self, clock, hanging, both):
        """ADB never answered: it may only be off, unless the console hangs all the time"""
        hanging.started, hanging.adb = clock.now - 1000, None
        since, look = clock.now, hanging.look
        hanging.look = lambda: (setattr(hanging, 'hung', both or clock.now - since > 50), look())[1]
        fails('emulator_fails' if both else 'emulator_no_adb', self.starter(hanging).open, hanging, restart_opened=True)
        assert hanging.calls[:1] == (['force'] if both else [])

    def test_another_console_that_hangs(self, clock):
        """Which instance runs is not known there"""
        fake = FakeEmulator(clock, state=RUNNING, pid=7)
        since = clock.now
        fake.stuck = True

        def look():
            raise emulator.ConsoleTimeout('ldconsole.exe list2 does not end')
        fake.look = look
        fails('emulator_fails', self.starter(fake).open, fake, restart_opened=True)
        assert fake.calls == [] and clock.now - since >= 300

    def test_the_player_stops_apc(self, clock):
        fake = FakeEmulator(clock)
        fake.pid, clock.stop_at = 7, 5010
        starter = self.starter(fake)
        with pytest.raises(TaskStop):
            starter.open(fake)
        # It is known who opened it all the same
        assert starter.opened.find(fake, fake.look())

    def test_the_stop_of_the_scheduler(self):
        from alasio.backend.worker.bridge import BackendBridge
        event = BackendBridge().scheduler_stopping
        event.set()
        try:
            with pytest.raises(TaskStop):
                EmulatorStarter.pause(60)
        finally:
            event.clear()


def test_from_the_console_to_the_address(folder, windows, project, monkeypatch):
    """The whole way with a console, only ADB is made up: the first of three instances is opened and nothing else"""
    folder.program('MuMuManager.exe')
    (folder.path / 'closed').write_text(MUMU_CLOSED)
    (folder.path / 'open').write_text(mumu_info(headless_pid=os.getpid(), adb_port=16384))
    folder.file('MuMuManager.exe', 'info -v 0', 'out', MUMU_CLOSED)
    folder.file('MuMuManager.exe', 'control -v 0 launch', 'do', 'open>MuMuManager.exe.info_v_0.out\n')
    folder.file('MuMuManager.exe', 'control -v 0 shutdown', 'do', 'closed>MuMuManager.exe.info_v_0.out\n')
    monkeypatch.setattr(emulator, 'LOOK_ADB', 0.01)
    monkeypatch.setattr(emulator, 'LOOK_CONSOLE', 0.01)
    monkeypatch.setattr(emulator, 'ADB_TIMEOUT', 0.1)
    monkeypatch.setattr(emulator, 'serial_in_files', lambda e: '')
    mumu = MuMuPlayer12('127.0.0.1:16384', 'MuMuPlayer-12.0-0', folder.path / 'MuMuNxMain.exe')
    hangs = []
    starter = EmulatorStarter(lambda serial: folder.calls.count(launch) > len(hangs), config_name='apc')
    launch = 'MuMuManager.exe control -v 0 launch'
    assert starter.open(mumu, '127.0.0.1:16384') == '127.0.0.1:16384'
    starter.is_up()
    # It hangs now: APC opened it, so it is opened again
    hangs.append(1)
    assert starter.open(mumu, '127.0.0.1:16384') == '127.0.0.1:16384'
    commands = [call.split(' ', 1)[1] for call in folder.calls if 'control' in call]
    assert commands == ['control -v 0 launch', 'control -v 0 shutdown', 'control -v 0 launch']
    assert all('-v 0' in call for call in folder.calls)


class FakeAdb:
    """Of a computer: the ports where Android is up"""

    def __init__(self, up):
        self.up = up
        self.boot_completed = b'1\n'
        self.frozen = False

    def __call__(self, host, port):
        return SimpleNamespace(connect=lambda: self.connect(port), disconnect=lambda: None, shell=self.shell)

    def connect(self, port):
        if port not in self.up:
            raise ConnectionRefusedError

    def shell(self, cmd, timeout=20):
        if self.frozen:
            raise TimeoutError
        return SimpleNamespace(stdout=self.boot_completed)


class TestConnection:
    @pytest.fixture(autouse=True)
    def computer(self, windows, project, clock, monkeypatch):
        self.clock = clock
        self.adb = FakeAdb(set())
        self.fake = FakeEmulator(clock, pid=7)
        open_it = self.fake.open

        def go():
            open_it()
            self.adb.up.add(5555)
            self.adb.frozen = False

        self.fake.open = go
        self.found = [self.fake]
        self.asked = []

        def find(*args, last=None):
            self.asked.append((*args, last))
            if len(self.found) > 1:
                raise EmulatorStartError('several_emulators')
            return self.found[0] if self.found else None

        monkeypatch.setattr(connection, 'find_emulator', find)
        monkeypatch.setattr(connection, 'AdbTCP', self.adb)
        monkeypatch.setattr(connection, 'port_open', lambda host, port, timeout=0: port in self.adb.up)
        monkeypatch.setattr(connection.time, 'sleep', lambda seconds: None)
        monkeypatch.setattr(alasio_search, 'EmulatorSearch', lambda: SimpleNamespace(all_emulator_serials=[]))

    def connect(self, serial, cls=Connection, **settings):
        config = DeviceConfig()
        config._inited = False
        config.config_name = 'apc'
        config.Emulator_Serial = serial
        for key, value in settings.items():
            setattr(config, key, value)
        if cls is Connection:
            return Connection(config)
        device = cls.__new__(cls)
        Connection.__init__(device, config)
        return device

    @pytest.mark.parametrize('serial', ['auto', '127.0.0.1:5555', 'emulator-5554'])
    def test_opened_at_the_start(self, serial):
        device = self.connect(serial)
        assert self.fake.calls == ['open']
        assert device.serial == '127.0.0.1:5555' and device.host_port == ('127.0.0.1', 5555)
        # What the player wrote stays if it is the same
        assert device.config.Emulator_Serial == ('127.0.0.1:5555' if serial == 'auto' else serial)

    @pytest.mark.parametrize('serial', ['auto', '127.0.0.1:5555'])
    def test_one_that_runs_is_not_searched(self, serial):
        self.adb.up.add(5555)
        self.connect(serial)
        assert self.asked == [] and self.fake.calls == []

    @pytest.mark.parametrize('serial, saved', [('auto', '127.0.0.1:58526'), ('127.0.0.1:5555', '127.0.0.1:5555')])
    def test_its_port_moved(self, serial, saved):
        open_it = self.fake.open

        def go():
            open_it()
            self.adb.up = {58526}

        self.fake.open, self.fake.moves_to = go, '127.0.0.1:58526'
        device = self.connect(serial)
        assert device.serial == '127.0.0.1:58526' and device.host_port == ('127.0.0.1', 58526)
        # The port may move back, what the player wrote stays
        assert device.config.Emulator_Serial == saved
        # Asked for by the address in the settings, with what is known about it, and nothing is opened twice
        device = self.connect(saved)
        assert device.serial == '127.0.0.1:58526' and self.fake.calls == ['open']
        if serial != 'auto':
            assert self.asked[-1] == ('127.0.0.1:5555', *self.asked[0][1:4], self.fake.key)
        self.adb.up = {5555}
        self.fake.moves_to = ''
        assert self.connect('127.0.0.1:5555').serial == '127.0.0.1:5555'

    def test_switched_off(self):
        with pytest.raises(NeedPlayerError) as e:
            self.connect('auto', EmulatorStart_AutoStart=False)
        assert e.value.key == 'no_device'
        with pytest.raises(EmulatorNotRunningError) as e:
            self.connect('127.0.0.1:5555', EmulatorStart_AutoStart=False)
        assert not isinstance(e.value, EmulatorStartError)
        assert self.fake.calls == []

    def test_not_windows(self, monkeypatch):
        monkeypatch.setattr(env, 'WINDOWS', False)
        self.test_switched_off()
        with pytest.raises(NeedPlayerError):
            self.connect('auto', EmulatorInfo_Name='1')
        assert self.asked == []

    def test_a_phone(self):
        with pytest.raises(EmulatorNotRunningError) as e:
            self.connect('192.168.1.5:5555')
        assert not isinstance(e.value, EmulatorStartError)
        assert self.asked == [] and self.fake.calls == []

    @pytest.mark.parametrize('serial', ['auto', '127.0.0.1:5555'])
    @pytest.mark.parametrize('number, key', [(0, 'emulator_unknown'), (2, 'several_emulators')])
    def test_the_player_has_to_choose(self, serial, number, key):
        self.found = [self.fake] * number
        fails(key, self.connect, serial)
        assert self.fake.calls == []

    def test_the_player_chose(self):
        """Another emulator is open, that is not the one"""
        self.adb.up.add(16384)
        device = self.connect('auto', EmulatorInfo_Name='0', EmulatorInfo_Emulator='LDPlayer9')
        assert device.serial == '127.0.0.1:5555' and self.fake.calls == ['open']
        assert self.asked[0][:3] == ('auto', 'LDPlayer9', '0')
        # Not the address: without his choice the other one may answer there one day
        assert device.config.Emulator_Serial == 'auto'

    def test_settings_as_they_are_now(self):
        device = self.connect('127.0.0.1:5555')
        device.config.config = SimpleNamespace(EmulatorStart=SimpleNamespace(AutoStart=False))
        assert not device.emulator_may_start
        assert device.emulator_setting('EmulatorStart_WaitMinutes') == 5

    def test_android_is_still_starting(self):
        self.adb.up.add(5555)
        self.adb.boot_completed = b'\n'
        assert not Connection.emulator_answers('127.0.0.1:5555')
        self.adb.boot_completed = b'1\n'
        assert Connection.emulator_answers('127.0.0.1:5555')
        assert not Connection.emulator_answers('127.0.0.1:5557')

    @pytest.fixture
    def device(self):
        device = self.connect('127.0.0.1:5555', cls=Device)
        self.fake.calls.clear()
        return device

    def test_nothing_is_wrong(self, device):
        assert device.reconnect() is False
        assert self.fake.calls == []

    def test_it_crashed(self, device):
        self.adb.up.clear()
        self.fake.started = None
        device.touch_contacts[1] = (0, 0)
        assert device.reconnect() is True
        assert self.fake.calls == ['open']
        assert not device.touch_contacts

    def test_it_is_frozen(self, device):
        """It takes the connection and does not answer. The player closed the one of APC and opened it himself"""
        self.adb.frozen = self.fake.stuck = True
        self.fake.pid = 8
        fails('emulator_hung', device.reconnect)
        assert self.fake.calls == []
        device.config.EmulatorStart_RestartOpened = True
        assert device.reconnect() is True
        assert self.fake.calls == ['close', 'open']

    def test_restart_device(self, device):
        from tasks.login.login import Login
        called = []
        login = SimpleNamespace(device=device, config=SimpleNamespace(
            task_call=called.append, task_delay=lambda **kwargs: called.append('delay')))
        Login.restart_device(login)
        assert called == ['delay']
        self.adb.up.clear()
        self.fake.started = None
        Login.restart_device(login)
        assert called == ['delay', 'RestartGame', 'delay']


@pytest.mark.parametrize('key', [
    'emulator_unknown', 'several_emulators', 'emulator_fails', 'emulator_admin', 'emulator_no_adb', 'emulator_hung'])
def test_the_player_is_told(key):
    assert explain(EmulatorStartError(key, 'detail')).key == key
