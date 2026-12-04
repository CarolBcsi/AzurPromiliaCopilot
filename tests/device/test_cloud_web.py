"""Unit tests for Web Cloud Game device layer (CDP patcher, touch parser, browser discovery, factory)."""
from unittest.mock import MagicMock, patch

import pytest

from module.device.browser import (
    clear_session_profile,
    cloud_profile_dir,
    find_chromium,
    read_session_meta,
    write_session_meta,
)
from module.device.cloud_patch import DEFAULT_CMDLINE_SUFFIX, mask_uid, patch_cloudgame_js
from module.device.cloud_web import _parse_touch_commands
from module.device.config import DeviceConfig
from module.device.control import TouchBuilder
from module.device.device import create_device
from module.exception import RequestHumanTakeover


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
        assert 'let a=window.__apcWlcg=new window.WelinkCloudGame(' in patched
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
