"""
The emulator of a config: found among the installed ones, opened when it does not answer, opened again when it hangs
(issue #85). Windows only, Alasio finds the installed emulators there (alasio/device/search).

    emulator = find_emulator('127.0.0.1:16384')         # None: nothing fits
    EmulatorStarter(answers).open(emulator)             # the address it answers at

Whether the emulator is up is decided by ADB alone. What its console says is only used to know if it is closed, and why
it did not come up. The commands are the ones the vendors describe, each names one instance:

- MuMu 12: MuMuManager.exe info / control -v N, https://mumu.163.com/help/20240807/40912_1170006.html (4.0.0.3179+)
- LDPlayer: ldconsole.exe list2 / launch / quit --index N,
  https://www.ldplayer.net/support/ldplayer-ldconsole-command-line-developer-usage-guide.html
- MEmu: memuc.exe listvms / start / stop -n NAME, https://www.memuplay.com/blog/memucommand-reference-manual.html
- NoxPlayer: Nox.exe -clone:NAME [-quit], https://support.yeshen.com/zh-CN/qt/cs, and NoxConsole.exe list,
  http://support.yeshen.com/zh-CN/qt/adb
- BlueStacks 5: HD-Player.exe --instance NAME, as in the shortcuts it makes. There is no command to close one, the
  process with that name in its command line is closed.
"""
import json
import locale
import os
import re
import subprocess
import tempfile
import time
from dataclasses import dataclass

import psutil
from alasio.backend.worker.bridge import BackendBridge
from alasio.ext import env
from alasio.logger import logger

from module.config.config_file import ConfigFile
from module.exception import EmulatorStartError, TaskStop

# What the console says. RUNNING: Android is up. OPEN: the emulator is open, the console does not know about Android
STOPPED, BOOTING, RUNNING, OPEN = 'stopped', 'booting', 'running', 'open'

# An emulator is opened this often in one outage, then the player has to look
MAX_STARTS = 3
# Seconds it has to answer before another outage is a new one
HEALTHY = 1800
# Seconds a console may take for an answer
CONSOLE_TIMEOUT = 30
# Seconds between two looks at ADB, and at the console
LOOK_ADB, LOOK_CONSOLE = 2, 6
# Seconds after the command until an emulator that is still closed did not open
OPEN_TIMEOUT = 120
# Seconds ADB may need after Android is up. Without it by then, it is off in the settings of the emulator
ADB_TIMEOUT = 60
# Seconds to close an emulator, and until it is done by force
CLOSE_TIMEOUT, CLOSE_FORCE = 60, 20
# ERROR_ELEVATION_REQUIRED, the emulator is set to run as administrator and APC does not
NEEDS_ADMIN = 740

# CREATE_NO_WINDOW, and DETACHED_PROCESS | CREATE_NEW_PROCESS_GROUP: what is opened stays when APC ends
NO_WINDOW = 0x08000000
DETACHED = 0x00000008 | 0x00000200


@dataclass
class Look:
    """
    Attributes:
        state (str): STOPPED, BOOTING, RUNNING, OPEN
        pid (int): A process of this one instance, 0 if unknown
        serial (str): The address of ADB, '' if the console does not tell
    """
    state: str
    pid: int = 0
    serial: str = ''


def shown(path):
    """
    Returns:
        str: For the log, without the name of the user of this computer
    """
    path, home = str(path).replace('\\', '/'), os.path.expanduser('~').replace('\\', '/')
    return '~' + path[len(home):] if len(home) > 3 and path.lower().startswith(home.lower() + '/') else path


def decode(data):
    """
    The consoles write UTF-8 or the code page of the system
    """
    try:
        return data.decode('utf-8')
    except UnicodeDecodeError:
        return data.decode(locale.getpreferredencoding(False), errors='replace')


class Emulator:
    """
    One instance of an installed emulator
    """
    # Option of EmulatorInfo.Emulator
    TYPE = ''
    # Its types in Alasio
    ALASIO_TYPES = ()
    # In the folder of the emulator, the first one that is there
    CONSOLES = ()
    # Number of an instance without one in its name, None if every name has one
    FIRST = None

    def __init__(self, serial, name, path):
        """
        Args:
            serial (str):
            name (str): Of the instance, a folder of the emulator
            path (str): The .exe of the emulator
        """
        self.serial = serial
        self.name = name
        self.path = str(path)
        self.folder = os.path.dirname(self.path)

    def __str__(self):
        return f'{self.TYPE} {self.name} {self.serial} ({shown(self.folder)})'

    __repr__ = __str__

    @property
    def key(self):
        """The same instance found by two .exe of one folder is one"""
        return self.TYPE, self.name, self.folder.lower()

    @property
    def index(self):
        """
        Returns:
            int | None: The number the multi-instance manager shows
        """
        found = re.search(r'(\d+)$', self.name)
        return int(found.group(1)) if found else self.FIRST

    def run(self, *args):
        """
        Run a command of the console

        Returns:
            str: What it wrote

        Raises:
            EmulatorStartError:
        """
        console = next((file for file in self.CONSOLES if os.path.isfile(os.path.join(self.folder, file))), None)
        if console is None:
            raise EmulatorStartError('emulator_fails', f'No {self.CONSOLES[0]} in {shown(self.folder)}')
        cmd = [os.path.normpath(os.path.join(self.folder, console)), *args]
        # No pipe: the emulator a console opens inherits it and would keep it open
        with tempfile.TemporaryFile() as out:
            try:
                process = subprocess.Popen(
                    cmd, cwd=self.folder, stdin=subprocess.DEVNULL, stdout=out, stderr=subprocess.STDOUT,
                    creationflags=NO_WINDOW if env.WINDOWS else 0)
            except OSError as e:
                raise self.refused(console, e) from e
            try:
                process.wait(timeout=CONSOLE_TIMEOUT)
            except subprocess.TimeoutExpired:
                process.kill()
                raise EmulatorStartError('emulator_fails', f'{console} {" ".join(args)} does not end') from None
            out.seek(0)
            return decode(out.read())

    def spawn(self, exe, *args):
        """
        Start a program that stays, or takes its time

        Raises:
            EmulatorStartError:
        """
        try:
            subprocess.Popen(
                [os.path.normpath(os.path.join(self.folder, exe)), *args], cwd=self.folder, stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, creationflags=DETACHED if env.WINDOWS else 0)
        except OSError as e:
            raise self.refused(exe, e) from e

    @staticmethod
    def refused(exe, error):
        if getattr(error, 'winerror', None) == NEEDS_ADMIN:
            return EmulatorStartError('emulator_admin', f'{exe} needs administrator rights')
        return EmulatorStartError('emulator_fails', f'{exe} can not be run: {error}')

    def control(self, *args):
        """
        A command that changes something, what the console says about it is worth reading in the log
        """
        answer = ' '.join(self.run(*args).split())
        if answer:
            logger.info(f'{self.CONSOLES[0]}: {answer[:200]}')

    def look(self):
        """
        Returns:
            Look:
        """
        raise NotImplementedError

    def open(self):
        raise NotImplementedError

    def close(self, force=False):
        """
        Args:
            force (bool): The second try
        """
        raise NotImplementedError


def row_look(running, *pids):
    """
    Args:
        running (str): '1' if Android is up
        *pids (str): Of the instance, 0 or -1 if it is closed

    Returns:
        Look:
    """
    pid = next((int(pid) for pid in pids if int(pid) > 0), 0)
    if running == '1':
        return Look(RUNNING, pid)
    return Look(BOOTING, pid) if pid else Look(STOPPED)


class MuMuPlayer12(Emulator):
    TYPE = 'MuMuPlayer12'
    ALASIO_TYPES = ('MuMuPlayer12',)
    CONSOLES = ('MuMuManager.exe',)

    def look(self):
        index = str(self.index)
        text = self.run('info', '-v', index)
        try:
            # Lines of its log may stand around the answer
            data = json.loads(text[text.index('{'):text.rindex('}') + 1])
            data = data.get(index, data)
            running = data['is_process_started']
        except (ValueError, KeyError, TypeError, AttributeError):
            raise EmulatorStartError(
                'emulator_fails', f'MuMuManager.exe info: {" ".join(text.split())[:200]!r}') from None
        if not running:
            return Look(STOPPED)
        host, port = data.get('adb_host_ip') or '127.0.0.1', data.get('adb_port')
        return Look(
            RUNNING if data.get('is_android_started') else BOOTING,
            # The process of the machine, `pid` is the one of the window
            int(data.get('headless_pid') or data.get('pid') or 0),
            f'{host}:{port}' if port else '')

    def open(self):
        self.control('control', '-v', str(self.index), 'launch')

    def close(self, force=False):
        self.control('control', '-v', str(self.index), 'shutdown')


class LDPlayer(Emulator):
    TYPE = 'LDPlayer9'
    ALASIO_TYPES = ('LDPlayer3', 'LDPlayer4', 'LDPlayer9', 'LDPlayer14')
    CONSOLES = ('ldconsole.exe', 'dnconsole.exe')
    # index, title, window, inner window, running, pid, pid of the machine[, width, height, dpi]
    ROW = re.compile(r'(\d+),.*?,-?\d+,-?\d+,([01]),(-?\d+),(-?\d+)(?:,\d+)*')

    def look(self):
        for row in self.run('list2').splitlines():
            found = self.ROW.fullmatch(row.strip())
            if found and int(found.group(1)) == self.index:
                return row_look(found.group(2), found.group(4), found.group(3))
        raise EmulatorStartError('emulator_fails', f'ldconsole.exe list2 has no instance {self.index}')

    def open(self):
        self.control('launch', '--index', str(self.index))

    def close(self, force=False):
        self.control('quit', '--index', str(self.index))


class MEmuPlayer(Emulator):
    TYPE = 'MEmuPlayer'
    ALASIO_TYPES = ('MEmuPlayer',)
    CONSOLES = ('memuc.exe',)
    FIRST = 0
    # index, title, window, running, pid[, disk]
    ROW = re.compile(r'(\d+),.*?,\w+,([01]),(-?\d+)(?:,.*)?')

    def look(self):
        for row in self.run('listvms').splitlines():
            found = self.ROW.fullmatch(row.strip())
            if found and int(found.group(1)) == self.index:
                return row_look(found.group(2), found.group(3))
        raise EmulatorStartError('emulator_fails', f'memuc.exe listvms has no instance {self.index}')

    def open(self):
        # It waits until the emulator is up
        self.spawn(self.CONSOLES[0], 'start', '-n', self.name)

    def close(self, force=False):
        self.spawn(self.CONSOLES[0], 'stop', '-n', self.name)


class NoxPlayer(Emulator):
    TYPE = 'NoxPlayer'
    ALASIO_TYPES = ('NoxPlayer', 'NoxPlayer64')
    CONSOLES = ('NoxConsole.exe',)
    FIRST = 0

    def look(self):
        # name, title, three windows, pid. The document has a full-width comma before the last one
        for row in self.run('list').splitlines():
            row = re.split('[,，]', row.strip())
            if row[0] == self.name and re.fullmatch(r'-?\d+', row[-1]):
                pid = int(row[-1])
                return Look(OPEN, pid) if pid > 0 else Look(STOPPED)
        # Of some versions the list only has the running ones
        return Look(STOPPED)

    def open(self):
        self.spawn('Nox.exe', f'-clone:{self.name}')

    def close(self, force=False):
        self.spawn('Nox.exe', f'-clone:{self.name}', '-quit')


class BlueStacks5(Emulator):
    TYPE = 'BlueStacks5'
    ALASIO_TYPES = ('BlueStacks5',)
    EXE = 'HD-Player.exe'

    @property
    def index(self):
        """Pie64_1 is not the first one of anything the player sees"""
        return None

    def look(self):
        for process in psutil.process_iter(['name']):
            if str(process.info['name']).lower() != self.EXE.lower():
                continue
            try:
                cmd = [arg.strip('"') for arg in process.cmdline()]
            except (psutil.Error, OSError):
                # Of an administrator, APC may not know which one it is
                continue
            folder = os.path.dirname(cmd[0].replace('\\', '/')) if cmd else ''
            if folder and folder.lower() != self.folder.replace('\\', '/').lower():
                continue
            if '--instance' in cmd and cmd[cmd.index('--instance') + 1:][:1] == [self.name]:
                return Look(OPEN, process.pid)
        return Look(STOPPED)

    def open(self):
        self.spawn(self.EXE, '--instance', self.name)

    def close(self, force=False):
        look = self.look()
        if not look.pid:
            return
        # Without /F it is asked to close like by a click on its X
        cmd = ['taskkill', '/PID', str(look.pid), *(['/F'] if force else [])]
        try:
            subprocess.run(cmd, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                           timeout=CONSOLE_TIMEOUT, creationflags=NO_WINDOW if env.WINDOWS else 0)
        except (OSError, subprocess.SubprocessError) as e:
            logger.warning(f'{self} not closed: {type(e).__name__}: {e}')


TYPES = (MuMuPlayer12, LDPlayer, BlueStacks5, NoxPlayer, MEmuPlayer)
# The main program of each, and where it is below the folder of the installation
PROGRAMS = ('MuMuNxMain.exe', 'MuMuPlayer.exe', 'dnplayer.exe', 'HD-Player.exe', 'Nox.exe', 'MEmu.exe')
FOLDERS = ('', 'nx_main', 'shell', 'bin', 'MEmu')


def list_programs(path):
    """
    Args:
        path (str): What the player entered: the main program, another program next to it, or a folder

    Returns:
        list[str]: Main programs of emulators
    """
    path = path.strip().strip('"').strip()
    if path.lower().endswith('.exe'):
        path = os.path.dirname(path.replace('\\', '/'))
    for folder in FOLDERS:
        found = [file for file in (os.path.join(path, folder, exe) for exe in PROGRAMS) if os.path.isfile(file)]
        if found:
            return found
    return []


def installed(path=''):
    """
    Args:
        path (str): EmulatorInfo.Path, '' for every emulator on this computer

    Returns:
        list[EmulatorInstance]: Of Alasio
    """
    from alasio.device.search.base import EmuStr
    from alasio.device.search.search import EmulatorSearch
    if not path:
        return EmulatorSearch().all_emulator_instances
    from alasio.device.search.windows import list_instances
    return [instance for program in list_programs(path) for instance in list_instances(EmuStr.new(program))]


def list_emulators(path=''):
    """
    Returns:
        list[Emulator]: The ones APC can open
    """
    out = {}
    for instance in installed(path):
        cls = next((cls for cls in TYPES if instance.emutype in cls.ALASIO_TYPES), None)
        if cls is None:
            continue
        emulator = cls(instance.serial, instance.name, instance.path)
        # The folder MuMuPlayer-12.0-base is what new instances are copied from
        if cls is BlueStacks5 or emulator.index is not None:
            out.setdefault(emulator.key, emulator)
    return list(out.values())


def is_local(serial):
    return serial == 'auto' or serial.rpartition(':')[0] in ('127.0.0.1', 'localhost')


def port_of(serial):
    return serial.rpartition(':')[2]


def find_emulator(serial, kind='auto', name='', path=''):
    """
    Args:
        serial (str): host:port, or 'auto'
        kind (str): EmulatorInfo.Emulator
        name (str): EmulatorInfo.Name, the name of the instance or its number
        path (str): EmulatorInfo.Path

    Returns:
        Emulator | None: None if nothing fits

    Raises:
        EmulatorStartError: If more than one fits, the player has to choose
    """
    if not env.WINDOWS or not is_local(serial):
        return None
    kind, name, path = kind or 'auto', str(name or '').strip(), str(path or '').strip()
    emulators = list_emulators(path)
    logger.info(f'Installed emulators: {emulators}')
    chosen = [
        e for e in emulators
        if kind in ('auto', e.TYPE)
        and (not name or name.lower() == e.name.lower() or name.isdigit() and int(name) == e.index)]
    if serial == 'auto':
        fits = chosen
    else:
        fits = [e for e in chosen if port_of(e.serial) == port_of(serial)]
        if not fits and (kind != 'auto' or name or path):
            # The player says which one it is: its port may have moved
            fits = chosen
    if len(fits) > 1:
        raise EmulatorStartError('several_emulators', f'{serial} fits {len(fits)} emulators: {fits}')
    return fits[0] if fits else None


def created(pid):
    """
    Returns:
        float: When the process was started, 0 if there is none or it may not be read
    """
    try:
        return psutil.Process(pid).create_time() if pid > 0 else 0.
    except (psutil.Error, OSError):
        return 0.


class OpenedByApc:
    """
    Which emulator APC opened, config/<config name>.emulator.json. One the player opened is not closed without his
    word. A process of the instance tells them apart: after a player closed the one of APC and opened it himself, it is
    another one.
    """

    def __init__(self, config_name):
        self.file = ConfigFile(config_name, 'emulator') if config_name else None

    def save(self, emulator, look, up):
        """
        Args:
            emulator (Emulator):
            look (Look):
            up (bool): If ADB answered
        """
        started = created(look.pid)
        if self.file is not None and started:
            self.file.save({'name': emulator.name, 'folder': emulator.folder, 'pid': look.pid, 'created': started,
                            'up': up})

    def find(self, emulator, look):
        """
        Returns:
            dict: What was saved about this very run of the emulator, {} if APC did not open it
        """
        if self.file is None or not self.file.exists():
            return {}
        data = self.file.load()
        same = (data.get('name'), data.get('folder'), data.get('pid')) == (emulator.name, emulator.folder, look.pid)
        return data if same and look.pid and abs(created(look.pid) - data.get('created', -9)) < 1 else {}


class EmulatorStarter:
    """
    Opens the emulator and waits until Android is up. One object for the life of a device: it counts.
    """

    def __init__(self, answers, config_name=''):
        """
        Args:
            answers (Callable[[str], bool]): If Android at this address is up
            config_name (str):
        """
        self.answers = answers
        self.opened = OpenedByApc(config_name)
        # Opened in this outage
        self.starts = 0
        # ADB has answered before: no answer is no matter of settings then
        self.worked = False
        self.up_since = None

    def is_up(self):
        """
        ADB answers
        """
        self.worked = True
        if self.up_since is None:
            self.up_since = time.monotonic()

    def is_down(self):
        """
        ADB does not answer
        """
        if self.up_since is not None and time.monotonic() - self.up_since > HEALTHY:
            self.starts = 0
        self.up_since = None

    def open(self, emulator, serial='', minutes=5, restart_opened=False):
        """
        Args:
            emulator (Emulator): That does not answer
            serial (str): The address in the settings
            minutes (int): EmulatorStart.WaitMinutes
            restart_opened (bool): EmulatorStart.RestartOpened

        Returns:
            str: The address it answers at now

        Raises:
            EmulatorStartError: If it does not come up, or APC may not close it
            TaskStop: If the player stops APC meanwhile
        """
        self.is_down()
        look = emulator.look()
        logger.info(f'{emulator} does not answer, its console says: {look.state}')
        opened = self.opened.find(emulator, look)
        worked = self.worked or opened.get('up', False)
        if look.state != STOPPED and not worked:
            # Opened a moment ago, or never to answer
            address = self.wait(emulator, serial, minutes)
            if address:
                return address
            look = emulator.look()
            if look.state in (RUNNING, OPEN):
                raise EmulatorStartError('emulator_no_adb', f'{emulator} is open, ADB does not answer')
        may_close = restart_opened or bool(opened)
        while 1:
            if self.starts >= MAX_STARTS:
                raise EmulatorStartError('emulator_fails', f'{emulator} was opened {self.starts} times in vain')
            if look.state != STOPPED:
                if not may_close:
                    raise EmulatorStartError('emulator_hung', f'{emulator} hangs, APC did not open it')
                logger.warning(f'{emulator} hangs, close it')
                self.close(emulator)
            self.starts += 1
            logger.info(f'Open {emulator}, {self.starts} of at most {MAX_STARTS} times')
            emulator.open()
            may_close = True
            address = self.wait(emulator, serial, minutes, opened=True)
            look = self.look(emulator)
            self.opened.save(emulator, look, up=bool(address))
            if address:
                logger.info(f'The emulator is up at {address}')
                return address
            if look.state in (RUNNING, OPEN) and not worked:
                raise EmulatorStartError('emulator_no_adb', f'{emulator} was opened, ADB does not answer')
            logger.warning(f'{emulator} did not come up, its console says: {look.state}')

    def close(self, emulator):
        start, force = time.monotonic(), False
        emulator.close()
        while emulator.look().state != STOPPED:
            seconds = time.monotonic() - start
            if seconds > CLOSE_TIMEOUT:
                raise EmulatorStartError('emulator_hung', f'{emulator} can not be closed')
            if seconds > CLOSE_FORCE and not force:
                force = True
                emulator.close(force=True)
            self.pause(LOOK_ADB)
        # Its ports and files are free a moment later
        self.pause(LOOK_ADB)

    @staticmethod
    def pause(seconds):
        if BackendBridge().scheduler_stopping.wait(timeout=seconds):
            raise TaskStop('The emulator is not waited for, the scheduler is stopping')

    @staticmethod
    def look(emulator):
        """
        Returns:
            Look: After APC opened it. A console that has no answer just now is no reason to give up
        """
        try:
            return emulator.look()
        except EmulatorStartError as e:
            logger.warning(e)
            return Look(OPEN)

    def wait(self, emulator, serial, minutes, opened=False):
        """
        Args:
            emulator (Emulator):
            serial (str): The address in the settings
            minutes (int): At most
            opened (bool): If APC opened it just now

        Returns:
            str: The address it answers at, '' if it does not
        """
        start = told = look_at = time.monotonic()
        # When the console saw it open first, and Android up
        open_at = android_at = None
        while 1:
            now = time.monotonic()
            if now >= look_at:
                look_at = now + LOOK_CONSOLE
                look = self.look(emulator)
                if look.state != STOPPED:
                    open_at = open_at or now
                elif not opened or open_at or now - start > OPEN_TIMEOUT:
                    # Closed again, or it never opened
                    return ''
                if look.state == RUNNING:
                    android_at = android_at or now
                # The port of an instance may be another one after a start
                emulator.serial = look.serial or serial_in_files(emulator) or emulator.serial
            for address in dict.fromkeys(s for s in (emulator.serial, serial) if s and s != 'auto'):
                if self.answers(address):
                    return address
            if now - start > minutes * 60 or android_at and now - android_at > ADB_TIMEOUT:
                return ''
            if now - told >= 30:
                told = now
                logger.info(f'Wait for the emulator, {now - start:.0f} s, its console says: {look.state}')
            self.pause(LOOK_ADB)


def serial_in_files(emulator):
    """
    Returns:
        str: The address of the instance as its files have it now, '' if they have none
    """
    return next((e.serial for e in list_emulators(emulator.path) if e.key == emulator.key), '')
