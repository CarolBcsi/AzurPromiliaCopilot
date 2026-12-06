"""
Real-browser Windows Cloud Game smoke tests (enabled via `APC_RUN_WINDOWS_BROWSER_SMOKE=1` in CI).
Verifies ChromiumProcess + CDPClient end-to-end against real installed Chrome and Edge on Windows:
- Headless (`--headless=new`) and visible window launches
- Switching between Edge and Chrome on the SAME persistent `--user-data-dir`
- Automatic recovery when a previous APC browser is STILL running and locking `--user-data-dir`
- Clean launch even when Electron/Chromium env vars are inherited from the desktop shell
"""
import os

import pytest

from module.device.browser import ChromiumProcess, candidate_browsers
from module.device.cloud_cdp import CDPClient

pytestmark = pytest.mark.skipif(
    os.name != 'nt' or os.environ.get('APC_RUN_WINDOWS_BROWSER_SMOKE') != '1',
    reason='Requires Windows with APC_RUN_WINDOWS_BROWSER_SMOKE=1',
)


def _smoke_launch(browser_path: str, profile_dir: str, headless: bool) -> None:
    proc = ChromiumProcess(
        browser_path=browser_path,
        profile_dir=profile_dir,
        headless=headless,
        width=1280,
        height=720,
    )
    ws_url = proc.start(timeout=25.0)
    assert ws_url.startswith('ws://'), ws_url
    cdp = CDPClient(ws_url, connect_timeout=10.0)
    try:
        cdp.call('Page.enable')
        cdp.call('Runtime.enable')
        val = cdp.evaluate('1 + 1')
        assert val == 2
        shot = cdp.call('Page.captureScreenshot', {'format': 'jpeg', 'quality': 50}, timeout=10.0)
        assert shot.get('data'), 'Expected non-empty CDP screenshot'
        cdp.call('Browser.close', timeout=3.0)
    finally:
        cdp.close()
        proc.stop(graceful_cdp=False)


def test_windows_real_browsers_sequential_and_overlap(tmp_path, monkeypatch):
    browsers = candidate_browsers()
    assert browsers, 'Expected Chrome or Edge installed on Windows runner'

    # Simulate env vars inherited from Electron desktop shell
    monkeypatch.setenv('ELECTRON_RUN_AS_NODE', '1')
    monkeypatch.setenv('CHROME_CRASHPAD_PIPE_NAME', r'\\.\pipe\apc_fake_crashpad')

    profile_dir = str(tmp_path / 'cloud_profile' / 'apc')
    edge = next((b for b in browsers if b.lower().endswith('msedge.exe')), None)
    chrome = next((b for b in browsers if b.lower().endswith('chrome.exe')), None)
    ordered = [b for b in (edge, chrome) if b]
    if not ordered:
        ordered = [browsers[0]]

    # 1. Headless + visible launch on each installed browser, sharing the SAME persistent profile_dir
    for bpath in ordered:
        _smoke_launch(bpath, profile_dir, headless=True)
        _smoke_launch(bpath, profile_dir, headless=False)

    # 2. Overlapping profile-lock recovery: keep browser #1 alive on profile_dir, then launch browser #2
    #    on the EXACT same profile_dir (reproduces GUI login session open when CloudLogin/Scheduler starts!)
    first_browser = ordered[0]
    second_browser = ordered[-1]
    holder = ChromiumProcess(
        browser_path=first_browser,
        profile_dir=profile_dir,
        headless=True,
        width=1280,
        height=720,
    )
    ws1 = holder.start(timeout=25.0)
    assert ws1.startswith('ws://')
    assert holder.is_alive()

    try:
        _smoke_launch(second_browser, profile_dir, headless=False)
    finally:
        holder.stop()


def test_windows_cloud_login_session_lifecycle(tmp_path, monkeypatch):
    """Verify full CloudLoginSession start -> capture_jpeg -> poll -> clean close on real Windows."""
    import time

    from alasio.ext import env
    from alasio.ext.path import PathStr
    from module.device.cloud_login import CloudLoginManager

    monkeypatch.setattr(env, 'PROJECT_ROOT', PathStr(str(tmp_path)))
    mgr = CloudLoginManager()
    try:
        snap = mgr.start_login('win_smoke', headless=True, configured_browser='auto')
        assert snap['state'] == 'ready', snap
        sess = mgr.get_session('win_smoke')
        assert sess is not None and sess.is_active
        # Page.navigate is asynchronous; poll capture_jpeg just like the GUI 450ms refresh loop
        jpeg = None
        deadline = time.monotonic() + 12.0
        while time.monotonic() < deadline:
            jpeg = sess.capture_jpeg(quality=60)
            if jpeg and len(jpeg) > 500:
                break
            time.sleep(0.5)
        assert jpeg and len(jpeg) > 500, 'Expected valid JPEG frame from in-app CloudLogin view'
        # Immediately switch to visible window login without manual stop (reproduces real GUI flow)
        snap2 = mgr.start_login('win_smoke', headless=False, configured_browser='auto')
        assert snap2['state'] == 'ready', snap2
        sess2 = mgr.get_session('win_smoke')
        assert sess2 is not None and sess2.is_active
    finally:
        mgr.stop_login('win_smoke')
