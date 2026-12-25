import base64
import re
import socket
import time
from functools import wraps

from alasio.adb.protocol.const import (
    AdbAuthKeyInvalid,
    AdbAuthKeyMissing,
    AdbAuthRejected,
    AdbConnectionClosed,
    AdbConnectionFailed,
    AdbConnectionTimeout,
    AdbMessageInvalid,
    AdbStreamClosed,
    AdbStreamTimeout,
)
from alasio.adb.protocol.tcp import AdbTCP
from alasio.device.base import DeviceBase
from alasio.ext import env
from alasio.ext.cache import cached_property
from alasio.logger import logger

from module.device.emulator import EmulatorStarter, find_emulator, is_local
from module.exception import EmulatorNotRunningError, EmulatorStartError, NeedPlayerError, RequestHumanTakeover

RETRY_TRIES = 5
# Errors that a reconnect may fix
ADB_RETRY_ERRORS = (
    AdbConnectionClosed, AdbConnectionTimeout, AdbConnectionFailed,
    AdbStreamTimeout, AdbMessageInvalid, ConnectionError, socket.timeout, TimeoutError,
)
# The device does not know this computer
ADB_AUTH_ERRORS = (AdbAuthRejected, AdbAuthKeyMissing, AdbAuthKeyInvalid)
# Writes 1 if Android is up. A frozen one takes the connection, and then often everything but the screenshot
ALIVE = 'screencap >/dev/null 2>&1; getprop sys.boot_completed'
# Local adbd ports of the common emulators, in the order they are probed when Serial is "auto"
KNOWN_PORTS = (
    # MuMu Player 12, 16384 + 32 * n
    16384, 16416, 16448, 16480,
    # MuMu Player 6
    7555,
    # LDPlayer / BlueStacks / redroid, 5555 + 2 * n
    5555, 5557, 5559, 5561,
    # NoxPlayer
    62001, 62025, 62026,
    # MEmu
    21503, 21513,
)


def retry_sleep(trial):
    # First trial
    if trial == 0:
        return 0
    # Failed once, fast retry
    elif trial == 1:
        return 0
    # Failed twice
    elif trial == 2:
        return 1
    # Failed more
    else:
        return 3


def retry(func):
    @wraps(func)
    def retry_wrapper(self, *args, **kwargs):
        """
        Args:
            self (Connection):
        """
        for trial in range(RETRY_TRIES):
            try:
                if trial:
                    time.sleep(retry_sleep(trial))
                    self.adb_reconnect()
                return func(self, *args, **kwargs)
            except RequestHumanTakeover:
                raise
            except EmulatorNotRunningError:
                raise
            except ADB_RETRY_ERRORS as e:
                logger.warning(f'{func.__name__}() failed: {type(e).__name__}: {e}')
        logger.critical(f'Retry {func.__name__}() failed')
        raise EmulatorNotRunningError(f'Device {self.serial} is not responding')

    return retry_wrapper


def revise_serial(serial):
    """
    Tolerate the common typos of a serial

    Args:
        serial (str):

    Returns:
        str:
    """
    serial = str(serial).strip()
    serial = serial.replace('。', '.').replace('，', '.').replace(',', '.').replace('：', ':')
    serial = serial.replace(' ', '')
    # 127.0.0.1.16384 -> 127.0.0.1:16384
    res = re.fullmatch(r'(\d+\.\d+\.\d+\.\d+)\.(\d+)', serial)
    if res:
        serial = f'{res.group(1)}:{res.group(2)}'
    # 16384 -> 127.0.0.1:16384
    if serial.isdigit():
        serial = f'127.0.0.1:{serial}'
    # emulator-5554 -> 127.0.0.1:5555
    res = re.fullmatch(r'emulator-(\d+)', serial)
    if res:
        serial = f'127.0.0.1:{int(res.group(1)) + 1}'
    return serial


def port_open(host, port, timeout=0.3):
    try:
        with socket.create_connection((host, port), timeout=timeout):
            return True
    except OSError:
        return False


class Connection(DeviceBase):
    """
    A direct TCP connection to the adbd of the device, no adb server involved.
    So APC never fights with the adb of an emulator over the adb server.
    """
    # Package of the game, set by the device class
    package: str

    def __init__(self, config):
        super().__init__(config)
        self.serial = self.resolve_serial(self.config.Emulator_Serial)
        logger.attr('Serial', self.serial)
        # Nobody listens at an address of this computer: more tries change nothing, an emulator has to be opened
        closed = self.emulator_may_start and is_local(self.serial) and not port_open(*self.host_port)
        try:
            self.adb_connect(tries=1 if closed else 3)
        except EmulatorNotRunningError:
            if not self.emulator_start():
                raise

    """
    Serial
    """

    def resolve_serial(self, serial):
        """
        Args:
            serial (str): Serial in user config

        Returns:
            str: host:port
        """
        serial = revise_serial(serial)
        if serial and serial != 'auto':
            if not re.fullmatch(r'[^:\s]+:\d{1,5}', serial):
                raise NeedPlayerError(
                    'bad_serial', f'Serial "{serial}" is not supported, APC connects to the device over TCP, '
                                  f'please use "host:port", e.g. "127.0.0.1:16384"')
            return serial

        if self.emulator_chosen:
            # Others may be open
            return self.emulator_find(serial).serial
        logger.info('Serial is "auto", searching local devices')
        candidates = []
        # Emulators installed on this computer, found by Alasio (Windows only)
        try:
            from alasio.device.search.search import EmulatorSearch
            for found_serial in EmulatorSearch().all_emulator_serials:
                found_serial = revise_serial(found_serial)
                if re.fullmatch(r'127\.0\.0\.1:\d{1,5}', found_serial):
                    candidates.append(int(found_serial.rpartition(':')[2]))
        except Exception as e:
            logger.warning(f'Emulator search failed: {type(e).__name__}: {e}')
        for port in KNOWN_PORTS:
            if port not in candidates:
                candidates.append(port)
        found = [port for port in candidates if port_open('127.0.0.1', port)]
        logger.attr('LocalDevices', found)
        if len(found) == 1:
            serial = f'127.0.0.1:{found[0]}'
            # Save, so a second emulator started later does not change the device of this config
            self.config.Emulator_Serial = serial
            return serial
        if not found:
            if self.emulator_may_start:
                # It does not answer, so it is opened next
                return self.emulator_find(serial).serial
            raise NeedPlayerError('no_device', 'No device found, please start your emulator and set Emulator.Serial')
        raise NeedPlayerError(
            'several_devices', f'Multiple devices found: {found}, please set Emulator.Serial to one of them')

    @cached_property
    def host_port(self):
        host, _, port = self.serial.rpartition(':')
        return host, int(port)

    """
    Emulator, module/device/emulator.py
    """

    def emulator_setting(self, key):
        """
        Args:
            key (str): Group_Arg

        Returns:
            As the player has it now, the device keeps the settings of the start
        """
        group, _, arg = key.partition('_')
        group = getattr(getattr(self.config, 'config', None), group, None)
        return getattr(group, arg, getattr(self.config, key, None))

    @property
    def emulator_may_start(self):
        return bool(env.WINDOWS and self.emulator_setting('EmulatorStart_AutoStart'))

    @property
    def emulator_chosen(self):
        """
        The player says which instance it is
        """
        return bool(env.WINDOWS and (
            self.emulator_setting('EmulatorInfo_Name') or self.emulator_setting('EmulatorInfo_Path')))

    def emulator_find(self, serial):
        """
        Args:
            serial (str): As in the settings, host:port or 'auto'

        Returns:
            Emulator: The installed emulator with this address, or the one the player chose

        Raises:
            EmulatorStartError: If none fits, or more than one
        """
        emulator = None
        try:
            emulator = find_emulator(serial, *(
                self.emulator_setting(f'EmulatorInfo_{arg}') for arg in ('Emulator', 'Name', 'Path')),
                last=self.emulator_starter.opened.last(serial))
        except EmulatorStartError:
            raise
        except Exception as e:
            # A registry or a folder that can not be read
            logger.warning(f'Emulator search failed: {type(e).__name__}: {e}')
        if emulator is None:
            raise EmulatorStartError('emulator_unknown', f'No installed emulator fits, address {serial}')
        return emulator

    @cached_property
    def emulator_starter(self):
        return EmulatorStarter(self.emulator_answers, config_name=getattr(self.config, 'config_name', ''))

    @staticmethod
    def emulator_answers(serial):
        """
        Returns:
            bool: If Android at this address is up
        """
        host, _, port = serial.rpartition(':')
        if not port_open(host, int(port)):
            return False
        adb = AdbTCP(host=host, port=int(port))
        try:
            adb.connect()
            return adb.shell(ALIVE, timeout=10).stdout.strip() == b'1'
        except ADB_AUTH_ERRORS:
            raise NeedPlayerError(
                'adb_rejected', f'Device {serial} rejected the adb key, '
                                f'please allow USB debugging of this computer on the device') from None
        except ADB_RETRY_ERRORS + (AdbStreamClosed, OSError):
            return False
        finally:
            try:
                adb.disconnect()
            except Exception as e:
                logger.warning(f'Failed to disconnect {serial}: {type(e).__name__}: {e}')

    def emulator_start(self):
        """
        Open the emulator of the config, or open it again if it hangs, and connect to it

        Returns:
            bool: False if this device is no emulator APC may open: a phone, another computer, switched off

        Raises:
            EmulatorStartError: If it can not be done
        """
        if not self.emulator_may_start or not is_local(self.serial):
            return False
        wanted = revise_serial(self.config.Emulator_Serial) or 'auto'
        emulator = self.emulator_find(wanted)
        self.adb_disconnect()
        self.serial = self.emulator_starter.open(
            emulator, serial=wanted, minutes=self.emulator_setting('EmulatorStart_WaitMinutes'),
            restart_opened=self.emulator_setting('EmulatorStart_RestartOpened'))
        if self.serial != wanted:
            logger.info(f'Serial is {self.serial} now')
            if wanted == 'auto' and not self.emulator_chosen:
                # Like the one that was found running. An address of the player stays: the port may move back
                self.config.Emulator_Serial = self.serial
        for key in ('host_port', 'adb'):
            self.__dict__.pop(key, None)
        self.adb_connect()
        return True

    """
    Connection
    """

    @cached_property
    def adb(self) -> AdbTCP:
        host, port = self.host_port
        return AdbTCP(host=host, port=port)

    def adb_connect(self, tries=3):
        """
        Args:
            tries (int):

        Raises:
            EmulatorNotRunningError: If the device does not answer
            RequestHumanTakeover: If the device refused the adb key
        """
        for trial in range(tries):
            try:
                self.adb.connect()
                self.emulator_starter.is_up()
                return True
            except ADB_AUTH_ERRORS as e:
                logger.error(e)
                raise NeedPlayerError(
                    'adb_rejected', f'Device {self.serial} rejected the adb key, '
                                    f'please allow USB debugging of this computer on the device')
            except ADB_RETRY_ERRORS + (OSError,) as e:
                logger.warning(f'Failed to connect {self.serial}: {type(e).__name__}: {e}')
                time.sleep(1 + trial)
        raise EmulatorNotRunningError(f'Unable to connect to {self.serial}')

    def adb_disconnect(self):
        try:
            self.adb.disconnect()
        except Exception as e:
            logger.warning(f'Failed to disconnect {self.serial}: {type(e).__name__}: {e}')

    def adb_reconnect(self):
        logger.info(f'Reconnect {self.serial}')
        self.adb_disconnect()
        self.adb_connect()

    def adb_check(self):
        """
        A frozen emulator may still take the connection and give no answer after it

        Raises:
            EmulatorNotRunningError:
        """
        try:
            self.adb.shell(ALIVE, timeout=20)
        except ADB_RETRY_ERRORS + (AdbStreamClosed, OSError) as e:
            raise EmulatorNotRunningError(
                f'Device {self.serial} takes the connection but does not answer: {type(e).__name__}: {e}') from e

    """
    Commands
    """

    @retry
    def adb_shell(self, cmd, timeout=20):
        """
        Run a command and get its output as text

        Args:
            cmd (str | list[str]):
            timeout (int | float):

        Returns:
            str: stdout of the command
        """
        if not isinstance(cmd, str):
            cmd = ' '.join(cmd)
        result = self.adb.shell(cmd, timeout=timeout)
        return result.stdout.decode('utf-8', errors='replace')

    def adb_exec_out_once(self, cmd, timeout=20, patience=None):
        """
        Run a command and get its raw output, the bytes are never touched by a pty. One try

        Args:
            cmd (str):
            timeout (int | float):
            patience (int | float): Seconds after which on_blind() is called once, the output is waited for all the same

        Returns:
            bytes:
        """
        def receive(stream):
            if patience is None or patience >= timeout:
                return stream.recv_until_close(timeout=timeout)
            try:
                return stream.recv_until_close(timeout=patience)
            except AdbStreamTimeout:
                # What came so far stays in the stream
                self.on_blind()
                return stream.recv_until_close(timeout=timeout - patience)

        try:
            with self.adb.open_stream(f'exec:{cmd}') as stream:
                return receive(stream)
        except AdbStreamClosed:
            # exec service is missing on very old devices
            with self.adb.open_stream(f'shell:{cmd}') as stream:
                return receive(stream)

    def on_blind(self):
        """
        The picture of the game is late, nobody sees what is going on
        """
        pass

    @retry
    def adb_exec_out(self, cmd, timeout=20):
        """
        adb_exec_out_once() that reconnects and tries again
        """
        return self.adb_exec_out_once(cmd, timeout=timeout)

    def adb_shell_stream(self, cmd):
        """
        Start a long-lived command, the caller owns the stream and must close it

        Args:
            cmd (str):

        Returns:
            AdbStreamTCP:
        """
        return self.adb.open_stream(f'shell:{cmd}')

    def adb_push(self, data, remote, mode='755'):
        """
        Write a small file onto the device.
        The files APC pushes are a few KB, they go through the shell in base64 chunks.

        Args:
            data (bytes):
            remote (str): Remote filepath
            mode (str):
        """
        logger.info(f'Push {len(data)} bytes to {remote}')
        self.adb_shell(f'rm -f {remote}')
        chunk = 45000
        for start in range(0, len(data), chunk):
            text = base64.b64encode(data[start:start + chunk]).decode()
            self.adb_shell(f'echo {text} | base64 -d >> {remote}')
        self.adb_shell(f'chmod {mode} {remote}')
        size = self.adb_shell(f'stat -c %s {remote}').strip()
        if size != str(len(data)):
            raise RequestHumanTakeover(f'Failed to push {remote}, expect {len(data)} bytes but got "{size}"')

    """
    Device info
    """

    @cached_property
    def sdk_ver(self):
        return self.adb.sdk_ver

    def get_orientation(self):
        """
        Rotation of the display, 0 for the natural orientation

        Returns:
            int: 0, 1, 2, 3
        """
        output = self.adb_shell('dumpsys display | grep -E "mCurrentOrientation|orientation="')
        for pattern in (r'mCurrentOrientation=(\d)', r'orientation=(\d)'):
            res = re.search(pattern, output)
            if res:
                self.orientation = int(res.group(1))
                return self.orientation
        logger.warning('Unable to get orientation, assume 0')
        self.orientation = 0
        return 0

    orientation = 0
