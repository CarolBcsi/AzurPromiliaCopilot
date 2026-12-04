"""
Cross-platform Chromium discovery, persistent cloud profile storage, and browser process management.
Zero external browser-driver packages required: APC drives Chrome / Edge / Chromium over local CDP.
"""
import atexit
import glob
import json
import os
import platform
import re
import shutil
import socket
import subprocess
import time
import urllib.error
import urllib.request

from alasio.ext import env
from alasio.logger import logger

from module.exception import RequestHumanTakeover

SESSION_META_FILE = 'session_meta.json'


def _safe_config_name(config_name: str) -> str:
    name = re.sub(r'[^A-Za-z0-9._-]+', '_', (config_name or 'apc').strip())
    return name.strip('._') or 'apc'


def cloud_profile_dir(config_name: str) -> str:
    """
    Persistent Chromium user-data-dir for one APC config.
    Stored under `<project_root>/config/cloud_profile/<config_name>` (gitignored, preserved across updates).
    """
    root = str(env.PROJECT_ROOT) if getattr(env, 'PROJECT_ROOT', None) else os.getcwd()
    raw = os.path.join(root, 'config', 'cloud_profile', _safe_config_name(config_name))
    path = os.path.normpath(os.path.abspath(raw))
    os.makedirs(path, exist_ok=True)
    return path


def session_meta_path(config_name: str) -> str:
    return os.path.join(cloud_profile_dir(config_name), SESSION_META_FILE)


def read_session_meta(config_name: str) -> dict:
    """
    Read non-secret cloud session summary metadata for UI display (never stores raw auth tokens).
    """
    path = session_meta_path(config_name)
    if not os.path.isfile(path):
        return {'logged_in': False}
    try:
        with open(path, encoding='utf-8') as f:
            data = json.load(f)
        if isinstance(data, dict):
            return data
    except (OSError, json.JSONDecodeError) as e:
        logger.warning(f'Failed to read cloud session meta {path}: {e}')
    return {'logged_in': False}


def write_session_meta(config_name: str, data: dict) -> None:
    """
    Atomically write non-secret cloud session summary metadata.
    """
    path = session_meta_path(config_name)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = f'{path}.tmp.{os.getpid()}'
    payload = dict(data)
    payload.setdefault('updated_at', int(time.time()))
    with open(tmp, 'w', encoding='utf-8') as f:
        json.dump(payload, f, ensure_ascii=False, indent=2)
    os.replace(tmp, path)


def clear_session_profile(config_name: str) -> None:
    """
    Remove all persisted cloud credentials and browser profile files for `config_name`.
    """
    path = cloud_profile_dir(config_name)
    if os.path.isdir(path):
        shutil.rmtree(path, ignore_errors=True)
    os.makedirs(path, exist_ok=True)


def _playwright_chromium_candidates() -> list[str]:
    """
    Also find Playwright-installed Chromium if the user (or a headless Linux server) has it cached.
    """
    roots = []
    env_path = os.environ.get('PLAYWRIGHT_BROWSERS_PATH')
    if env_path:
        roots.append(env_path)
    home = os.path.expanduser('~')
    system = platform.system()
    if system == 'Windows':
        local_app = os.environ.get('LOCALAPPDATA', '')
        if local_app:
            roots.append(os.path.join(local_app, 'ms-playwright'))
    elif system == 'Darwin':
        roots.append(os.path.join(home, 'Library', 'Caches', 'ms-playwright'))
    else:
        roots.append(os.path.join(home, '.cache', 'ms-playwright'))

    patterns = {
        'Windows': ['chromium-*/chrome-win*/chrome.exe'],
        'Darwin': ['chromium-*/chrome-mac*/Chromium.app/Contents/MacOS/Chromium',
                   'chromium-*/chrome-mac*/Google Chrome for Testing.app/Contents/MacOS/Google Chrome for Testing'],
    }.get(system, ['chromium-*/chrome-linux*/chrome'])

    found = []
    for root in roots:
        if not os.path.isdir(root):
            continue
        for pat in patterns:
            for match in sorted(glob.glob(os.path.join(root, pat)), reverse=True):
                if os.path.isfile(match):
                    found.append(match)
    return found


def candidate_browsers() -> list[str]:
    """
    Return existing Chromium-based browser executables on this machine in preference order.
    """
    system = platform.system()
    candidates = []
    if system == 'Windows':
        program_files = [
            os.environ.get('PROGRAMFILES(X86)', r'C:\Program Files (x86)'),
            os.environ.get('PROGRAMFILES', r'C:\Program Files'),
            os.environ.get('LOCALAPPDATA', ''),
        ]
        rel_paths = [
            r'Microsoft\Edge\Application\msedge.exe',
            r'Google\Chrome\Application\chrome.exe',
            r'BraveSoftware\Brave-Browser\Application\brave.exe',
            r'Chromium\Application\chrome.exe',
        ]
        for base in program_files:
            if not base:
                continue
            for rel in rel_paths:
                candidates.append(os.path.join(base, rel))
        for exe in ('msedge.exe', 'chrome.exe', 'chromium.exe'):
            found = shutil.which(exe)
            if found:
                candidates.append(found)
    elif system == 'Darwin':
        candidates.extend([
            '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome',
            '/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge',
            '/Applications/Chromium.app/Contents/MacOS/Chromium',
            '/Applications/Brave Browser.app/Contents/MacOS/Brave Browser',
        ])
    else:
        for exe in (
            'google-chrome',
            'google-chrome-stable',
            'chromium',
            'chromium-browser',
            'microsoft-edge',
            'microsoft-edge-stable',
            'brave-browser',
        ):
            found = shutil.which(exe)
            if found:
                candidates.append(found)
        candidates.extend([
            '/usr/bin/google-chrome',
            '/usr/bin/chromium',
            '/usr/bin/chromium-browser',
            '/snap/bin/chromium',
        ])

    candidates.extend(_playwright_chromium_candidates())

    seen = set()
    result = []
    for path in candidates:
        if not path:
            continue
        norm = os.path.normpath(path)
        if norm in seen:
            continue
        if os.path.isfile(norm):
            seen.add(norm)
            result.append(norm)
    return result


def find_chromium(configured: str = 'auto') -> str:
    """
    Resolve the Chromium executable path from user config or auto-detection.

    Raises:
        RequestHumanTakeover: If no supported browser executable is found.
    """
    raw = (configured or '').strip().strip('"').strip("'")
    if raw and raw.lower() != 'auto':
        if os.path.isfile(raw):
            return raw
        which = shutil.which(raw)
        if which:
            return which
        logger.critical(f'Configured CloudGame.BrowserPath does not exist: {raw}')
        raise RequestHumanTakeover(f'Browser executable not found: {raw}')

    found = candidate_browsers()
    if found:
        return found[0]

    logger.critical(
        'No Chromium-based browser (Chrome / Edge / Chromium) found for Web Cloud Game. '
        'Install Chrome or Edge, or set CloudGame.BrowserPath to the browser executable.'
    )
    raise RequestHumanTakeover('No Chromium-based browser found for Web Cloud Game')


def pick_free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(('127.0.0.1', 0))
        return s.getsockname()[1]


def _cleanup_stale_singleton_locks(profile_dir: str) -> None:
    """
    Clean stale Chromium SingletonLock/Socket symlinks if no process owns the profile dir.
    Only removes dangling lock files on POSIX when no live Chrome PID uses this profile.
    """
    if os.name == 'nt':
        return
    lock_file = os.path.join(profile_dir, 'SingletonLock')
    if not os.path.lexists(lock_file):
        return
    try:
        target = os.readlink(lock_file)
        # Chromium writes "<hostname>-<pid>"
        pid_str = target.rsplit('-', 1)[-1]
        if pid_str.isdigit():
            pid = int(pid_str)
            try:
                os.kill(pid, 0)
                # Process is alive; do not touch its locks
                return
            except ProcessLookupError:
                pass
            except PermissionError:
                return
    except OSError:
        return
    for name in ('SingletonLock', 'SingletonSocket', 'SingletonCookie'):
        p = os.path.join(profile_dir, name)
        try:
            if os.path.lexists(p):
                os.unlink(p)
        except OSError:
            pass


def _is_linux_root() -> bool:
    return hasattr(os, 'geteuid') and os.geteuid() == 0


class ChromiumProcess:
    """
    Lifecycle manager for a dedicated Chromium instance with persistent profile and local CDP port.
    """

    def __init__(
        self,
        browser_path: str,
        profile_dir: str,
        headless: bool = True,
        width: int = 1280,
        height: int = 720,
        app_url: str = 'about:blank',
    ):
        self.browser_path = browser_path
        self.profile_dir = profile_dir
        self.headless = headless
        self.width = width
        self.height = height
        self.app_url = app_url
        self.port = 0
        self.proc: subprocess.Popen | None = None
        self._registered_atexit = False

    def is_alive(self) -> bool:
        return self.proc is not None and self.proc.poll() is None

    def start(self, timeout: float = 20.0) -> str:
        """
        Launch Chromium and return the page target WebSocket debugger URL.
        """
        if self.is_alive():
            return self.wait_page_ws_url(timeout=5.0)

        os.makedirs(self.profile_dir, exist_ok=True)
        _cleanup_stale_singleton_locks(self.profile_dir)
        self.port = pick_free_port()

        # Visible windows include OS title bar + Chrome toolbar (~100px); keep window generous so
        # Emulation.setDeviceMetricsOverride can still render 1280x720 cleanly without clipping.
        win_w = self.width if self.headless else max(self.width, 1300)
        win_h = self.height if self.headless else max(self.height + 110, 840)

        args = [
            self.browser_path,
            f'--remote-debugging-port={self.port}',
            '--remote-debugging-address=127.0.0.1',
            '--remote-allow-origins=*',
            f'--user-data-dir={self.profile_dir}',
            f'--window-size={win_w},{win_h}',
            '--lang=zh-CN',
            '--no-first-run',
            '--no-default-browser-check',
            '--disable-background-networking',
            '--disable-background-timer-throttling',
            '--disable-backgrounding-occluded-windows',
            '--disable-renderer-backgrounding',
            '--disable-blink-features=AutomationControlled',
            '--autoplay-policy=no-user-gesture-required',
            '--mute-audio',
        ]
        if self.headless:
            args.append('--headless=new')
            if platform.system() == 'Linux':
                args.extend([
                    '--use-gl=angle',
                    '--use-angle=swiftshader',
                    '--enable-unsafe-swiftshader',
                ])
        if _is_linux_root():
            args.append('--no-sandbox')
            args.append('--disable-dev-shm-usage')

        args.append(self.app_url)

        logger.info(f'Launch Chromium (headless={self.headless}, port={self.port}): {self.browser_path}')
        creationflags = 0
        if os.name == 'nt':
            creationflags = getattr(subprocess, 'CREATE_NEW_PROCESS_GROUP', 0)
        self.proc = subprocess.Popen(
            args,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            creationflags=creationflags,
        )
        if not self._registered_atexit:
            atexit.register(self.stop)
            self._registered_atexit = True

        try:
            return self.wait_page_ws_url(timeout=timeout)
        except Exception:
            self.stop()
            raise

    def wait_page_ws_url(self, timeout: float = 20.0) -> str:
        """
        Poll `http://127.0.0.1:<port>/json` until a `page` target exposes `webSocketDebuggerUrl`.
        """
        deadline = time.monotonic() + timeout
        list_url = f'http://127.0.0.1:{self.port}/json/list'
        last_err = None
        # Never route localhost CDP traffic through system HTTP proxies
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        while time.monotonic() < deadline:
            if not self.is_alive():
                code = self.proc.returncode if self.proc else None
                raise RuntimeError(f'Chromium exited unexpectedly during startup (code={code})')
            try:
                with opener.open(list_url, timeout=2.0) as resp:
                    targets = json.loads(resp.read().decode('utf-8'))
                for target in targets:
                    if target.get('type') == 'page' and target.get('webSocketDebuggerUrl'):
                        return target['webSocketDebuggerUrl']
                # Create a blank page target if none exists yet
                new_url = f'http://127.0.0.1:{self.port}/json/new?about:blank'
                req = urllib.request.Request(new_url, method='PUT')
                try:
                    with opener.open(req, timeout=2.0) as resp:
                        created = json.loads(resp.read().decode('utf-8'))
                    if created.get('webSocketDebuggerUrl'):
                        return created['webSocketDebuggerUrl']
                except Exception:
                    pass
            except (OSError, urllib.error.URLError, json.JSONDecodeError) as e:
                last_err = e
            time.sleep(0.15)
        raise TimeoutError(f'Timed out waiting for Chromium CDP on port {self.port}: {last_err}')

    def stop(self) -> None:
        proc = self.proc
        self.proc = None
        if proc is None:
            return
        try:
            if proc.poll() is None:
                proc.terminate()
                try:
                    proc.wait(timeout=5.0)
                except subprocess.TimeoutExpired:
                    proc.kill()
                    proc.wait(timeout=3.0)
        except Exception as e:
            logger.warning(f'Failed to stop Chromium process: {e}')
