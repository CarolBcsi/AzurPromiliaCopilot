"""What the log and the feedback pack say about the device, and what they must not"""
from types import SimpleNamespace

import pytest
from alasio.adb.protocol.const import AdbStreamTimeout

from module.config.config import Config
from module.device import device_info as module
from module.device.app_control import AppControl
from module.device.device_info import device_info_load, device_info_save, device_line, emulator_name, parse_device
from module.error_zip import error_header

PROPS = """12
32
Xiaomi
2210132C
mali
Physical size: 720x1280
Override size: 1280x720
Physical density: 320
Override density: 240
    versionName=1.2.3
"""
SURFACE = 'GLES: Qualcomm, Adreno (TM) 640, OpenGL ES 3.2 V@0502.0 (GIT@1234567890)\n'
SERIAL = '192.168.77.5:5555'


def device(shell, serial='127.0.0.1:16416'):
    out = AppControl.__new__(AppControl)
    out.serial = serial
    out.config = SimpleNamespace(EmulatorInfo_Emulator='auto')
    out.__dict__['package'] = 'com.manjuu.promilia'
    out.__dict__['adb'] = SimpleNamespace(shell=shell)
    return out


def answers(command, timeout):
    text = SURFACE if 'SurfaceFlinger' in command else PROPS
    return SimpleNamespace(stdout=text.encode())


def test_line():
    assert device_line(device(answers)) == (
        'MuMuPlayer12 (port) | Android 12 (SDK 32) Xiaomi 2210132C | 1280x720, 240 dpi | '
        'Adreno (TM) 640, OpenGL ES 3.2 | Game 1.2.3')


def test_nothing_personal():
    asked = []
    line = device_line(device(lambda command, timeout: asked.append(command) or answers(command, timeout), SERIAL))
    # A phone or another computer: no emulator, and no address
    assert line.startswith('Android 12') and '192' not in line and '16416' not in line
    for private in ('serialno', 'android_id', 'fingerprint', 'device_name', 'account', 'ip ', 'hostname'):
        assert not any(private in command for command in asked)


def test_no_answer():
    # It must not cost the start of the scheduler, nor ask five times
    asked = []

    def shell(command, timeout):
        asked.append(command)
        raise AdbStreamTimeout('no answer')
    assert device_line(device(shell)) == 'MuMuPlayer12 (port)' and len(asked) == 1
    assert device_line(SimpleNamespace()) == ''


@pytest.mark.parametrize('kind, serial, name', [
    ('LDPlayer9', '127.0.0.1:5555', 'LDPlayer9'), ('auto', '127.0.0.1:5555', 'LDPlayer / BlueStacks / redroid (port)'),
    ('auto', '127.0.0.1:40000', 'local, unknown port'), (None, SERIAL, ''), ('auto', 'auto', '')])
def test_emulator(kind, serial, name):
    assert emulator_name(kind, serial) == name


def test_what_is_missing_is_left_out():
    assert parse_device('\n\n\n\n\n', '') == {}
    assert parse_device('9\n28\nx\ny\nemulation\n', '') == {'Android': '9 (SDK 28) x y', 'Renderer': 'emulation'}
    nvidia = 'GLES: Google (NVIDIA), Android Emulator OpenGL ES Translator (GeForce RTX 3060), OpenGL ES 3.1\n'
    assert parse_device('', nvidia) == {
        'Renderer': 'Android Emulator OpenGL ES Translator (GeForce RTX 3060), OpenGL ES 3.1'}


def test_kept_for_the_feedback_pack(tmp_path, monkeypatch):
    from tasks.tool.feedback import FeedbackPack
    file = module.ConfigFile
    monkeypatch.setattr(module, 'ConfigFile', lambda config, name: file(config, name, folder=str(tmp_path)))
    config = Config('template', task='FeedbackPack')
    assert device_info_load(config) == {} and 'Android' not in FeedbackPack(config).environment()
    phone = device(answers)
    device_info_save(config, phone)
    info = FeedbackPack(config).environment()
    assert info['Android'] == '12 (SDK 32) Xiaomi 2210132C' and info['Renderer'].startswith('Adreno')
    assert info['Screen'] == '1280x720, 240 dpi' and info['Game'] == '1.2.3'
    assert 'version' not in info
    assert 'Xiaomi' in FeedbackPack(config).issue_url('zh-CN')
    # The first line of an error zip
    assert error_header(config, phone).endswith(' | ' + device_line(phone))
    # A cloud game tells nothing and does not wipe it
    device_info_save(config, SimpleNamespace())
    assert device_info_load(config)['Game'] == '1.2.3'
