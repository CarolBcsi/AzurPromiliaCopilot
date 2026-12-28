"""Unit tests for Web Cloud Game device layer (CDP patcher, touch parser, browser discovery, factory)."""
from unittest.mock import MagicMock, patch

import pytest

from module.device.browser import (
    ChromiumProcess,
    _clean_browser_env,
    clear_session_profile,
    cloud_profile_dir,
    find_chromium,
    read_session_meta,
    resolve_browser_candidates,
    write_session_meta,
)
from module.device.cloud_patch import DEFAULT_CMDLINE_SUFFIX, mask_uid, patch_cloudgame_js
from module.device.cloud_web import _parse_touch_commands
from module.device.config import DeviceConfig
from module.device.control import TouchBuilder
from module.device.device import create_device
from module.exception import (
    GameMaintenanceError, GameNotRunningError, NeedPlayerError, RequestHumanTakeover, TaskStop)


class TestCloudPatch:
    def test_patch_synthetic_bundle_all_anchors(self):
        js = (
            'function qie(e){let t=`--mj-cloud-bootstrap-v1 `;try{let n={a:1};'
            'return t+P_.encode(JSON.stringify(n),!0).trim()}catch{return``}}'
            'function hZ(){let e={lockPoint:!0,mouseShortcut:null};let a=new window.WelinkCloudGame(e);return a}'
            'var Rg={bitrateLevel:`uhd`,remoteImeOpen:!1,fatalError:null},H=Dg((e,t)=>({...Rg}));'
            'var Z_={sessionTerminated:!1,sessionTerminateMsg:``},Q_=C(e=>({...Z_}));'
            'var ev={profile:null,unlimitedCard:null,time:null},tv=C(e=>({...ev}));'
            'var K_=C(e=>({setStatus:t=>e({status:t}),setDispatchParams:t=>e({d:t})}));'
            'async function KX(){try{$Y.exitGame()}catch{}}'
            'async function qX(){await KX(),UX()}'
        )
        patched, status = patch_cloudgame_js(js)
        assert all(status.values()), status
        assert DEFAULT_CMDLINE_SUFFIX in patched
        assert 'lockPoint:!1,envType:`mobile`,mouseShortcut:null' in patched
        assert 'let a=window.__apcWlcg=(window.__apcBridge&&window.__apcBridge.prepareWlcg?' in patched
        assert 'prepareWlcg(new window.WelinkCloudGame(e)):new window.WelinkCloudGame(e))' in patched
        assert 'window.__apcCleanExit=qX;' in patched
        assert 'H=window.__apcPlayStore=' in patched
        assert 'Q_=window.__apcTermStore=' in patched
        assert 'tv=window.__apcAssetStore=' in patched
        assert 'K_=window.__apcSessionStore=' in patched

    def test_mask_uid(self):
        assert mask_uid('') == ''
        assert mask_uid('12345') == '12***'
        assert mask_uid('p-900123456') == 'p-90***456'


class TestTouchParser:
    def test_multi_contact_segments(self):
        fake = MagicMock()
        b = TouchBuilder(fake, contact=1)
        b.down(200, 533).commit().wait(30)
        b.move(260, 500).commit().wait(15)
        b.down(1075, 402, contact=2).commit().wait(40)
        b.up(contact=2).commit()
        b.up(contact=1).commit()

        segs = _parse_touch_commands(b.commands)
        assert segs == [
            ('batch', [('d', 1, 200, 533)]),
            ('wait', 30),
            ('batch', [('m', 1, 260, 500)]),
            ('wait', 15),
            ('batch', [('d', 2, 1075, 402)]),
            ('wait', 40),
            ('batch', [('u', 2)]),
            ('batch', [('u', 1)]),
        ]

    def test_builder_dispatches_touch_send_first(self):
        called = []

        class CloudFake:
            def touch_send(self, builder):
                called.append(('touch_send', list(builder.commands)))

        b = TouchBuilder(CloudFake(), contact=0)
        b.down(10, 20).commit().send()
        assert called == [('touch_send', ['d 0 10 20 100\n', 'c\n'])]


class TestBrowserAndMeta:
    def test_session_meta_roundtrip_and_clear(self, tmp_path, monkeypatch):
        from alasio.ext import env

        monkeypatch.setattr(env, 'PROJECT_ROOT', tmp_path)
        pdir = cloud_profile_dir('test_cfg')
        assert str(tmp_path) in pdir
        assert read_session_meta('test_cfg') == {'logged_in': False}

        write_session_meta('test_cfg', {'logged_in': True, 'uid_masked': 'p-90***456', 'free_minutes': 600})
        meta = read_session_meta('test_cfg')
        assert meta['logged_in'] is True
        assert meta['uid_masked'] == 'p-90***456'
        assert meta['free_minutes'] == 600

        clear_session_profile('test_cfg')
        assert read_session_meta('test_cfg') == {'logged_in': False}

    def test_find_chromium_missing_configured_raises(self):
        with pytest.raises(RequestHumanTakeover):
            find_chromium('/nonexistent/path/to/chrome-binary')

    def test_create_device_dispatch(self):
        cfg = DeviceConfig()
        assert 'Game_Platform' in cfg._device_bind_keys
        assert 'Game_PackageName' in cfg._device_bind_keys
        assert 'CloudGame_Quality' in cfg._device_bind_keys
        assert 'CloudGame_Headless' in cfg._device_bind_keys
        object.__setattr__(cfg, 'Game_Platform', 'cloud_web')
        with patch('module.device.cloud_web.CloudWebDevice', return_value='CLOUD_DEV') as mock_cloud:
            assert create_device(cfg) == 'CLOUD_DEV'
            mock_cloud.assert_called_once_with(cfg)

    def test_chromium_launch_args_windows_safe(self, tmp_path, monkeypatch):
        import module.device.browser as browser_mod

        proc = ChromiumProcess('/usr/bin/chrome', str(tmp_path / 'prof'), headless=True)
        proc.port = 19222
        args = proc._build_args()
        assert '--remote-debugging-port=19222' in args
        assert '--remote-allow-origins=*' in args
        assert '--disable-background-mode' in args
        assert '--no-service-autorun' in args
        assert '--headless=new' in args
        assert '--renderer-process-limit=2' in args
        assert '--num-raster-threads=2' in args
        assert '--js-flags=--max-old-space-size=768' in args
        assert '--disable-crash-reporter' in args
        assert not any(a.startswith('--remote-debugging-address') for a in args)
        feat = next(a for a in args if a.startswith('--disable-features='))
        assert 'msEdgeStartupBoost' in feat
        assert 'CalculateNativeWinOcclusion' in feat

        monkeypatch.setattr(browser_mod.platform, 'system', lambda: 'Windows')
        win_args = proc._build_args()
        assert '--disable-accelerated-video-decode' in win_args

    def test_clean_browser_env_strips_electron_vars(self, monkeypatch):
        monkeypatch.setenv('ELECTRON_RUN_AS_NODE', '1')
        monkeypatch.setenv('ELECTRON_CUSTOM_FLAG', 'yes')
        monkeypatch.setenv('CHROME_CRASHPAD_PIPE_NAME', '\\\\.\\pipe\\crashpad')
        monkeypatch.setenv('NODE_OPTIONS', '--max-old-space-size=4096')
        monkeypatch.setenv('APC_KEEP_ME', 'ok')
        cleaned = _clean_browser_env()
        assert 'ELECTRON_RUN_AS_NODE' not in cleaned
        assert 'ELECTRON_CUSTOM_FLAG' not in cleaned
        assert 'CHROME_CRASHPAD_PIPE_NAME' not in cleaned
        assert 'NODE_OPTIONS' not in cleaned
        assert cleaned['APC_KEEP_ME'] == 'ok'
        import module.device.browser as browser_mod
        monkeypatch.setattr(browser_mod.platform, 'system', lambda: 'Linux')
        headless_linux_env = _clean_browser_env(headless=True)
        assert headless_linux_env['DBUS_SESSION_BUS_ADDRESS'] == 'disabled:'

    def test_windows_launcher_code0_handoff_succeeds(self, tmp_path, monkeypatch):
        import module.device.browser as browser_mod

        proc = ChromiumProcess('C:\\chrome.exe', str(tmp_path / 'prof'), headless=False)
        proc.port = 29222
        fake_popen = MagicMock()
        fake_popen.poll.return_value = 0
        fake_popen.returncode = 0
        proc.proc = fake_popen

        monkeypatch.setattr(browser_mod.os, 'name', 'nt')
        monkeypatch.setattr(browser_mod, '_read_devtools_active_port', lambda _: None)
        monkeypatch.setattr(browser_mod, '_find_profile_owner_pid_windows', lambda _: 43210)
        monkeypatch.setattr(browser_mod, '_is_pid_alive', lambda pid: pid == 43210)

        calls = {'n': 0}

        def fake_query(opener, port):
            calls['n'] += 1
            if calls['n'] < 2:
                return None, OSError('port not ready')
            return 'ws://127.0.0.1:29222/devtools/page/ABC', None

        monkeypatch.setattr(proc, '_query_page_ws_url', fake_query)
        ws = proc.wait_page_ws_url(timeout=5.0)
        assert ws == 'ws://127.0.0.1:29222/devtools/page/ABC'
        assert proc._detached_handoff is True
        assert proc._owner_pid == 43210
        assert proc.is_alive() is True

    def test_resolve_browser_candidates_fallback(self, monkeypatch):
        import module.device.browser as browser_mod

        monkeypatch.setattr(browser_mod, 'candidate_browsers', lambda: ['/bin/chrome', '/bin/msedge'])
        assert resolve_browser_candidates('auto') == ['/bin/chrome', '/bin/msedge']

    def test_cloud_web_ignores_2x2_webrtc_placeholder_and_normalizes_1080p(self, monkeypatch):
        import base64

        import cv2
        import numpy as np

        from module.device.cloud_patch import APC_RUNTIME_JS
        from module.device.cloud_web import CloudWebDevice

        assert 'MIN_VIDEO_W = 320' in APC_RUNTIME_JS
        assert 'prepareWlcg' in APC_RUNTIME_JS
        assert 'recoverStream' in APC_RUNTIME_JS
        assert 'w >= MIN_VIDEO_W && h >= MIN_VIDEO_H' in APC_RUNTIME_JS

        def _encode_png(w: int, h: int) -> dict:
            arr = np.full((h, w, 3), 120, dtype=np.uint8)
            ok, buf = cv2.imencode('.png', arr)
            assert ok
            return {'w': w, 'h': h, 'b64': base64.b64encode(buf.tobytes()).decode('ascii')}

        dev = CloudWebDevice.__new__(CloudWebDevice)
        dev._browser = MagicMock(is_alive=lambda: True)
        dev._cdp = MagicMock(is_connected=True)
        dev._screenshot_mime = 'image/png'
        dev._screenshot_quality = 1.0
        dev._screen_size_checked = False
        dev._screen_black_checked = False
        dev._raw_frame, dev._frame_times = lambda: None, []

        # check_screen_size treats 2x2 placeholder as transient retry (never RequestHumanTakeover)
        assert dev.check_screen_size(np.zeros((2, 2, 3), dtype=np.uint8)) is False
        assert dev._screen_size_checked is False

        # screenshot_method waits through 2x2 placeholder and normalizes 1920x1080 -> 1280x720
        frame_2x2 = _encode_png(2, 2)
        frame_1080 = _encode_png(1920, 1080)
        eval_seq = iter([
            frame_2x2,
            {'hasVideo': False, 'videoWidth': 2, 'videoHeight': 2, 'isPlaying': True},
            {'hasVideo': True, 'videoWidth': 1920, 'videoHeight': 1080, 'isPlaying': True},
            frame_1080,
        ])
        dev._eval = lambda expr, **kw: next(eval_seq)
        monkeypatch.setattr('module.device.cloud_web.time.sleep', lambda _: None)

        img = dev.screenshot_method()
        assert img.shape == (720, 1280, 3)
        assert dev.check_screen_size(img) is True


class FakeClock:
    def __init__(self):
        self.now = 1000.

    def monotonic(self):
        return self.now

    def sleep(self, seconds):
        self.now += seconds


class TestLobby:
    def start(self, monkeypatch, status):
        # The page status before anything is clicked
        from module.device import cloud_web
        from module.device.cloud_web import CloudWebDevice

        monkeypatch.setattr(cloud_web, 'time', FakeClock())
        dev = CloudWebDevice.__new__(CloudWebDevice)
        dev.provider, dev.target_url = 'official', 'https://example.invalid'
        dev._ensure_browser = lambda: MagicMock()
        dev.app_is_running = lambda: False
        dev._ensure_bridge = lambda: None
        dev._eval = lambda expr, **_: status if 'status()' in expr else None
        dev._check_provider_cookie_auth = lambda: (False, '')
        dev._sync_session_meta = lambda st: {}
        dev._apply_user_prefs = lambda uid: None
        dev._click_dom_text = lambda labels, exact: None
        dev.app_start()

    @pytest.mark.parametrize('status', [
        None,
        {'url': 'chrome-error://chromewebdata/', 'bodyText': '无法访问此网站'},
        {'url': 'https://example.invalid', 'bodyText': ''},
        # Nothing to click on the page of a gateway, the login is still there
        {'url': 'https://example.invalid', 'hasToken': True, 'bodyText': '502 Bad Gateway'},
    ])
    def test_a_page_that_does_not_load_is_no_lost_login(self, monkeypatch, status):
        with pytest.raises(GameNotRunningError):
            self.start(monkeypatch, status)

    def test_lost_login(self, monkeypatch):
        with pytest.raises(NeedPlayerError):
            self.start(monkeypatch, {'url': 'https://example.invalid', 'bodyText': '手机号登录'})

    def test_lobby_closed_for_the_maintenance(self, monkeypatch):
        with pytest.raises(GameMaintenanceError):
            self.start(monkeypatch, {
                'url': 'https://example.invalid', 'hasToken': True, 'bodyText': '服务器维护中\n预计 11:00 开放'})


class TestQueue:
    IDLE = {'queueStatus': 'IDLE', 'queueMinutes': None, 'connectionState': 'idle', 'bodyText': '免排队 开始游戏'}
    LIVE = {'hasVideo': True, 'videoWidth': 1280, 'videoHeight': 720, 'connectionState': 'connected'}

    def start(self, monkeypatch, status):
        """app_start() with the page status of status(seconds since the launch button)"""
        from module.device import cloud_web
        from module.device.cloud_web import CloudWebDevice

        clock = FakeClock()
        monkeypatch.setattr(cloud_web, 'time', clock)
        dev = CloudWebDevice.__new__(CloudWebDevice)
        dev.provider, dev.target_url = 'custom', 'https://example.invalid'
        begin = []

        def evaluate(expr, **_):
            if 'status()' not in expr:
                return None
            if not begin:
                return {'hasToken': True, 'bodyText': '开始游戏'}
            return status(clock.now - begin[0])

        def click(labels, exact):
            if labels is cloud_web._LOBBY_START_LABELS:
                begin.append(clock.now)
                return '开始游戏'
            return None

        dev._ensure_browser = lambda: MagicMock()
        dev.app_is_running = lambda: False
        dev._ensure_bridge = lambda: None
        dev._eval = evaluate
        dev._check_provider_cookie_auth = lambda: (True, '')
        dev._sync_session_meta = lambda st: {}
        dev._click_dom_text = click
        dev.stuck_record_clear = dev.click_record_clear = lambda: None
        try:
            dev.app_start()
        finally:
            self.waited = clock.now - begin[0]

    @pytest.mark.parametrize('queue', [
        {'queueMinutes': 9}, {'queueStatus': 'QUEUING'}, {'bodyText': '正在排队，前方 12 人'}])
    def test_a_queue_is_waited_for(self, monkeypatch, queue):
        def status(t):
            return {**self.IDLE, **queue} if t < 600 else self.IDLE if t < 700 else self.LIVE

        self.start(monkeypatch, status)
        assert 700 <= self.waited < 705

    def test_without_a_queue_three_minutes(self, monkeypatch):
        with pytest.raises(GameNotRunningError):
            self.start(monkeypatch, lambda t: self.IDLE)
        assert 179 <= self.waited < 185

    def test_an_endless_queue_is_given_up(self, monkeypatch):
        with pytest.raises(GameNotRunningError):
            self.start(monkeypatch, lambda t: {**self.IDLE, 'queueMinutes': 60})
        assert 1075 <= self.waited < 1085

    def test_a_queue_that_moves_keeps_its_place(self, monkeypatch):
        def status(t):
            left = 90 - int(t // 60)
            return {**self.IDLE, 'queueMinutes': left} if left > 0 else self.LIVE

        self.start(monkeypatch, status)
        assert 5400 <= self.waited < 5405

    def test_a_queue_that_never_ends_is_given_up(self, monkeypatch):
        with pytest.raises(GameNotRunningError):
            self.start(monkeypatch, lambda t: {**self.IDLE, 'bodyText': f'正在排队，前方 {100 + t % 60:.0f} 人'})
        assert 3 * 3600 + 175 <= self.waited < 3 * 3600 + 190

    def test_the_stop_of_the_player_ends_the_wait(self, monkeypatch):
        from alasio.backend.worker.bridge import BackendBridge

        stopping = BackendBridge().scheduler_stopping

        def status(t):
            if t > 30:
                stopping.set()
            return {**self.IDLE, 'queueMinutes': 9}

        try:
            with pytest.raises(TaskStop):
                self.start(monkeypatch, status)
        finally:
            stopping.clear()
        assert self.waited < 35


# The script of the page in node: the connection that is given up ends its track, the next one brings its own
RECOVER_PAGE = r"""
const fs = require('fs');
const el = () => ({ style: {}, appendChild() {}, addEventListener() {}, click() {} });
const track = () => ({ readyState: 'live', muted: false });
const stream = (t) => ({ getVideoTracks: () => [t] });
const old = track();
const video = Object.assign(el(), {
  tagName: 'VIDEO', videoWidth: 1280, videoHeight: 720, readyState: 4, srcObject: stream(old),
  getBoundingClientRect: () => ({ left: 0, top: 0, width: 1280, height: 720 }), play: async () => {},
});
global.window = global;
global.location = { href: '', hostname: '' };
global.localStorage = { getItem: () => null, setItem() {} };
global.addEventListener = () => {};
global.document = {
  head: el(), body: { ...el(), innerText: '' }, documentElement: el(), cookie: '', visibilityState: 'visible',
  getElementById: (id) => (id === 'WelinkGameVideo' ? video : null),
  querySelector: () => null, querySelectorAll: () => [], addEventListener() {}, createElement: el,
};
eval(fs.readFileSync(process.argv[2], 'utf8'));
window.__apcWlcg = { configs: { rtcType: 1 }, reconnectServer() {} };
const seen = [];
const look = () => { const s = __apcBridge.status(); seen.push([s.hasVideo, s.trackLive, s.trackNew]); };
look();
seen.push(__apcBridge.recoverStream());
look();
old.readyState = 'ended';
look();
Object.assign(video, { srcObject: stream(track()), videoWidth: 0, videoHeight: 0, readyState: 0 });
look();
Object.assign(video, { videoWidth: 1280, videoHeight: 720, readyState: 4 });
look();
console.log(JSON.stringify(seen));
process.exit(0);
"""


class TestRecover:
    """
    Live 12-24 23:19: the page was looked at 5 s after the new connection, before its first picture. The game was
    taken for closed, started again, and the farm paused for half an hour.
    """
    # Of the page: old connection, its track ended with the last picture on, the new one without and with a picture
    OLD = {'hasVideo': True, 'trackLive': True, 'trackNew': False}
    ENDED = {'hasVideo': True, 'trackLive': False, 'trackNew': False}
    COMING = {'hasVideo': False, 'trackLive': True, 'trackNew': True}
    THERE = {'hasVideo': True, 'trackLive': True, 'trackNew': True}

    def recover(self, monkeypatch, *states):
        """
        Args:
            states: (seconds since the new connection, state from then on)

        Returns:
            tuple[bool, float]: If the game counts as running after it, and the seconds it took
        """
        from module.device import cloud_web
        clock = FakeClock()
        monkeypatch.setattr(cloud_web.time, 'monotonic', clock.monotonic)
        monkeypatch.setattr(cloud_web.time, 'sleep', clock.sleep)
        start = clock.now

        def evaluate(expr, **_):
            if 'recoverStream' in expr:
                return 'reconnected'
            if 'status' in expr:
                state = [s for at, s in states if clock.now - start >= at][-1]
                return {'videoWidth': 1280 * state['hasVideo'], 'videoHeight': 720 * state['hasVideo'], **state}

        device = cloud_web.CloudWebDevice.__new__(cloud_web.CloudWebDevice)
        device._browser = MagicMock(is_alive=lambda: True)
        device._cdp = MagicMock(is_connected=True)
        device._eval = evaluate
        assert device.recover_input_stream() == 'reconnected'
        return device.app_is_running(), clock.now - start

    def test_the_first_picture_is_waited_for(self, monkeypatch):
        running, seconds = self.recover(
            monkeypatch, (0, self.OLD), (1, self.ENDED), (1.5, self.COMING), (6, self.THERE))
        assert running and seconds == pytest.approx(6, abs=.3)

    def test_the_last_picture_of_the_old_connection_does_not_count(self, monkeypatch):
        assert self.recover(monkeypatch, (0, self.ENDED), (9, self.THERE))[1] >= 9

    def test_a_connection_that_goes_on(self, monkeypatch):
        running, seconds = self.recover(monkeypatch, (0, self.OLD))
        assert running and seconds < 6

    def test_no_picture_for_good(self, monkeypatch):
        running, seconds = self.recover(monkeypatch, (0, self.ENDED), (1, self.COMING))
        assert not running and 15 < seconds < 25

    def test_a_session_that_ended_is_not_waited_for(self, monkeypatch):
        running, seconds = self.recover(monkeypatch, (0, {**self.ENDED, 'sessionTerminated': True}))
        assert not running and seconds < 1

    def test_the_page_tells_the_connections_apart(self, tmp_path):
        import json
        import shutil
        import subprocess

        from module.device.cloud_patch import APC_RUNTIME_JS
        if shutil.which('node') is None:
            pytest.skip('node is not installed')
        (tmp_path / 'runtime.js').write_text(APC_RUNTIME_JS)
        (tmp_path / 'page.js').write_text(RECOVER_PAGE)
        out = subprocess.run(['node', str(tmp_path / 'page.js'), str(tmp_path / 'runtime.js')],
                             capture_output=True, text=True, timeout=60)
        assert out.returncode == 0 and out.stdout, out.stderr
        states = [[s[k] for k in ('hasVideo', 'trackLive', 'trackNew')]
                  for s in (self.OLD, self.ENDED, self.COMING, self.THERE)]
        # Before the first recovery each track is a new one
        assert json.loads(out.stdout) == [states[3], 'reconnected', *states]

    def test_not_while_a_finger_is_down(self, tmp_path):
        """A finger lifted from the throw button throws the card: the page neither lifts it nor connects anew"""
        import json
        import shutil
        import subprocess

        from module.device.cloud_patch import APC_RUNTIME_JS
        if shutil.which('node') is None:
            pytest.skip('node is not installed')
        page = RECOVER_PAGE.split('const seen = [];')[0] + r"""
const sent = [];
global.PointerEvent = class { constructor(type, init) { Object.assign(this, init, { type }); } };
video.dispatchEvent = (event) => sent.push(event.type);
window.__apcWlcg.reconnectServer = () => sent.push('reconnect');
__apcBridge.dispatchBatch([['d', 3, 1050, 530]]);
const answers = [__apcBridge.recoverStream(true)];
const held = [...sent];
__apcBridge.dispatchBatch([['u', 3]]);
answers.push(__apcBridge.recoverStream(true));
console.log(JSON.stringify([answers, held, sent]));
process.exit(0);
"""
        (tmp_path / 'runtime.js').write_text(APC_RUNTIME_JS)
        (tmp_path / 'page.js').write_text(page)
        out = subprocess.run(['node', str(tmp_path / 'page.js'), str(tmp_path / 'runtime.js')],
                             capture_output=True, text=True, timeout=60)
        assert out.returncode == 0 and out.stdout, out.stderr
        assert json.loads(out.stdout) == [
            ['busy', 'reconnected'], ['pointerdown'], ['pointerdown', 'pointerup', 'reconnect']]
