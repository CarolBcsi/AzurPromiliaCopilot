"""
Unit tests for Bilibili Cloud Game dual-mode adaptation:
1. Android / Emulator Bilibili Cloud Game (`cn_bilibili_cloud` via `tv.danmaku.bili` 游戏中心「云试玩 / 秒玩」)
2. Web Cloud Game multi-provider support (`CloudGame.Provider = 'official' | 'bilibili' | 'custom'`)
"""
from types import SimpleNamespace

import numpy as np
import pytest

from module.base.button import ClickButton
from module.config.server import (
    BILIBILI_GAME_CENTER_DETAIL_URI,
    detect_server_from_package,
    is_bilibili_cloud_host_package,
)
from module.device.app_control import AppControl
from module.device.cloud_patch import (
    APC_RUNTIME_JS,
    BILIBILI_CLOUDGAME_URL,
    CLOUDGAME_URL,
    resolve_cloudgame_url,
)
from module.device.screenshot import Screenshot
from module.exception import RequestHumanTakeover
from tasks.login.login import Login


class _FakeBiliAdbDevice(Screenshot, AppControl):
    def __init__(self, package_cfg='auto', installed=(), focused='', custom_pkg=''):
        self.config = SimpleNamespace(
            Game_PackageName=package_cfg,
            Game_CustomPackage=custom_pkg,
            Optimization_ScreenshotInterval=0.2,
            Optimization_CombatScreenshotInterval=0.5,
            Emulator_ScreenshotMethod='ADB',
        )
        self._installed = list(installed)
        self._focused = focused
        self.commands = []
        self.clicked = []
        self.image = np.zeros((720, 1280, 3), dtype=np.uint8)

    def adb_shell(self, cmd, **kwargs):
        s = ' '.join(cmd) if isinstance(cmd, (list, tuple)) else str(cmd)
        self.commands.append(s)
        if 'pm list packages' in s:
            return '\n'.join(f'package:{p}' for p in self._installed)
        if 'dumpsys window' in s:
            if not self._focused:
                return ''
            return f'  mCurrentFocus=Window{{123 u0 {self._focused}/com.bilibili.MainActivity}}'
        if s.startswith('pidof '):
            pkg = s.split(' ', 1)[1].strip()
            return '4321' if pkg in self._installed else ''
        if 'bilibili://game_center/detail' in s:
            return 'Starting: Intent { act=android.intent.action.VIEW dat=bilibili://game_center/detail?id=111392 }'
        return ''

    def get_orientation(self):
        return 0

    def click(self, button, control_check=True):
        self.clicked.append(button)

    def stuck_record_clear(self):
        pass


class TestAndroidBilibiliCloudGame:
    def test_server_registry_and_host_detection(self):
        spec = detect_server_from_package('cn_bilibili_cloud')
        assert spec is not None and spec.id == 'cn_bilibili_cloud'
        assert detect_server_from_package('tv.danmaku.bili').id == 'cn_bilibili_cloud'
        assert is_bilibili_cloud_host_package('tv.danmaku.bili')
        assert is_bilibili_cloud_host_package('cn_bilibili_cloud')
        assert not is_bilibili_cloud_host_package('com.manjuu.promilia.bilibili')

    def test_auto_detect_does_not_conflict_when_native_apk_and_bili_video_app_coexist(self):
        dev = _FakeBiliAdbDevice(
            package_cfg='auto',
            installed=['com.manjuu.promilia', 'tv.danmaku.bili'],
            focused='com.manjuu.promilia',
        )
        assert dev.package == 'com.manjuu.promilia'
        assert dev.is_bilibili_cloud is False
        # In native APK mode, tv.danmaku.bili is NOT treated as the running game
        dev._focused = 'tv.danmaku.bili'
        assert dev.app_is_running() is False

    def test_auto_detect_falls_back_to_bilibili_cloud_when_no_native_apk_installed(self):
        dev = _FakeBiliAdbDevice(
            package_cfg='auto',
            installed=['tv.danmaku.bili'],
            focused='tv.danmaku.bili',
        )
        assert dev.package == 'tv.danmaku.bili'
        assert dev.is_bilibili_cloud is True
        assert dev.app_is_running() is True

    def test_explicit_cn_bilibili_cloud_launches_game_center_deeplink_and_allows_portrait_lobby(self):
        dev = _FakeBiliAdbDevice(
            package_cfg='cn_bilibili_cloud',
            installed=['com.manjuu.promilia', 'tv.danmaku.bili'],
            focused='tv.danmaku.bili',
        )
        assert dev.package == 'tv.danmaku.bili'
        assert dev.is_bilibili_cloud is True
        dev.app_start()
        assert any(BILIBILI_GAME_CENTER_DETAIL_URI in c for c in dev.commands)

        # Portrait 720x1280 Game Center lobby is accepted immediately without locking _screen_size_checked
        portrait_img = np.zeros((1280, 720, 3), dtype=np.uint8)
        assert dev.check_screen_size(portrait_img) is True
        assert dev._screen_size_checked is False

        # Once cloud stream enters 1280x720 landscape, _screen_size_checked locks True
        landscape_img = np.zeros((720, 1280, 3), dtype=np.uint8)
        assert dev.check_screen_size(landscape_img) is True
        assert dev._screen_size_checked is True

    def test_bilibili_cloud_lobby_clicks_trial_and_never_clicks_download_or_purchase(self, monkeypatch):
        dev = _FakeBiliAdbDevice(
            package_cfg='cn_bilibili_cloud',
            installed=['tv.danmaku.bili'],
            focused='tv.danmaku.bili',
        )
        # Portrait 720x1280 Bilibili Game Center detail screen with [下载 (30GB)] and [云试玩]
        dev.image = np.zeros((1280, 720, 3), dtype=np.uint8)
        login = Login(config=dev.config, device=dev)

        fake_rows = [
            SimpleNamespace(ocr_text='蓝色星原：旅谣', button=ClickButton((80, 300, 360, 350), name='TITLE')),
            SimpleNamespace(ocr_text='下载(28.5GB)', button=ClickButton((40, 1180, 440, 1245), name='DL_BTN')),
            SimpleNamespace(ocr_text='开通大会员畅玩', button=ClickButton((40, 1080, 360, 1130), name='VIP_BTN')),
            SimpleNamespace(ocr_text='云试玩', button=ClickButton((470, 1180, 680, 1245), name='CLOUD_BTN')),
        ]
        monkeypatch.setattr('tasks.login.login.Ocr.detect_and_ocr', lambda _self, _img: fake_rows)

        assert login.handle_bilibili_cloud_lobby() is True
        # Portrait tap goes through `adb shell input tap 575 1212` on CLOUD_BTN, never DL_BTN or VIP_BTN
        assert any('input tap 575 1212' in cmd for cmd in dev.commands)

    def test_bilibili_cloud_lobby_queue_and_out_of_time_safety(self, monkeypatch):
        dev = _FakeBiliAdbDevice(
            package_cfg='cn_bilibili_cloud',
            installed=['tv.danmaku.bili'],
            focused='tv.danmaku.bili',
        )
        login = Login(config=dev.config, device=dev)

        # Queue screen keeps alive and returns True with zero clicks
        q_rows = [
            SimpleNamespace(ocr_text='当前排队人数 42 人，预计等待 2 分钟', button=ClickButton((300, 320, 980, 370))),
        ]
        monkeypatch.setattr('tasks.login.login.Ocr.detect_and_ocr', lambda _self, _img: q_rows)
        assert login.handle_bilibili_cloud_lobby() is True
        assert not dev.clicked

        # Out of free trial time raises RequestHumanTakeover without clicking recharge
        out_rows = [
            SimpleNamespace(ocr_text='今日免费时长已用完', button=ClickButton((420, 280, 860, 330))),
            SimpleNamespace(ocr_text='购买时长', button=ClickButton((520, 420, 760, 470))),
        ]
        monkeypatch.setattr('tasks.login.login.Ocr.detect_and_ocr', lambda _self, _img: out_rows)
        with pytest.raises(RequestHumanTakeover):
            login.handle_bilibili_cloud_lobby()
        assert not dev.clicked


class TestWebCloudProviderResolution:
    def test_resolve_cloudgame_url_providers_and_scheme_guard(self):
        assert resolve_cloudgame_url('official', '') == ('official', CLOUDGAME_URL)
        assert resolve_cloudgame_url('bilibili', '') == ('bilibili', BILIBILI_CLOUDGAME_URL)
        assert resolve_cloudgame_url('bilibili', 'https://cg.bilibili.com/play/111392') == (
            'bilibili',
            'https://cg.bilibili.com/play/111392',
        )
        assert resolve_cloudgame_url('custom', 'https://cloud.example.com/promilia') == (
            'custom',
            'https://cloud.example.com/promilia',
        )
        with pytest.raises(ValueError):
            resolve_cloudgame_url('custom', '')
        with pytest.raises(ValueError):
            resolve_cloudgame_url('bilibili', 'javascript:alert(1)')
        assert 'DedeUserID=' in APC_RUNTIME_JS
        assert 'videoContentBox' in APC_RUNTIME_JS
        assert 'installSingleTabHook' in APC_RUNTIME_JS
