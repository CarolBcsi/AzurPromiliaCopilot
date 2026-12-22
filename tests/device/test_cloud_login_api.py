"""Unit tests for CloudLoginManager and /api/mod/apc/cloud/* endpoints."""
from unittest.mock import MagicMock

import pytest
from starlette.testclient import TestClient

from alasio.backend.topic._worker import BACKEND_WORKER_MANAGER
from alasio.backend.worker.manager import WorkerState
from alasio.ext.starapi.router import StarAPI
from module.device.browser import write_session_meta
from module.device.cloud_login import CloudLoginManager
from module.gui import api as cloud_api


def _make_client():
    app = StarAPI()
    for r in cloud_api.get_routers():
        app.add_router('/api/mod/apc', r)
    return TestClient(app, backend='trio')


class TestCloudLoginApi:
    def test_status_returns_platform_and_meta(self, tmp_path, monkeypatch):
        from alasio.ext import env

        monkeypatch.setattr(env, 'PROJECT_ROOT', tmp_path)
        write_session_meta(
            'demo',
            {
                'logged_in': True,
                'uid_masked': 'p-90***456',
                'unlimited_card': True,
                'unlimited_days': 40.5,
                'free_minutes': 600,
                'paid_minutes': 0,
            },
        )
        mgr = CloudLoginManager()
        monkeypatch.setattr(cloud_api, 'CLOUD_LOGIN_MANAGER', mgr)
        monkeypatch.setattr(cloud_api, '_read_config_cloud_settings', lambda name: ('cloud_web', 'auto'))

        client = _make_client()
        resp = client.get('/api/mod/apc/cloud/status?config=demo')
        assert resp.status_code == 200
        data = resp.json()
        assert data['config_name'] == 'demo'
        assert data['platform'] == 'cloud_web'
        assert data['meta']['logged_in'] is True
        assert data['meta']['uid_masked'] == 'p-90***456'
        assert data['meta']['free_minutes'] == 600

    def test_invalid_config_name_rejected(self):
        client = _make_client()
        resp = client.get('/api/mod/apc/cloud/status?config=../etc/passwd')
        assert resp.status_code == 400

    @pytest.mark.parametrize('state', [
        'starting', 'running', 'scheduler-waiting', 'scheduler-stopping', 'killing', 'force-killing', 'disconnected'])
    @pytest.mark.parametrize('action', ['login/start', 'verify', 'logout'])
    def test_blocked_while_the_worker_runs(self, monkeypatch, state, action):
        mgr = MagicMock()
        monkeypatch.setattr(cloud_api, 'CLOUD_LOGIN_MANAGER', mgr)
        # A real WorkerState: a mock has every attribute the code may ask for, a wrong one too
        monkeypatch.setitem(BACKEND_WORKER_MANAGER.state, 'demo', WorkerState(mod='apc', config='demo', state=state))
        resp = _make_client().post(f'/api/mod/apc/cloud/{action}', json={'config': 'demo'})
        assert resp.status_code == 409
        assert not mgr.method_calls

    @pytest.mark.parametrize('state', ['idle', 'error'])
    def test_not_blocked_by_a_stopped_worker(self, monkeypatch, state):
        monkeypatch.setitem(BACKEND_WORKER_MANAGER.state, 'demo', WorkerState(mod='apc', config='demo', state=state))
        cloud_api._assert_worker_idle('demo')
        cloud_api._assert_worker_idle('never started')

    def test_screen_204_without_active_session(self, monkeypatch):
        monkeypatch.setattr(cloud_api, 'CLOUD_LOGIN_MANAGER', CloudLoginManager())
        client = _make_client()
        resp = client.get('/api/mod/apc/cloud/screen?config=demo')
        assert resp.status_code == 204

    def test_logout_clears_profile_meta(self, tmp_path, monkeypatch):
        from alasio.ext import env

        monkeypatch.setattr(env, 'PROJECT_ROOT', tmp_path)
        write_session_meta('demo', {'logged_in': True, 'uid_masked': 'p-90***456'})
        mgr = CloudLoginManager()
        monkeypatch.setattr(cloud_api, 'CLOUD_LOGIN_MANAGER', mgr)
        monkeypatch.setattr(cloud_api, '_read_config_cloud_settings', lambda name: ('cloud_web', 'auto'))
        monkeypatch.setattr(cloud_api, '_assert_worker_idle', lambda name: None)

        client = _make_client()
        resp = client.post('/api/mod/apc/cloud/logout', json={'config': 'demo'})
        assert resp.status_code == 200
        assert resp.json()['meta']['logged_in'] is False

    def test_start_login_falls_back_to_second_browser(self, tmp_path, monkeypatch):
        from alasio.ext import env
        from alasio.ext.path import PathStr
        from module.device import cloud_login as cl_mod

        monkeypatch.setattr(env, 'PROJECT_ROOT', PathStr(str(tmp_path)))
        monkeypatch.setattr(cl_mod, 'resolve_browser_candidates', lambda _: ['/bin/bad', '/bin/good'])

        tried = []

        class FakeSession:
            def __init__(self, config_name, browser_path, headless=True, provider='official', custom_url=''):
                self.browser_path = browser_path
                self.provider = provider
                self.custom_url = custom_url

            def start(self):
                tried.append(self.browser_path)
                if self.browser_path == '/bin/bad':
                    raise RuntimeError('Chromium exited unexpectedly during startup (code=0)')
                return {'state': 'ready', 'browser': self.browser_path}

            def close(self):
                return {'state': 'closed'}

        monkeypatch.setattr(cl_mod, 'CloudLoginSession', FakeSession)
        mgr = CloudLoginManager()
        res = mgr.start_login('demo', headless=True, configured_browser='auto')
        assert tried == ['/bin/bad', '/bin/good']
        assert res['state'] == 'ready'

    def test_verify_closes_existing_login_session_first(self, tmp_path, monkeypatch):
        from alasio.ext import env
        from module.device import cloud_login as cl_mod

        monkeypatch.setattr(env, 'PROJECT_ROOT', tmp_path)
        monkeypatch.setattr(cl_mod, 'resolve_browser_candidates', lambda _: ['/bin/chrome'])
        mgr = CloudLoginManager()
        old = MagicMock()
        mgr._sessions['demo'] = old

        class FakeVerifySession:
            def __init__(self, config_name, browser_path, headless=True, provider='official', custom_url=''):
                self.headless = headless
                self.provider = provider
                self.custom_url = custom_url

            def start(self):
                assert old.close.called, 'existing session must be closed before verify starts'
                return {'state': 'ready'}

            def poll_login(self, auto_open_dialog=False):
                return {'state': 'logged_in'}

            def close(self):
                return {'state': 'closed'}

        monkeypatch.setattr(cl_mod, 'CloudLoginSession', FakeVerifySession)
        res = mgr.verify_saved_session('demo', configured_browser='auto')
        old.close.assert_called_once()
        assert res['config_name'] == 'demo'

    def test_status_returns_custom_provider_and_target_url(self, tmp_path, monkeypatch):
        from alasio.ext import env

        monkeypatch.setattr(env, 'PROJECT_ROOT', tmp_path)
        write_session_meta('demo', {'logged_in': True, 'provider': 'custom', 'uid_masked': 'custom'})
        mgr = CloudLoginManager()
        monkeypatch.setattr(cloud_api, 'CLOUD_LOGIN_MANAGER', mgr)
        monkeypatch.setattr(
            cloud_api,
            '_read_config_cloud_settings',
            lambda name: ('cloud_web', 'auto', 'custom', 'https://cloud.example.com/promilia'),
        )

        client = _make_client()
        resp = client.get('/api/mod/apc/cloud/status?config=demo')
        assert resp.status_code == 200
        data = resp.json()
        assert data['provider'] == 'custom'
        assert data['target_url'] == 'https://cloud.example.com/promilia'
        assert data['meta']['uid_masked'] == 'custom'
