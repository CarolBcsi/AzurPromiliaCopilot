"""
What the device of a config is, in a few words: the emulator, its Android, the screen, the renderer and the version of
the game. The same page may be drawn in another font on another device (#65 on 12-29), and nobody could say on which. It
is in the log of each start, in the first line of an error zip and in the feedback pack.

Nothing that names a player, a device or a computer: no address, no serial number, no account, no build number.
"""
import re

from alasio.adb.protocol.const import AdbStreamClosed
from alasio.logger import logger

from module.config.config_file import ConfigFile
from module.device.connection import ADB_RETRY_ERRORS
from module.device.emulator import is_local, port_of

# The usual ports of the emulators of this computer, as in connection.KNOWN_PORTS: a guess, a player may change them
PORT_EMULATORS = (
    (range(16384, 17408), 'MuMuPlayer12'),
    (range(7555, 7556), 'MuMuPlayer6'),
    (range(5555, 5683), 'LDPlayer / BlueStacks / redroid'),
    (range(62001, 62100), 'NoxPlayer'),
    (range(21503, 22504), 'MEmuPlayer'),
)
PROPS = ('ro.build.version.release', 'ro.build.version.sdk', 'ro.product.manufacturer', 'ro.product.model',
         'ro.hardware.egl')


def device_file(config):
    return ConfigFile(config, 'device')


def emulator_name(kind, serial):
    """
    Args:
        kind (str): EmulatorInfo.Emulator, 'auto' if the player does not say
        serial (str): host:port, only what its port says goes out

    Returns:
        str: 'MuMuPlayer12', '' for a phone or another computer
    """
    if kind and kind != 'auto':
        return kind
    if not is_local(serial) or not port_of(serial).isdigit():
        return ''
    port = int(port_of(serial))
    return next((f'{name} (port)' for ports, name in PORT_EMULATORS if port in ports), 'local, unknown port')


def parse_device(props, surface):
    """
    Args:
        props (str): Output of PROPS one a line, then of `wm size`, `wm density` and the version of the package
        surface (str): The line GLES of `dumpsys SurfaceFlinger`: 'GLES: Qualcomm, Adreno (TM) 640, OpenGL ES 3.2 ...'

    Returns:
        dict[str, str]: Of what is known
    """
    lines = [line.strip() for line in props.splitlines()]
    release, sdk, maker, model, egl = (lines + [''] * len(PROPS))[:len(PROPS)]
    out = {}
    if release:
        out['Android'] = f'{release} (SDK {sdk}) {maker} {model}'.strip()
    size = re.findall(r'(?:Physical|Override) size: *(\d+x\d+)', props)
    density = re.findall(r'(?:Physical|Override) density: *(\d+)', props)
    # The one set over the one of the display counts, it is the last
    screen = size[-1:] + [f'{dpi} dpi' for dpi in density[-1:]]
    if screen:
        out['Screen'] = ', '.join(screen)
    gles = re.search(r'GLES: *([^,\n]*), *([^,\n]*)(?:, *OpenGL ES[^\d\n]*(\d+\.\d+))?', surface)
    if gles:
        out['Renderer'] = f'{gles[2].strip() or gles[1].strip()}' + (f', OpenGL ES {gles[3]}' if gles[3] else '')
    elif egl:
        out['Renderer'] = egl
    version = re.search(r'versionName=(\S+)', props)
    if version:
        out['Game'] = version[1]
    return {key: value[:80] for key, value in out.items()}


def read_device(device):
    """
    Args:
        device (Device): On ADB

    Returns:
        dict[str, str]: 'Emulator', 'Android', 'Screen', 'Renderer', 'Game', of what the device tells
    """
    def shell(command):
        # One try: nothing depends on it, and a device that hangs is found by the next screenshot
        try:
            return device.adb.shell(command, timeout=10).stdout.decode('utf-8', errors='replace')
        except ADB_RETRY_ERRORS + (AdbStreamClosed, OSError) as e:
            logger.warning(f'The device does not tell what it is: {type(e).__name__}')
            return ''

    out = {}
    emulator = emulator_name(device.emulator_setting('EmulatorInfo_Emulator'), device.serial)
    if emulator:
        out['Emulator'] = emulator
    commands = [f'getprop {prop}' for prop in PROPS]
    commands += ['wm size', 'wm density', f'dumpsys package {device.package} | grep versionName']
    props = shell('; '.join(commands))
    if props:
        out.update(parse_device(props, shell('dumpsys SurfaceFlinger | grep GLES')))
    return out


def device_line(device):
    """
    Returns:
        str: 'MuMuPlayer12 (port) | Android 12 (SDK 32) Xiaomi 13 | 1280x720, 240 dpi | Adreno (TM) 640, OpenGL ES 3.2 |
            Game 1.2.0', '' for a cloud game
    """
    info = getattr(device, 'device_info', None) or {}
    return ' | '.join(f'{key} {value}' if key in ('Android', 'Game') else value for key, value in info.items())


def device_info_save(config, device):
    """
    At the start of the scheduler: into the log, and kept for the feedback pack, which runs without a device
    """
    line = device_line(device)
    if line:
        logger.attr('Device', line)
        device_file(config).save(device.device_info)


def device_info_load(config):
    """
    Returns:
        dict[str, str]: Of the last start, {} on a cloud game or before the first one
    """
    return {key: str(value) for key, value in device_file(config).load().items() if key != 'version'}
