"""What a dialog of the game says about the servers, server_notice() of module/exception.py and who reads it"""
from types import SimpleNamespace

import numpy as np
import pytest
from alasio.base.image.imfile import image_load
from alasio.base.scheduler.scheduler import SchedulerError
from alasio.testing.screenshot import image

from assets.base.page.asset import MENU_CLOSE
from assets.base.popup.asset import POPUP_CANCEL, POPUP_CONFIRM
from module.device.device import StuckAndClickMixin
from module.exception import (
    EmulatorNotRunningError, GameMaintenanceError, GameNotRunningError, GameStuckError, GameUpdateError,
    NeedPlayerError, server_notice, session_terminated)
from module.explain import explain
from module.main import Scheduler
from tasks.base import rescue
from tasks.base.ui import UI
from tasks.login.login import Login
from tests.home.test_sale import collection


@pytest.mark.parametrize('text,cls', [
    ('服务器正在维护中，请星临者耐心等待', GameMaintenanceError),
    ('服务器维护中', GameMaintenanceError),
    ('登录服务器尚未准备完毕，请稍后尝试登录', GameMaintenanceError),
    ('サーバーメンテナンス中です。しばらくお待ちください。', GameMaintenanceError),
    ('サーバーはメンテナンス中です。', GameMaintenanceError),
    ('ログインサーバーの準備が完了していません。しばらくしてからお試しください。', GameMaintenanceError),
    ('检测到游戏更新，需要重启游戏完成更新', GameUpdateError),
    ('检测到游戏更新，请重启游戏完成更新', GameUpdateError),
    ('アップデートが見つかりました。アップデートを完了するにはゲームを再起動する必要があります。', GameUpdateError),
    ('ゲームの更新が検出されました。ゲームを再起動し更新を完了してください。', GameUpdateError),
    ('检查完成，请手动重启游戏，重启后将下载缺失资源', GameUpdateError),
    ('チェック完了。手動でゲームを再起動してください。再起動後、不足しているリソースをダウンロードします。',
     GameUpdateError),
    # Over: nothing to wait for
    ('系统维护更新完成，请重新登录', GameNotRunningError),
    ('システムメンテナンスが完了しました。再度ログインしてください。', GameNotRunningError),
    ('您已断开连接\n原因：1011', GameNotRunningError),
    ('接続が切断されました。\n原因：1011', GameNotRunningError),
])
def test_notice(text, cls):
    assert type(server_notice(text)) is cls


@pytest.mark.parametrize('text', [
    '', None, '是否确认关闭拍照界面?', '确定退出副本?', '需要更新454.82M的游戏资源',
    '网络连接失败，无法连接服务器，请检查网络',
    # Announcements
    '1月5日 06:00 停机维护公告', '维护补偿已发放',
    '亲爱的星临者：' + '服务器维护中我们将更新以下内容。' * 10,
])
def test_other_texts(text):
    assert server_notice(text) is None


@image('base/popup_confirm.webp')
def test_dialog_text(main: UI):
    assert main.dialog_text() == '是否确认关闭拍照界面?'


@image('base/popup_confirm.webp')
def test_rescue_does_not_close_it(main: UI, monkeypatch):
    monkeypatch.setattr(rescue, 'save_frame', lambda *args, **kwargs: '')
    monkeypatch.setattr(main, 'dialog_text', lambda: '您已断开连接原因：1011')
    main.rescue_reset(wait=0)
    with pytest.raises(GameNotRunningError):
        main.ui_rescue(known=True)
    assert not main.device.clicks


@image('base/popup_confirm.webp')
def test_a_stuck_task_was_cut_off(main: UI, monkeypatch):
    """What cut the task off is its error, not that it got stuck"""
    class OneTask(Scheduler):
        def Shop(self):
            raise GameStuckError('Wait too long')

        def _save_error_log(self):
            pass

    def stuck(self):
        raise GameMaintenanceError('服务器维护中')

    called = []
    monkeypatch.setattr(UI, 'ui_rescue_main', stuck)
    monkeypatch.setattr('module.main.upstream.interruptable_sleep', lambda second: True)
    scheduler = OneTask('template')
    scheduler.__dict__['config'] = SimpleNamespace(task_call=called.append)
    scheduler.__dict__['device'] = SimpleNamespace(
        stuck_record_clear=lambda: None, click_record_clear=lambda: None, screenshot_deque=[], dialog_deque=[])
    monkeypatch.setattr('tasks.base.ui.UI.__init__', lambda self, config, device: None)
    assert scheduler._run_task_once('Shop') is False
    assert isinstance(scheduler._task_error, GameMaintenanceError)
    assert called == ['RestartGame']


CHECKED = ['客户端行为检测异常 断开连接', '客户端作弊',
           'クライアントの動作に異常が検出されたため、接続が切断されました。',
           'クライアントの不正行為が検出されました。', '客户端加速',
           'クライアントの加速が検出されました。']
BANNED = ['UID:123\n您的账号已被封禁，如有问题请联系客服。\n封禁结束时间：2099-01-01\n'
          '封禁理由：' + '很长的理由' * 20,
          '已被封禁', '利用が停止されています。', 'お客様のアカウントは利用停止されています。ご不明点がございましたら']


class TestClientCheck:
    """The game reports the client: APC stops, no restart, no retry"""

    @pytest.mark.parametrize('text', CHECKED)
    def test_text(self, text):
        for error in (server_notice(text), session_terminated('CloudWeb session terminated', text)):
            assert isinstance(error, NeedPlayerError) and error.key == 'client_check'

    @pytest.mark.parametrize('text', [
        '您已断开连接\n原因：1011', '接続が切断されました。\n原因：1011', '网络连接失败，无法连接服务器，请检查网络',
        '登录验证失败，请重新登录',
        # The files of the game, not its behaviour
        'クライアントに異常が検出されました。ゲームファイルの整合性をご確認ください。',
    ])
    def test_a_lost_connection_is_none(self, text):
        assert not isinstance(server_notice(text), NeedPlayerError)
        assert type(session_terminated('CloudWeb session terminated', text)) is GameNotRunningError

    @pytest.mark.parametrize('text', BANNED)
    def test_ban(self, text):
        for error in (server_notice(text), session_terminated('CloudWeb session terminated', text)):
            assert isinstance(error, NeedPlayerError) and error.key == 'account_banned'
            # The text has the UID, the log does not
            assert 'UID' not in str(error)

    def scheduler(self, monkeypatch, error, images=()):
        out = SimpleNamespace(called=[], frames=[], marks=[])

        class OneTask(Scheduler):
            def Gather(self):
                if error is not None:
                    raise error

            def _save_error_log(self):
                pass

            def _mark_stop(self, error):
                out.marks.append(error.key)

        monkeypatch.setattr('module.main.upstream.interruptable_sleep', lambda second: True)
        monkeypatch.setattr('module.main.save_frame', lambda image, folder, name, keep: out.frames.append(folder))
        scheduler = OneTask('template')
        scheduler.__dict__['config'] = SimpleNamespace(task_call=out.called.append)
        scheduler.__dict__['device'] = SimpleNamespace(
            stuck_record_clear=lambda: None, click_record_clear=lambda: None,
            image=np.zeros((720, 1280, 3), dtype=np.uint8), dialog_deque=list(images),
            # The default length
            screenshot_deque=[{'image': np.zeros((720, 1280, 3), dtype=np.uint8)}])
        out.scheduler = scheduler
        return out

    def stops(self, out):
        with pytest.raises(SchedulerError) as e:
            out.scheduler._run_task_once('Gather')
        assert e.value.__cause__.key == 'client_check'
        assert out.called == [] and out.frames == ['client_check'] and out.marks == ['client_check']
        assert explain(e.value.__cause__).key == 'client_check'

    def test_raised_by_the_task(self, monkeypatch):
        self.stops(self.scheduler(monkeypatch, server_notice(CHECKED[0])))

    @pytest.mark.parametrize('error', [
        GameNotRunningError('Game died'), GameStuckError('Wait too long'), KeyError('x'),
        EmulatorNotRunningError('x'), None])
    def test_dialog_confirmed_before_it_was_read(self, monkeypatch, error):
        dialog, world = (image_load(collection(f'base/{name}.webp')) for name in ('popup_confirm', 'world_day'))
        monkeypatch.setattr(rescue, 'read_dialog', lambda image: CHECKED[0])
        self.stops(self.scheduler(monkeypatch, error, images=[world, dialog, dialog, world]))

    def test_found_by_the_rescue(self, monkeypatch):
        def stuck(self):
            raise server_notice(CHECKED[0])

        monkeypatch.setattr(UI, 'ui_rescue_main', stuck)
        monkeypatch.setattr('tasks.base.ui.UI.__init__', lambda self, config, device: None)
        self.stops(self.scheduler(monkeypatch, GameStuckError('Wait too long')))

    @pytest.mark.parametrize('seen', ['stuck', 'rescue', 'raised', 'raised by the rescue'])
    def test_a_chore_of_home(self, monkeypatch, seen):
        """Home goes on after a chore that got stuck, but not after this"""
        from tasks.home import home
        dialog, world = (image_load(collection(f'base/{name}.webp')) for name in ('popup_confirm', 'world_day'))
        monkeypatch.setattr(rescue, 'read_dialog', lambda image: CHECKED[0] if image is dialog else '')
        monkeypatch.setattr(home, 'save_error_zip', lambda *_: None)
        out = self.scheduler(monkeypatch, None, images=[world])
        device, rescued, after = out.scheduler.device, [], []
        main = home.Home.__new__(home.Home)
        main.config, main.device = None, device

        def feed():
            if seen == 'raised':
                raise server_notice(CHECKED[0])
            if seen == 'stuck':
                device.dialog_deque.append(dialog)
            raise GameStuckError('Wait too long')

        def ui_rescue_main():
            rescued.append(1)
            if seen == 'raised by the rescue':
                raise server_notice(CHECKED[0])
            # clicked away on the way out
            device.dialog_deque.append(dialog)
            return True

        main.ui_rescue_main = ui_rescue_main
        out.scheduler.Gather = lambda: main.chore(feed) or after.append(1)
        self.stops(out)
        assert not after and len(rescued) == ('rescue' in seen)

    def test_another_dialog_is_restarted_as_before(self, monkeypatch):
        dialog = image_load(collection('base/popup_confirm.webp'))
        out = self.scheduler(monkeypatch, GameNotRunningError('Game died'), images=[dialog] * 3)
        assert out.scheduler._run_task_once('Gather') is False
        assert out.called == ['RestartGame'] and out.frames == []

    def test_dialogs_clicked_away_are_kept(self):
        """The buffer for the error log holds one screenshot by default"""
        class Device(StuckAndClickMixin):
            image = None

        device = Device()
        dialog, world = (image_load(collection(f'base/{name}.webp')) for name in ('popup_confirm', 'world_day'))
        for name, frame in ((POPUP_CONFIRM, dialog), (POPUP_CONFIRM, dialog), (MENU_CLOSE, world), ('KEY_BACK', world)):
            device.image = frame
            device.handle_control_check(name)
        assert len(device.dialog_deque) == 1
        device.image = dialog.copy()
        device.handle_control_check('KEY_BACK')
        assert len(device.dialog_deque) == 2
        for _ in range(20):
            device.image = object()
            device.dialog_record_add(POPUP_CANCEL)
        assert len(device.dialog_deque) == 8
        assert not Device().dialog_deque

    def test_unknown_buttons(self, monkeypatch):
        """Nobody has seen this dialog: after an error the last screenshot is read whatever is on it"""
        monkeypatch.setattr(rescue, 'read_dialog', lambda image: CHECKED[0])
        self.stops(self.scheduler(monkeypatch, GameStuckError('Wait too long')))

    @pytest.mark.parametrize('running,text,stops', [
        (True, CHECKED[0], True), (True, '您已断开连接', False), (False, CHECKED[0], False)])
    def test_planned_restart(self, monkeypatch, running, text, stops):
        done = []
        monkeypatch.setattr('tasks.login.login.find_client_check', rescue.find_client_check)
        monkeypatch.setattr(rescue, 'read_dialog', lambda image: text)
        monkeypatch.setattr(Login, 'app_restart', lambda self: done.append('restart'))
        monkeypatch.setattr('tasks.trial.level.map_level_restore_pending', lambda config, device: None)
        login = Login.__new__(Login)
        login.config = SimpleNamespace(task_delay=lambda **kwargs: None)
        login.device = SimpleNamespace(
            app_is_running=lambda: running, screenshot=lambda: None, image=np.zeros((720, 1280, 3), dtype=np.uint8))
        if stops:
            with pytest.raises(NeedPlayerError):
                login.restart_game()
        else:
            login.restart_game()
        assert done == ([] if stops else ['restart'])
