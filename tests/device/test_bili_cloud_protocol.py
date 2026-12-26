"""Unit tests for native Bilibili Cloud Gaming protocol (`module/device/bili_cloud.py`)."""
from datetime import timedelta
from types import SimpleNamespace
from unittest.mock import patch

import cv2
import numpy as np
import pytest
from starlette.testclient import TestClient

from alasio.base.timer import getnow
from alasio.device.base import DeviceBase
from alasio.ext import env
from alasio.ext.path import PathStr
from alasio.ext.starapi.router import StarAPI
from module.device.bili_cloud import (
    BILI_FOREIGN_GAME_ID,
    BILI_SECRET_AES_IV,
    BILI_SECRET_AES_KEY,
    BilibiliCloudDevice,
    BiliCloudLoginSession,
    _select_haima_resolution,
    bili_sign_params,
    decrypt_bili_access_sec_key,
    encode_qr_matrix,
    generate_haima_ctoken,
    haima_aes_decrypt,
    haima_aes_encrypt,
    load_bili_token,
    render_qr_ascii,
    render_qr_login_jpeg,
)
from module.device.cloud_login import CloudLoginManager
from module.device.cloud_web import CloudWebDevice
from module.device.device import create_device
from module.gui import api as cloud_api
from Crypto.Cipher import AES
from Crypto.Util.Padding import pad


def _make_client():
    app = StarAPI()
    for r in cloud_api.get_routers():
        app.add_router('/api/mod/apc', r)
    return TestClient(app, backend='trio')


class TestBiliCloudCryptoAndQr:
    def test_qr_encoder_and_jpeg_roundtrip_via_opencv(self):
        url = 'https://passport.bilibili.com/x/passport-tv-login/h5/qrcode/auth?auth_code=0123456789abcdef0123456789abcdef'
        mat = encode_qr_matrix(url)
        assert len(mat) == len(mat[0])
        assert len(mat) >= 29

        jpeg = render_qr_login_jpeg(url, '请使用手机哔哩哔哩 App 扫码')
        img = cv2.imdecode(np.frombuffer(jpeg, dtype=np.uint8), cv2.IMREAD_COLOR)
        assert img is not None
        assert img.shape == (720, 1280, 3)

        decoded, _, _ = cv2.QRCodeDetector().detectAndDecode(img)
        assert decoded == url

        ascii_qr = render_qr_ascii(url)
        assert len(ascii_qr.splitlines()) > 10

    def test_bili_sign_and_aes_and_ctoken(self):
        signed = bili_sign_params({'local_id': '0', 'ts': '1700000000'}, appkey='k1', appsec='s1')
        assert signed['appkey'] == 'k1'
        assert len(signed['sign']) == 32

        # AES-192-CBC roundtrip for access_sec_key
        plain_key = '0123456789abcdef0123456789abcdef'
        cipher = AES.new(BILI_SECRET_AES_KEY, AES.MODE_CBC, BILI_SECRET_AES_IV)
        hex_ct = cipher.encrypt(pad(plain_key.encode('utf-8'), 16)).hex().upper()
        assert decrypt_bili_access_sec_key(hex_ct) == plain_key

        ctoken = generate_haima_ctoken(
            BILI_FOREIGN_GAME_ID, '123456', 'tok_abc', 'ak_id', 'bili', plain_key
        )
        assert len(ctoken) == 40
        assert all(c in '0123456789abcdef' for c in ctoken)

        # Haima AES-256-ECB roundtrip
        hkey = 'and0123456789012abcdefghijklmnop'
        enc = haima_aes_encrypt('{"code":0,"did":42}', hkey)
        assert haima_aes_decrypt(enc, hkey) == '{"code":0,"did":42}'

    def test_select_haima_resolution_tiers(self):
        cfg = {
            'resolutionInfo': [
                {'id': '1', 'bitRate': 6400000, 'frameRate': 60, 'close': '0'},
                {'id': '2', 'bitRate': 4400000, 'frameRate': 60, 'close': '0'},
                {'id': '3', 'bitRate': 3600000, 'frameRate': 30, 'close': '0'},
                {'id': '4', 'bitRate': 9900000, 'frameRate': 60, 'close': '1'},
            ]
        }
        assert _select_haima_resolution(cfg, quality='raw', fps=30) == ('1', 6400000, 30)
        assert _select_haima_resolution(cfg, quality='hd', fps=60) == ('2', 4400000, 60)
        assert _select_haima_resolution(cfg, quality='sd', fps=60) == ('3', 3600000, 30)


class TestBilibiliCloudDeviceAndTouch:
    def _make_dev(self, tmp_path, monkeypatch):
        monkeypatch.setattr(env, 'PROJECT_ROOT', PathStr(str(tmp_path)))
        cfg = SimpleNamespace(
            config_name='ut_bili',
            Game_Platform='cloud_web',
            CloudGame_Provider='bilibili',
            CloudGame_Quality='raw',
            CloudGame_Fps='30',
            CloudGame_IdleExit=True,
            Optimization_ScreenshotInterval=0.1,
            Optimization_CombatScreenshotInterval=0.3,
        )
        dev = create_device(cfg)
        assert isinstance(dev, BilibiliCloudDevice)
        return dev

    def test_create_device_dispatches_bilibili_native_protocol(self, tmp_path, monkeypatch):
        dev = self._make_dev(tmp_path, monkeypatch)
        assert dev.is_cloud_web is True
        assert dev.provider == 'bilibili'
        assert dev.package == BILI_FOREIGN_GAME_ID
        assert dev.browser_path == 'native-protocol'

    @pytest.mark.parametrize('seconds, setting, closed', [
        # The login takes longer than the wait
        (52, True, False), (170, True, False), (-1, True, False),
        (190, True, True), (3 * 3600, True, True), (None, True, True),
        (None, False, False), (3 * 3600, False, False)])
    @pytest.mark.parametrize('provider', ['bilibili', 'web'])
    def test_idle_exit(self, tmp_path, monkeypatch, provider, seconds, setting, closed):
        if provider == 'bilibili':
            dev = self._make_dev(tmp_path, monkeypatch)
            dev.config.CloudGame_IdleExit = setting
        else:
            dev = CloudWebDevice.__new__(CloudWebDevice)
            dev.config, dev._cdp = SimpleNamespace(CloudGame_IdleExit=setting), None
        stops = []
        dev.app_process_alive = lambda: True
        dev.app_stop = lambda: stops.append(1)
        monkeypatch.setattr(DeviceBase, 'on_idle', lambda self: None)
        dev.idle_until = None if seconds is None else getnow() + timedelta(seconds=seconds)
        dev.on_idle()
        assert bool(stops) is closed

    def test_multitouch_keyback_and_ime_formatting(self, tmp_path, monkeypatch):
        dev = self._make_dev(tmp_path, monkeypatch)
        sent: list[str] = []
        dev._send_input = lambda text: (sent.append(text), True)[1]

        b = dev.touch
        b.down(640, 360, contact=0).down(320, 180, contact=1).commit()
        b.move(704, 360, contact=0).commit()
        b.up(contact=0).commit()
        b.up(contact=1).commit()
        b.send()
        assert len(sent) == 5
        assert sent[0].startswith('mouse:1:0.5000,0.5000,')
        assert sent[0].endswith(':0:0:0')
        assert sent[1].startswith('mouse:1:0.2500,0.2500,')
        assert sent[1].endswith(':1:0,1:0')
        assert sent[2].startswith('mouse:3:0.5500,0.5000,')
        assert sent[2].endswith(':0:0,1:0')
        assert sent[3].startswith('mouse:2:0.5500,0.5000,')
        assert sent[3].endswith(':0:1:0')
        assert sent[4].startswith('mouse:2:0.2500,0.2500,')
        assert sent[4].endswith(':1:-1:0')

        sent.clear()
        dev.key_back()
        assert sent == ['keyDown:158', 'keyUp:158']

        sent.clear()
        dev.input_text('PROMILIA', clear=False)
        assert sent == ['textIM:PROMILIA', 'keyDown:13', 'keyUp:13']

    def test_device_config_binds_cloudgame_provider_and_custom_url(self):
        from module.device.config import DeviceConfig
        dc = DeviceConfig()
        assert dc.CloudGame_Provider == 'official'
        assert dc.CloudGame_CustomUrl == ''

    def test_cloud_sdk_init_and_init_login_handshake(self, tmp_path, monkeypatch):
        import base64
        import json
        from module.device.bili_cloud import BILI_CLOUD_RSA_PUBKEY, rsa_pkcs1_v15_encrypt_b64

        # 1. Pure-Python RSA PKCS#1 v1.5 encryption against Bilibili's 1024-bit SPKI public key
        ct1 = base64.b64decode(rsa_pkcs1_v15_encrypt_b64('0123456789abcdef', BILI_CLOUD_RSA_PUBKEY))
        ct2 = base64.b64decode(rsa_pkcs1_v15_encrypt_b64('0123456789abcdef', BILI_CLOUD_RSA_PUBKEY))
        assert len(ct1) == 128 and len(ct2) == 128
        assert ct1 != ct2  # fresh random PKCS#1 v1.5 padding each call

        # 2. Access WS PAY_TYPE app-message handshake: init -> rsa_key, initLogin -> login, pay -> ignored
        dev = self._make_dev(tmp_path, monkeypatch)
        sent_access = []
        dev._cid = '4385423356'
        dev._bili_mid = '87834187'
        dev._bili_access_key = 'mock_access_key_xyz'
        dev._bili_buvid = 'XYTESTBUVID123456'
        dev._access_ws = SimpleNamespace(is_open=True, send_text=lambda s: sent_access.append(json.loads(s)))

        dev._handle_cloud_app_message({'type': 'init'})
        assert len(sent_access) == 1
        env1 = sent_access[0]
        assert env1['from'] == '4385423356' and env1['to'] == 'm_4385423356'
        assert env1['type'] == 1 and env1['ack'] == 0 and env1['uid'] == '87834187'
        p1 = json.loads(env1['payload'])
        assert p1['type'] == 'rsa_key' and len(base64.b64decode(p1['data'])) == 128

        dev._handle_cloud_app_message({'type': 'initLogin'})
        assert len(sent_access) == 2
        p2 = json.loads(sent_access[1]['payload'])
        assert p2 == {
            'type': 'login',
            'bilibili_gamecenter_yyx_access_key': 'mock_access_key_xyz',
            'buvid': 'XYTESTBUVID123456',
            'bilibili_gamecenter_yyx_enable_pay': '0',
        }
        assert dev._cloud_login_sent is True

        # Safety invariant: payment requests from cloud instance are strictly ignored
        dev._handle_cloud_app_message({'type': 'pay', 'pay_type': '1', 'data': 'encrypted'})
        assert len(sent_access) == 2


class TestBiliCloudLoginFlow:
    def test_qr_login_session_and_api_endpoints_without_browser(self, tmp_path, monkeypatch):
        monkeypatch.setattr(env, 'PROJECT_ROOT', PathStr(str(tmp_path)))
        mgr = CloudLoginManager()
        monkeypatch.setattr(cloud_api, 'CLOUD_LOGIN_MANAGER', mgr)
        monkeypatch.setattr(
            cloud_api,
            '_read_config_cloud_settings',
            lambda _cfg: ('cloud_web', 'auto', 'bilibili', ''),
        )

        qr_url = 'https://passport.bilibili.com/x/passport-tv-login/h5/qrcode/auth?auth_code=testcode1234567890'
        poll_calls = {'n': 0}

        def fake_poll(_auth_code):
            poll_calls['n'] += 1
            if poll_calls['n'] == 1:
                return 'scanned', None
            return 'ok', {
                'mid': '87834187',
                'access_token': 'a' * 32,
                'refresh_token': 'r' * 32,
                'expires_in': 15552000,
                'obtained_at': 1796925000,
                'appkey': '783bbb7264451d82',
            }

        client = _make_client()
        with patch('module.device.bili_cloud.request_bili_tv_qr', return_value=('testcode1234567890', qr_url)), \
                patch('module.device.bili_cloud.poll_bili_tv_qr', side_effect=fake_poll), \
                patch(
                    'module.device.bili_cloud.BiliCloudApiClient.get_balance',
                    return_value={'available_seconds': 7200, 'game_pass_remain_period_text': '30天'},
                ):
            r_start = client.post('/api/mod/apc/cloud/login/start', json={'config': 'bili_ut', 'headless': True})
            assert r_start.status_code == 200
            body = r_start.json()
            assert body['provider'] == 'bilibili'
            assert body['state'] == 'ready'
            assert isinstance(mgr.get_session('bili_ut'), BiliCloudLoginSession)

            # Live screen returns a valid 1280x720 JPEG with the QR code
            r_scr = client.get('/api/mod/apc/cloud/screen?config=bili_ut')
            assert r_scr.status_code == 200
            assert r_scr.headers['content-type'] == 'image/jpeg'
            img = cv2.imdecode(np.frombuffer(r_scr.content, dtype=np.uint8), cv2.IMREAD_COLOR)
            decoded, _, _ = cv2.QRCodeDetector().detectAndDecode(img)
            assert decoded == qr_url

            # Poll 1: scanned
            sess = mgr.get_session('bili_ut')
            sess._last_poll_at = 0.0
            snap1 = sess.poll_login()
            assert snap1['state'] == 'ready'
            assert '确认' in snap1['message']

            # Poll 2: logged_in -> persists token & meta
            sess._last_poll_at = 0.0
            snap2 = sess.poll_login()
            assert snap2['state'] == 'logged_in'
            tok = load_bili_token('bili_ut')
            assert tok is not None and tok['mid'] == '87834187'

            # Verify endpoint refreshes metadata without spawning any browser
            r_ver = client.post('/api/mod/apc/cloud/verify', json={'config': 'bili_ut'})
            assert r_ver.status_code == 200
            ver_data = r_ver.json()
            assert ver_data['provider'] == 'bilibili'
            assert ver_data['meta']['logged_in'] is True
            assert ver_data['meta']['unlimited_card'] is True
            assert ver_data['meta']['unlimited_days'] == 30
            assert ver_data['meta']['free_minutes'] == 120
