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


class TestHaimaTransferDirectChannel:
    def _make_dev(self, tmp_path, monkeypatch):
        monkeypatch.setattr(env, 'PROJECT_ROOT', PathStr(str(tmp_path)))
        cfg = SimpleNamespace(
            config_name='ut_bili_transfer',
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
        dev._cid = '4385423356'
        dev._bili_mid = '87834187'
        dev._bili_access_key = 'mock_access_key_xyz'
        dev._bili_buvid = 'XYTESTBUVID123456'
        dev._running = True
        return dev

    def test_transfer_handshake_routes_sso_over_direct_channel_despite_single_bind_dead_access_ws(
        self, tmp_path, monkeypatch
    ):
        import json
        import module.device.bili_cloud as bili

        dev = self._make_dev(tmp_path, monkeypatch)
        logs: list[str] = []
        for lvl in ('info', 'warning', 'error'):
            monkeypatch.setattr(bili.logger, lvl, lambda msg, *_: logs.append(str(msg)))

        # Dead single-bind Access WS: receives OP 5 + single bind + init/initLogin, but blackholes outgoing frames
        access_sent: list[dict] = []
        transfer_sent: list[dict] = []
        opened_urls: list[str] = []

        op5_env = {
            'type': 2,
            'payload': json.dumps({
                'operation': 5,
                'data': {
                    'videoUrl': 'rtmp://video.invalid/live/s1',
                    'inputUrl': 'wss://inst.invalid/input?tok=in_secret',
                    'screenUrl': 'wss://inst.invalid/screen?stoken=scr_secret',
                },
            }),
        }
        bind_env = {'status': 'MSG_SDK_WS_CONNECTED_BIND', 'from': f'm_{dev._cid}', 'to': dev._cid}
        access_queue = [json.dumps(op5_env), json.dumps(bind_env)]

        class FakeAccessWS:
            is_open = True
            peer = '10.0.0.1'

            def send_text(self, s):
                access_sent.append(json.loads(s))

            def send_ping(self):
                pass

            def recv_text(self, timeout=2.0):
                if access_queue:
                    return access_queue.pop(0)
                dev._stop_event.set()
                return ''

        transfer_queue = [
            json.dumps({'hm_sys_config_channelType_ability': 1}),
            json.dumps({
                'from': f'm_{dev._cid}', 'to': dev._cid, 'mid': '1', 'type': 1, 'ack': 0,
                'payload': json.dumps({'type': 'init'}),
            }),
            json.dumps({
                'from': f'm_{dev._cid}', 'to': dev._cid, 'mid': '2', 'type': 1, 'ack': 0,
                'payload': json.dumps({'type': 'initLogin'}),
            }),
        ]

        class FakeTransferWS:
            is_open = True
            peer = '10.0.0.2'

            def __init__(self, url, timeout=10.0):
                opened_urls.append(url)

            def send_text(self, s):
                obj = json.loads(s)
                transfer_sent.append(obj)
                if obj.get('type') == 1 and not obj.get('ack'):
                    transfer_queue.insert(0, json.dumps({**obj, 'from': f'm_{dev._cid}', 'ack': 1}))
                    inner = json.loads(obj['payload'])
                    if inner.get('type') == 'login':
                        transfer_queue.append(json.dumps({
                            'from': f'm_{dev._cid}', 'to': dev._cid, 'mid': '3', 'type': 1, 'ack': 0,
                            'payload': json.dumps({'type': 'login'}),
                        }))

            def send_ping(self):
                pass

            def close(self):
                self.is_open = False

            def recv_text(self, timeout=2.0):
                if transfer_queue:
                    return transfer_queue.pop(0)
                dev._stop_event.set()
                return None

        monkeypatch.setattr(bili, '_HaimaWS', FakeTransferWS)
        monkeypatch.setattr(bili.threading, 'Thread', lambda target, args=(), **kw: SimpleNamespace(
            start=lambda: None, _target=target, _args=args
        ))

        dev._access_ws = FakeAccessWS()
        dev._access_ws_loop()
        assert dev._screen_url == 'wss://inst.invalid/screen?stoken=scr_secret'
        assert dev._stream_ready_event.is_set()
        assert dev._cloud_sdk_bind_count == 1

        dev._stop_event.clear()
        assert dev._connect_transfer_ws() is True
        assert len(opened_urls) == 1
        assert opened_urls[0].startswith('wss://inst.invalid/screen?stoken=scr_secret&proto=1&act=1&cli=s_')

        # Run the Transfer WS loop synchronously
        dev._transfer_ws_loop(dev._transfer_ws)

        # Handshake + rsa_key + login all went over direct Transfer WS, zero PAY_TYPE sent on dead Access WS
        assert transfer_sent[0] == {'hm_sys_config_channelType_ability': 1}
        assert transfer_sent[1] == {'hm_sys_config_channelType': 2}
        pay_types = [json.loads(m['payload'])['type'] for m in transfer_sent if m.get('type') == 1]
        assert pay_types == ['rsa_key', 'login']
        assert access_sent == []
        assert dev._transfer_active is True
        assert dev._cloud_sso_confirmed is True

        # Single-bind machine with active Transfer channel is treated as healthy (not killed after 1.5 s)
        dev._cloud_sso_confirmed = False
        assert dev._cloud_sso_dead(dev._cloud_sdk_first_bind_ts + 2.5, dev._cloud_sdk_first_bind_ts - 10.0) == ''

        facts = dev._cloud_sso_facts()
        assert 'transfer=active' in facts
        full_log = '\n'.join(logs) + '\n' + facts
        assert 'scr_secret' not in full_log and dev._cid not in full_log

    def test_transfer_raw_payload_notify_toggle_and_auto_reconnect(self, tmp_path, monkeypatch):
        import json
        import module.device.bili_cloud as bili

        dev = self._make_dev(tmp_path, monkeypatch)
        dev._screen_url = 'wss://inst.invalid/screen?stoken=s1'
        access_sent: list[dict] = []
        dev._access_ws = SimpleNamespace(
            is_open=True, send_text=lambda s: access_sent.append(json.loads(s))
        )

        # Two socket lifetimes: first drops (None), second delivers disconnected -> connected -> raw init/login
        scripts = [
            [json.dumps({'hm_sys_config_notify': 'disconnected', 'cli': 's_1'}), None],
            [
                json.dumps({'hm_sys_config_notify': 'connected', 'cli': 's_1'}),
                json.dumps({'type': 'init'}),
                json.dumps({'type': 'login'}),
            ],
        ]
        instances: list = []

        class ReconnectWS:
            peer = '10.0.0.9'

            def __init__(self, url, timeout=10.0):
                self.is_open = True
                self.sent: list[dict] = []
                self.queue = list(scripts[len(instances)])
                instances.append(self)

            def send_text(self, s):
                self.sent.append(json.loads(s))

            def send_ping(self):
                pass

            def close(self):
                self.is_open = False

            def recv_text(self, timeout=2.0):
                if self.queue:
                    item = self.queue.pop(0)
                    if item is None:
                        self.is_open = False
                    return item
                dev._stop_event.set()
                return None

        monkeypatch.setattr(bili, '_HaimaWS', ReconnectWS)
        monkeypatch.setattr(bili, 'CLOUD_TRANSFER_RECONNECT_PAUSE', 0.0)
        monkeypatch.setattr(bili.threading, 'Thread', lambda target, args=(), **kw: SimpleNamespace(
            start=lambda: None
        ))

        assert dev._connect_transfer_ws() is True
        dev._transfer_ws_loop(dev._transfer_ws)

        assert len(instances) == 2
        assert instances[0].sent[0] == {'hm_sys_config_channelType_ability': 1}
        assert instances[1].sent[0] == {'hm_sys_config_channelType_ability': 1}
        assert json.loads(instances[1].sent[1]['payload'])['type'] == 'rsa_key'
        assert access_sent == []
        assert dev._cloud_sso_confirmed is True
        assert dev._terminated_reason == ''

    def test_message_manager_2s_resend_and_ack_cancellation(self, tmp_path, monkeypatch):
        import json
        import module.device.bili_cloud as bili

        clock = SimpleNamespace(now=100.0)
        monkeypatch.setattr(bili, 'time', SimpleNamespace(monotonic=lambda: clock.now, time=lambda: clock.now))

        dev = self._make_dev(tmp_path, monkeypatch)
        access_sent: list[dict] = []
        transfer_sent: list[dict] = []
        dev._access_ws = SimpleNamespace(is_open=True, send_text=lambda s: access_sent.append(json.loads(s)))
        dev._transfer_ws = SimpleNamespace(is_open=True, send_text=lambda s: transfer_sent.append(json.loads(s)))

        # Sent initially on Access WS before Transfer handshake finishes
        dev._handle_cloud_app_message({'type': 'init'}, wait_rsa_ack=True)
        assert len(access_sent) == 1 and len(transfer_sent) == 0
        mid = access_sent[0]['mid']

        # Before 2.0 s: no resend
        clock.now = 101.5
        dev._flush_cloud_sdk_timers()
        assert len(access_sent) == 1 and len(transfer_sent) == 0

        # Transfer becomes active -> 2.0 s retry delivers exact same mid over Transfer WS!
        dev._transfer_active = True
        clock.now = 102.1
        dev._flush_cloud_sdk_timers()
        assert len(transfer_sent) == 1 and transfer_sent[0]['mid'] == mid

        # Receiving ack=1 cancels remaining retries
        bili._process_pay_envelope(
            dev, {'mid': mid, 'ack': 1, 'type': 1, 'from': f'm_{dev._cid}'}, {'type': 'rsa_key'}, via='transfer'
        )
        clock.now = 105.0
        dev._flush_cloud_sdk_timers()
        assert len(transfer_sent) == 1

    def test_haima_access_ws_authentic_operation_codes(self, tmp_path, monkeypatch):
        import json
        from module.exception import GameMaintenanceError, OtherDeviceError, session_terminated

        dev = self._make_dev(tmp_path, monkeypatch)
        # op=6 (QUEUE), op=18 (GAME_CRASH), op=19 (GAME_RESTART), op=4 without finishByServer MUST NOT terminate!
        events = [
            {'type': 2, 'payload': json.dumps({'operation': 6, 'data': {'index': 7, 'time': '20s'}})},
            {'type': 2, 'payload': json.dumps({'operation': 18, 'msg': 'crash'})},
            {'type': 2, 'payload': json.dumps({'operation': 19, 'msg': 'restart'})},
            {'type': 2, 'payload': json.dumps({'operation': 4, 'data': {'finishTip': '5 min left'}})},
        ]

        class QueueWS:
            is_open = True

            def send_ping(self):
                pass

            def recv_text(self, timeout=2.0):
                if events:
                    return json.dumps(events.pop(0))
                dev._stop_event.set()
                return ''

        dev._access_ws = QueueWS()
        dev._access_ws_loop()
        assert dev._queue_index == 7 and dev._queue_eta == '20s'
        assert dev._terminated_reason == ''

        # op=21 -> OtherDeviceError, op=16 -> GameMaintenanceError, op=58 -> stateChangeReason, op=4 finishByServer=True
        for payload_obj, expected_exc, expected_substr in (
            ({'operation': 21}, OtherDeviceError, '其他设备'),
            ({'operation': 16}, GameMaintenanceError, '维护'),
            ({'operation': 58, 'data': {'stateChangeReason': 'openapi_released'}}, Exception, 'openapi_released'),
            ({'operation': 4, 'data': {'finishByServer': True, 'finishTip': '时长结束'}}, Exception, '时长结束'),
        ):
            dev._stop_event.clear()
            dev._terminated_reason = ''
            term_events = [{'type': 2, 'payload': json.dumps(payload_obj)}]
            dev._access_ws = SimpleNamespace(
                is_open=True,
                send_ping=lambda: None,
                recv_text=lambda timeout=2.0, q=term_events: json.dumps(q.pop(0)) if q else None,
            )
            dev._access_ws_loop()
            assert expected_substr in dev._terminated_reason
            assert isinstance(session_terminated('terminated', dev._terminated_reason), expected_exc)

    def test_empty_payload_ack_and_repair_order(self, tmp_path, monkeypatch):
        import json

        dev = self._make_dev(tmp_path, monkeypatch)
        transfer_sent: list[dict] = []

        # 1. Empty-payload ack=1 on Transfer WS flushes pending initLogin immediately and clears retry queue
        queue = [
            json.dumps({
                'from': f'm_{dev._cid}', 'to': dev._cid, 'mid': '10', 'type': 1, 'ack': 0,
                'payload': json.dumps({'type': 'init'}),
            }),
            json.dumps({
                'from': f'm_{dev._cid}', 'to': dev._cid, 'mid': '11', 'type': 1, 'ack': 0,
                'payload': json.dumps({'type': 'initLogin'}),
            }),
        ]

        class AckNoPayloadWS:
            is_open = True
            peer = '10.0.0.5'

            def send_text(self, s):
                msg = json.loads(s)
                transfer_sent.append(msg)
                inner = json.loads(msg['payload'])
                if inner['type'] == 'rsa_key':
                    # Container echoes ack=1 with NO payload field
                    queue.append(json.dumps({'mid': msg['mid'], 'type': 1, 'ack': 1}))
                elif inner['type'] == 'login':
                    queue.append(json.dumps({'mid': msg['mid'], 'type': 1, 'ack': 1, 'payload': ''}))

            def send_ping(self):
                pass

            def recv_text(self, timeout=2.0):
                if queue:
                    return queue.pop(0)
                dev._stop_event.set()
                return None

        dev._transfer_ws = AckNoPayloadWS()
        dev._transfer_active = True
        dev._transfer_ws_loop(dev._transfer_ws)
        assert [json.loads(m['payload'])['type'] for m in transfer_sent] == ['rsa_key', 'login']
        assert dev._rsa_key_acked is True
        assert dev._pending_out_messages == {}

        # 2. _repair_restarted_game reconnects Access WS (which resets channel state) BEFORE connecting Transfer WS
        dev._stop_event.clear()
        dev._screen_url = 'wss://inst.invalid/screen?stoken=s2'
        order: list[str] = []
        monkeypatch.setattr(dev, '_reconnect_access_ws', lambda: (order.append('access'), dev._reset_cloud_channel()))
        monkeypatch.setattr(
            dev, '_connect_transfer_ws', lambda: (order.append('transfer'), setattr(dev, '_transfer_bind_count', 1))
        )
        dev._restart_repair = ''
        dev._repair_restarted_game('init_unanswered')
        assert order == ['access', 'transfer']
        assert dev._transfer_bind_count == 1
