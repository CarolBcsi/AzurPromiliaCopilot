"""Unit tests for Bilibili (B服) & multi-channel package detection, SDK focus guard, and channel login."""
from types import SimpleNamespace

import pytest

from module.base.button import ClickButton
from module.config.server import (
    detect_server_from_package,
    is_channel_sdk_package,
    is_promilia_package,
)
from module.device.app_control import AppControl
from module.device.config import DeviceConfig
from module.exception import RequestHumanTakeover
from tasks.login.login import Login


def _ocr_row(text: str, box=(560, 460, 720, 510)):
    return SimpleNamespace(ocr_text=text, button=ClickButton(box, name=text))


def test_server_registry_detects_official_bilibili_and_all_cn_channels():
    assert detect_server_from_package('com.manjuu.promilia').id == 'cn_official'
    assert detect_server_from_package('com.manjuu.promilia.bilibili').id == 'cn_bilibili'
    assert detect_server_from_package('com.bilibili.promilia').id == 'cn_bilibili'
    assert detect_server_from_package('com.manjuu.promilia.huawei').id == 'cn_huawei'
    assert detect_server_from_package('com.manjuu.promilia.honor').id == 'cn_honor'
    assert detect_server_from_package('com.manjuu.promilia.mi').id == 'cn_xiaomi'
    assert detect_server_from_package('com.manjuu.promilia.nearme.gamecenter').id == 'cn_oppo'
    assert detect_server_from_package('com.manjuu.promilia.vivo').id == 'cn_vivo'
    assert detect_server_from_package('com.manjuu.promilia.uc').id == 'cn_aligames'
    assert detect_server_from_package('com.tencent.tmgp.manjuu.promilia').id == 'cn_ysdk'
    assert detect_server_from_package('com.manjuu.promilia.bytedance.gamecenter').id == 'cn_douyin'
    assert detect_server_from_package('com.manjuu.promilia.m4399').id == 'cn_m4399'
    # Unlisted OEM channel suffix still auto-detects cleanly as CN channel
    assert is_promilia_package('com.manjuu.promilia.meizu')
    assert detect_server_from_package('com.manjuu.promilia.meizu').id == 'cn_channel'
    assert not is_promilia_package('com.android.settings')


def test_app_control_auto_detects_bilibili_and_dual_install_foreground():
    dc = DeviceConfig()
    assert hasattr(dc, 'Game_CustomPackage')

    # 1. Single B服 package installed -> auto-detected zero-config
    app = AppControl.__new__(AppControl)
    app.config = SimpleNamespace(Game_PackageName='auto', Game_CustomPackage='')
    app.adb_shell = lambda cmd: 'package:com.android.shell\npackage:com.manjuu.promilia.bilibili\n'
    assert app.package == 'com.manjuu.promilia.bilibili'

    # 2. Both 官服 and B服 installed side-by-side -> locks onto foreground B服 automatically!
    app2 = AppControl.__new__(AppControl)
    app2.config = SimpleNamespace(Game_PackageName='auto', Game_CustomPackage='')
    app2.adb_shell = lambda cmd: (
        'package:com.manjuu.promilia\npackage:com.manjuu.promilia.bilibili\n'
        if 'pm list' in cmd
        else 'mCurrentFocus=Window{123 u0 com.manjuu.promilia.bilibili/com.unity3d.player.UnityPlayerActivity}'
    )
    assert app2.package == 'com.manjuu.promilia.bilibili'

    # 3. Custom channel package input
    app3 = AppControl.__new__(AppControl)
    app3.config = SimpleNamespace(Game_PackageName='custom', Game_CustomPackage='com.manjuu.promilia.lenovo')
    assert app3.package == 'com.manjuu.promilia.lenovo'


def test_channel_sdk_overlay_package_recognition():
    assert is_channel_sdk_package('tv.danmaku.bili')
    assert is_channel_sdk_package('com.bsgamesdk.sdk')
    assert is_channel_sdk_package('com.huawei.hwid')
    assert is_channel_sdk_package('com.xiaomi.gamecenter.sdk.service')
    assert is_channel_sdk_package('com.vivo.sdkplugin')
    assert not is_channel_sdk_package('com.manjuu.promilia.bilibili')


def test_bilibili_and_channel_sdk_login_modals():
    clicked = []
    swiped = []
    login = Login.__new__(Login)
    login.device = SimpleNamespace(
        click=lambda btn: clicked.append(btn),
        swipe=lambda a, b: swiped.append((a, b)),
    )

    # 1. Bilibili SDK User Agreement & Privacy Policy modal -> clicks 同意 (and checks box on retry)
    rows_agree = [
        _ocr_row('哔哩哔哩游戏用户协议与隐私政策', (420, 150, 860, 190)),
        _ocr_row('我已阅读并同意用户协议和隐私政策', (440, 430, 840, 460)),
        _ocr_row('不同意', (430, 500, 560, 545)),
        _ocr_row('同意', (700, 500, 840, 545)),
    ]
    assert login.handle_channel_sdk_login(rows=rows_agree) is True
    assert clicked[-1].area == (700, 500, 840, 545)

    # Second attempt ticks checkbox + scrolls before clicking 同意
    clicked.clear()
    assert login.handle_channel_sdk_login(rows=rows_agree) is True
    assert len(clicked) == 2 and clicked[0].name == 'SDK_AGREE_CHECKBOX'
    assert len(swiped) == 1

    # 2. Saved-account Bilibili SDK login card -> clicks 登录, never clicks 切换账号
    clicked.clear()
    rows_bili_saved = [
        _ocr_row('bilibili', (580, 150, 700, 190)),
        _ocr_row('欢迎回来，星原旅者', (490, 260, 790, 300)),
        _ocr_row('切换账号', (580, 520, 700, 555)),
        _ocr_row('登录', (480, 430, 800, 485)),
    ]
    assert login.handle_channel_sdk_login(rows=rows_bili_saved) is True
    assert len(clicked) == 1 and clicked[0].area == (480, 430, 800, 485)

    # 3. Payment / crystal dialog is strictly ignored by SDK handler
    clicked.clear()
    rows_pay = [
        _ocr_row('购买秘虹晶礼包', (500, 200, 780, 240)),
        _ocr_row('确认登录', (540, 460, 740, 510)),
    ]
    assert login.handle_channel_sdk_login(rows=rows_pay) is False
    assert clicked == []

    # 4. Signed-out SDK asking for phone/password raises RequestHumanTakeover after 4 checks
    rows_unauth = [
        _ocr_row('哔哩哔哩账号登录', (500, 160, 780, 200)),
        _ocr_row('请输入手机号', (450, 260, 750, 300)),
        _ocr_row('获取验证码', (760, 260, 880, 300)),
        _ocr_row('登录', (480, 430, 800, 485)),
    ]
    for _ in range(3):
        assert login.handle_channel_sdk_login(rows=rows_unauth) is False
    with pytest.raises(RequestHumanTakeover):
        login.handle_channel_sdk_login(rows=rows_unauth)

    # 5. Title-screen 开始旅程 OCR fallback taps LOGIN_START immediately and marks _login_start_clicked
    clicked.clear()
    login._login_start_clicked = False
    rows_title = [
        _ocr_row('371141.3371141', (10, 690, 260, 715)),
        _ocr_row('开始旅程', (580, 530, 700, 570)),
    ]
    assert login.handle_channel_sdk_login(rows=rows_title) is True
    assert login._login_start_clicked is True
    assert len(clicked) == 1 and clicked[0].name == 'LOGIN_START'

