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
from module.exception import EmulatorStartError, NeedPlayerError, TaskStop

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
# Looks at the processes until one that can not be read stays unreadable, and the seconds between them
READS, READ_PAUSE = 5, 0.2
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


class ConsoleTimeout(EmulatorStartError):
    """A console has no answer in time, what it was told to do may still happen"""

    def __init__(self, detail):
        super().__init__('emulator_fails', detail)


class PlayerUnread(EmulatorStartError):
    """A player runs and does not tell which instance it is: it may be the wanted one, open and booting"""

    def __init__(self, detail):
        super().__init__('emulator_admin', detail)


class Emulator:
    """
    One instance of an installed emulator. Of this class itself: one APC can not open, it counts as installed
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
        """The same instance found by two .exe of one emulator is one"""
        return self.TYPE, self.name, self.folder.lower()

    @property
    def console(self):
        """
        Returns:
            str | None: Its file name
        """
        return next((file for file in self.CONSOLES if os.path.isfile(os.path.join(self.folder, file))), None)

    @property
    def index(self):
        """
        Returns:
            int | None: The number the multi-instance manager shows
        """
        found = re.search(r'(\d+)$', self.name)
        return int(found.group(1)) if found else self.FIRST

    def run(self, *args, kill=True):
        """
        Run a command of the console

        Args:
            *args (str):
            kill (bool): End a console that takes too long

        Returns:
            str: What it wrote

        Raises:
            ConsoleTimeout:
            EmulatorStartError:
        """
        console = self.console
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
                if kill:
                    process.kill()
                raise ConsoleTimeout(f'{console} {" ".join(args)} does not end') from None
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
        A command that changes something, what the console says about it is worth reading in the log. Whether it was
        done is seen later on: on a slow computer it may take longer than anybody waits for the console
        """
        try:
            answer = ' '.join(self.run(*args, kill=False).split())
        except ConsoleTimeout as e:
            logger.warning(f'{e}, go on without its answer')
            return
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

    def hung_pid(self):
        """PID of this instance read without the console, 0 if unknown."""
        return 0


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

    @property
    def key(self):
        """shell/MuMuPlayer.exe of version 4 and nx_main/MuMuNxMain.exe of version 5 have the same instances"""
        return self.TYPE, self.name, os.path.dirname(self.folder).lower()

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

    def _scan_mumu_processes(self):
        """
        Scan running MuMu 12 processes without using the console.

        Returns:
            tuple[list[int], list[int], bool]: (instance_pids, shared_pids, other_vm)
        """
        root = os.path.dirname(self.folder.replace('\\', '/')).lower()
        folder = self.folder.replace('\\', '/').lower()
        index = str(self.index)
        instance_pids, shared_pids, other_vm = [], [], False
        for process in psutil.process_iter(['name']):
            pname = str(process.info.get('name') or '').lower()
            if pname not in ('mumuvmmheadless.exe', 'nemuheadless.exe', 'mumumanager.exe',
                             'mumunxdevice.exe', 'mumuplayer.exe', 'mumuvmmsvc.exe'):
                continue
            try:
                cmd = [arg.strip('"') for arg in process.cmdline()]
            except (psutil.Error, OSError):
                cmd = []
            if pname in ('mumuvmmheadless.exe', 'nemuheadless.exe'):
                if not cmd:
                    # Cannot confirm which VM this is: never kill shared hypervisor/device services
                    other_vm = True
                elif '--comment' in cmd and cmd[cmd.index('--comment') + 1:][:1] == [self.name]:
                    instance_pids.append(process.pid)
                else:
                    other_vm = True
            elif pname == 'mumumanager.exe':
                if not cmd:
                    continue
                exe_dir = os.path.dirname(cmd[0].replace('\\', '/')).lower()
                if exe_dir == folder and '-v' in cmd and cmd[cmd.index('-v') + 1:][:1] == [index]:
                    instance_pids.append(process.pid)
            elif pname in ('mumunxdevice.exe', 'mumuplayer.exe'):
                if not cmd:
                    continue
                exe_path = cmd[0].replace('\\', '/').lower()
                if root and exe_path.startswith(root + '/'):
                    shared_pids.append(process.pid)
            elif pname == 'mumuvmmsvc.exe':
                shared_pids.append(process.pid)
        return list(dict.fromkeys(instance_pids)), list(dict.fromkeys(shared_pids)), other_vm

    def hung_pid(self):
        if not env.WINDOWS:
            return 0
        for process in psutil.process_iter(['name']):
            pname = str(process.info.get('name') or '').lower()
            if pname not in ('mumuvmmheadless.exe', 'nemuheadless.exe'):
                continue
            try:
                cmd = [arg.strip('"') for arg in process.cmdline()]
            except (psutil.Error, OSError):
                continue
            if '--comment' in cmd and cmd[cmd.index('--comment') + 1:][:1] == [self.name]:
                return process.pid
        return 0

    def _taskkill(self, pids):
        killed = False
        for pid in pids:
            try:
                res = subprocess.run(
                    ['taskkill', '/PID', str(pid), '/F', '/T'],
                    stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                    timeout=CONSOLE_TIMEOUT, creationflags=NO_WINDOW,
                )
                if getattr(res, 'returncode', 0) == 0:
                    killed = True
                else:
                    logger.warning(f'{self} PID {pid} taskkill exited with {res.returncode}')
            except (OSError, subprocess.SubprocessError) as e:
                logger.warning(f'{self} PID {pid} not killed: {type(e).__name__}: {e}')
        return killed

    def close(self, force=False):
        if force and env.WINDOWS:
            instance_pids, _, other_vm = self._scan_mumu_processes()
            killed = False
            if instance_pids:
                logger.warning(f'{self}: force-killing hung MuMu 12 instance PIDs {instance_pids}')
                killed |= self._taskkill(instance_pids)
            if not other_vm:
                # Re-check for other VMs right before terminating shared device/hypervisor processes
                _, shared_pids, other_vm = self._scan_mumu_processes()
                if not other_vm and shared_pids:
                    logger.warning(f'{self}: force-killing shared MuMu 12 PIDs {shared_pids}')
                    killed |= self._taskkill(shared_pids)
            if killed:
                return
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
        text = self.run('list')
        rows = [row for row in (re.split('[,，]', line.strip()) for line in text.splitlines())
                if len(row) > 1 and re.fullmatch(r'-?\d+', row[-1])]
        if text.strip() and not rows:
            # Nobody knows what those versions say that list only the running ones, when there is none
            logger.warning(f'NoxConsole.exe list: {" ".join(text.split())[:200]!r}')
        pid = next((int(row[-1]) for row in rows if row[0] == self.name), 0)
        return Look(OPEN, pid) if pid > 0 else Look(STOPPED)

    def open(self):
        self.spawn('Nox.exe', f'-clone:{self.name}')

    def close(self, force=False):
        self.spawn('Nox.exe', f'-clone:{self.name}', '-quit')


class BlueStacks5(Emulator):
    TYPE = 'BlueStacks5'
    ALASIO_TYPES = ('BlueStacks5',)
    EXE = 'HD-Player.exe'

    def __init__(self, serial, name, path):
        super().__init__(serial, name, path)
        # psutil.Process of the instance, None until it was found
        self.process = None

    @property
    def index(self):
        """Pie64_1 is not the first one of anything the player sees"""
        return None

    def is_elsewhere(self, process):
        """
        Returns:
            bool: If this player is of another BlueStacks. Its file may be known where its command line is not
        """
        try:
            return not os.path.samefile(os.path.dirname(process.exe()), self.folder)
        except (psutil.Error, OSError):
            return False

    def find(self):
        """
        Returns:
            tuple[psutil.Process | None, str]: The process of the instance, and why one that may be it was not read
        """
        unread = ''
        for process in psutil.process_iter(['name']):
            if str(process.info['name']).lower() != self.EXE.lower():
                continue
            try:
                cmd = [arg.strip('"') for arg in process.cmdline()]
            except psutil.NoSuchProcess:
                continue
            except (psutil.Error, OSError) as e:
                cmd, reason = [], type(e).__name__
            else:
                reason = 'no command line'
            if not cmd:
                if self.is_elsewhere(process):
                    continue
                unread = f'{self.EXE} {process.pid}: {reason}'
                continue
            folder = os.path.dirname(cmd[0].replace('\\', '/'))
            if folder and folder.lower() != self.folder.replace('\\', '/').lower():
                continue
            if '--instance' in cmd and cmd[cmd.index('--instance') + 1:][:1] == [self.name]:
                return process, ''
        return None, unread

    def look(self):
        """
        Raises:
            PlayerUnread:
        """
        # Its command line is read once, then it is this one until it ends
        if self.process is not None and self.process.is_running():
            return Look(OPEN, self.process.pid)
        for trial in range(READS):
            if trial:
                time.sleep(READ_PAUSE)
            self.process, unread = self.find()
            if self.process is not None:
                return Look(OPEN, self.process.pid)
            if not unread:
                return Look(STOPPED)
        raise PlayerUnread(f'{unread}, it is not known which instance it is')

    def open(self):
        self.spawn(self.EXE, '--instance', self.name)

    def close(self, force=False):
        try:
            look = self.look()
        except PlayerUnread as e:
            logger.warning(f'{self} not closed: {e}')
            return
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
# The main program of each
PROGRAMS = ('MuMuNxMain.exe', 'MuMuPlayer.exe', 'dnplayer.exe', 'HD-Player.exe', 'Nox.exe', 'MEmu.exe')


def list_programs(path):
    """
    Args:
        path (str): What the player entered: the main program, another program next to it, or a folder

    Returns:
        list[str]: Main programs of emulators, in this folder or in the ones in it: nx_main, bin, LDPlayer9, ...
    """
    path = path.strip().strip('"').strip()
    if path.lower().endswith('.exe'):
        path = os.path.dirname(path.replace('\\', '/'))
    try:
        folders = sorted(entry.path for entry in os.scandir(path) if entry.is_dir())
    except OSError as e:
        logger.warning(f'Folder of the emulator: {type(e).__name__}')
        return []
    for group in ([path], folders):
        found = [file for file in (os.path.join(folder, exe) for folder in group for exe in PROGRAMS)
                 if os.path.isfile(file)]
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
        list[Emulator]: Also the ones APC can not open, they may be the ones in use
    """
    emulators = []
    for instance in installed(path):
        cls = next((cls for cls in TYPES if instance.emutype in cls.ALASIO_TYPES), Emulator)
        emulator = cls(instance.serial, instance.name, instance.path)
        if cls is Emulator:
            emulator.TYPE = instance.emutype
        # The folder MuMuPlayer-12.0-base is what new instances are copied from
        elif cls is not BlueStacks5 and emulator.index is None:
            continue
        emulators.append(emulator)
    # Of two programs with the same instances the one with a console, and the newer one
    emulators.sort(key=lambda e: (e.console is None, os.path.basename(e.path).lower()))
    out = {}
    for emulator in emulators:
        out.setdefault(emulator.key, emulator)
    return list(out.values())


def is_local(serial):
    return serial == 'auto' or serial.rpartition(':')[0] in ('127.0.0.1', 'localhost')


def port_of(serial):
    return serial.rpartition(':')[2]


def find_emulator(serial, kind='auto', name='', path='', last=None):
    """
    Args:
        serial (str): host:port, or 'auto'
        kind (str): EmulatorInfo.Emulator
        name (str): EmulatorInfo.Name, the name of the instance or its number
        path (str): EmulatorInfo.Path
        last (tuple[str, str, str] | None): Emulator.key of the one APC opened for this address before

    Returns:
        Emulator | None: None if nothing fits, or only one APC can not open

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
        if not fits:
            # Its port may have moved: the player says which one it is, or it was opened for this address before
            fits = chosen if kind != 'auto' or name or path else [e for e in chosen if e.key == last]
    if len(fits) > 1:
        raise EmulatorStartError('several_emulators', f'{serial} fits {len(fits)} emulators: {fits}')
    return fits[0] if fits and isinstance(fits[0], TYPES) else None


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
    another one. Also which address it was opened for, the port of an instance may move.
    """

    def __init__(self, config_name):
        self.file = ConfigFile(config_name, 'emulator') if config_name else None

    def save(self, emulator, look, up, serials=()):
        """
        Args:
            emulator (Emulator):
            look (Look):
            up (bool): If ADB answered
            serials (Iterable[str]): The address in the settings, and the one it has
        """
        started = created(look.pid)
        if self.file is not None and started:
            self.file.save({'name': emulator.name, 'folder': emulator.folder, 'pid': look.pid, 'created': started,
                            'up': up, 'key': emulator.key, 'serials': sorted(set(serials))})

    def last(self, serial):
        """
        Returns:
            tuple[str, str, str] | None: Emulator.key of the one that was opened for this address
        """
        data = self.file.load() if self.file is not None and self.file.exists() else {}
        return tuple(data.get('key', ())) if serial in data.get('serials', ()) else None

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
            NeedPlayerError: If Android does not know this computer
            TaskStop: If the player stops APC meanwhile
        """
        self.is_down()
        console_hung = False
        try:
            look = emulator.look()
        except (PlayerUnread, ConsoleTimeout) as e:
            # Opened by the player as administrator, or its console hung (e.g. MuMuManager.exe stuck)
            logger.warning(e)
            console_hung = isinstance(e, ConsoleTimeout)
            look = Look(OPEN, emulator.hung_pid() if console_hung else 0)
        logger.info(f'{emulator} does not answer, its console says: {look.state}')
        opened = self.opened.find(emulator, look)
        worked = self.worked or opened.get('up', False)
        if look.state != STOPPED:
            # Opened a moment ago, also by the player who restarts it, busy for a moment, or never to answer
            seconds = minutes * 60
            if look.state == OPEN and worked and 0 < created(look.pid) < time.time() - seconds:
                # Its console does not know if it boots, its age does
                seconds = ADB_TIMEOUT
            address = self.wait(emulator, serial, seconds)
            if address:
                return address
            try:
                look = emulator.look()
            except ConsoleTimeout as e:
                logger.warning(e)
                console_hung = True
                look = Look(OPEN, emulator.hung_pid())
            if look.state in (RUNNING, OPEN) and not worked and not console_hung:
                raise EmulatorStartError('emulator_no_adb', f'{emulator} is open, ADB does not answer')
            # The player may have opened it anew meanwhile
            opened = self.opened.find(emulator, look)
        may_close = restart_opened or bool(opened)
        while 1:
            if self.starts >= MAX_STARTS:
                raise EmulatorStartError('emulator_fails', f'{emulator} was opened {self.starts} times in vain')
            if look.state != STOPPED:
                if not may_close:
                    raise EmulatorStartError('emulator_hung', f'{emulator} hangs, APC did not open it')
                logger.warning(f'{emulator} hangs, close it')
                self.close(emulator, force=console_hung)
                console_hung = False
            self.starts += 1
            logger.info(f'Open {emulator}, {self.starts} of at most {MAX_STARTS} times')
            emulator.open()
            may_close = True
            address = self.wait(emulator, serial, minutes * 60, opened=True)
            look = self.look(emulator)
            if address:
                self.opened.save(emulator, look, up=True, serials=(serial, address))
                logger.info(f'The emulator is up at {address}')
                return address
            if look.state in (RUNNING, OPEN) and not worked:
                raise EmulatorStartError('emulator_no_adb', f'{emulator} was opened, ADB does not answer')
            logger.warning(f'{emulator} did not come up, its console says: {look.state}')

    def close(self, emulator, force=False):
        start = time.monotonic()
        emulator.close(force=force)
        while self.look(emulator).state != STOPPED:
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
            Look: After APC gave it a command. A console that has no answer just now is no reason to give up
        """
        try:
            return emulator.look()
        except EmulatorStartError as e:
            logger.warning(e)
            return Look(OPEN)

    def wait(self, emulator, serial, seconds, opened=False):
        """
        Args:
            emulator (Emulator):
            serial (str): The address in the settings
            seconds (int): At most
            opened (bool): If APC opened it just now

        Returns:
            str: The address it answers at, '' if it does not

        Raises:
            NeedPlayerError: If Android does not know this computer, also after the wait
        """
        start = told = look_at = time.monotonic()
        # When the console saw it open first, and Android up
        open_at = android_at = None
        pid, refused = 0, None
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
                if opened and look.pid != pid:
                    # At once: whatever happens next, this one is not the player's
                    pid = look.pid
                    self.opened.save(emulator, look, up=False, serials=(serial, emulator.serial))
            for address in dict.fromkeys(s for s in (emulator.serial, serial) if s and s != 'auto'):
                try:
                    if self.answers(address):
                        return address
                except NeedPlayerError as e:
                    # It may only be too early for the keys
                    refused = e
            if now - start > seconds or android_at and now - android_at > ADB_TIMEOUT:
                if refused:
                    raise refused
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
