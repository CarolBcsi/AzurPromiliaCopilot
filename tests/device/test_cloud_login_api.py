"""Unit tests for CloudLoginManager and /api/mod/apc/cloud/* endpoints."""
from unittest.mock import MagicMock, patch

from starlette.testclient import TestClient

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

    def test_start_blocked_when_worker_running(self, monkeypatch):
        fake_worker = MagicMock(status='running')
        fake_mgr = MagicMock(state={'apc': fake_worker})
        with patch('alasio.backend.topic._worker.BACKEND_WORKER_MANAGER', fake_mgr):
            client = _make_client()
            resp = client.post('/api/mod/apc/cloud/login/start', json={'config': 'apc', 'headless': True})
            assert resp.status_code == 409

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
