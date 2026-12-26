"""What the scheduler tells the player when it stops, pauses a task or goes on, and what it keeps for the report"""
import re
from datetime import timedelta
from types import SimpleNamespace

import pytest
from alasio.base.scheduler.scheduler import AlasioScheduler, SchedulerError
from alasio.base.scheduler.task_record import TaskRecordError
from alasio.base.timer import getnow

from module.base.server_day import server_day
from module.exception import GameMaintenanceError, GameNotRunningError, GameStuckError, GuideWaitsError, NeedPlayerError
from module.explain import LANGS, explain
from module.config.portable import BUYING
from module.main import NEVER_RUN, Scheduler
from module.pause import PauseEntry
from tests.scheduler import test_pause
from tests.scheduler.test_pause import TaskScheduler, stuck

project = test_pause.project


class Told(TaskScheduler):
    """The hooks of the real scheduler, the messages stay here"""
    notify_pause = Scheduler.notify_pause
    notify_resume = Scheduler.notify_resume


@pytest.fixture
def sent(monkeypatch):
    out = []

    def send(config, event, title, lines):
        out.append((event, title, list(lines)))
        return True

    monkeypatch.setattr('module.notify.send', send)
    return out


@pytest.fixture
def scheduler(sent):
    return Told()


class TestPause:
    def test_guide_is_quoted_at_the_first_pause(self, scheduler, sent):
        scheduler.errors['Dungeon'] = [GuideWaitsError('点击观测一次')]
        assert scheduler._run_task('Dungeon') is False
        (event, title, lines), = sent
        assert event == 'pause' and '新手引导' in title
        assert '引导写着：「点击观测一次」' in lines
        # No second try: the guide is still there
        assert test_pause.minutes(scheduler, 'Dungeon') == 30

    def test_task_stuck_under_a_guide(self, scheduler, sent, monkeypatch):
        monkeypatch.setattr('tasks.base.guide.find_waiting_guide', lambda image: '点击观测一次')
        scheduler.config.ErrorHandling = SimpleNamespace(FirstVisitGuide='stop')
        monkeypatch.setattr(scheduler, '_rescue_game', lambda: pytest.fail('no X answers under a guide'))
        scheduler.errors['Dungeon'] = stuck(1)
        assert scheduler._run_task('Dungeon') is False
        assert scheduler.pause_record.get('Dungeon').reason == 'guide_waits'
        assert '引导写着：「点击观测一次」' in sent[0][2]

    def test_guide_is_skipped_for_a_stuck_task(self, scheduler, sent, monkeypatch):
        monkeypatch.setattr('tasks.base.guide.find_waiting_guide', lambda image: '点击观测一次')
        monkeypatch.setattr('tasks.base.ui.UI.guide_skip', lambda self: True)
        monkeypatch.setattr(scheduler, '_rescue_game', lambda: True)
        scheduler.config.ErrorHandling = SimpleNamespace(FirstVisitGuide='skip')
        scheduler.errors['Dungeon'] = stuck(1)
        assert scheduler._run_task('Dungeon') is False
        # tried again at once, the guide does not come back
        assert scheduler.pause_record.get('Dungeon').reason == 'stuck'
        assert 'Dungeon' not in scheduler.config.next_run and sent == []

    def test_guide_over_the_main_screen_restarts_a_few_times_only(self, scheduler, sent):
        scheduler.config.ErrorHandling = SimpleNamespace(FirstVisitGuide='stop')
        scheduler._guide_look = lambda detail: ('', False)
        scheduler.errors['RestartGame'] = [GuideWaitsError('点击观测') for _ in range(4)]
        for _ in range(3):
            scheduler._run_task('RestartGame')
        assert scheduler.waits == [10, 30, 60]
        assert len(sent) == 1 and '引导写着：「点击观测」' in sent[0][2]
        with pytest.raises(SchedulerError) as e:
            scheduler._run_task('RestartGame')
        assert e.value.__cause__.key == 'guide_stop'
        # the next start counts anew
        assert scheduler.pause_record.get('RestartGame') is None

    def test_no_restart_while_the_guide_stands(self, scheduler, monkeypatch):
        scheduler.config.ErrorHandling = SimpleNamespace(FirstVisitGuide='stop')
        shown = ['点击观测'] * 50 + ['点击返回按钮', 'talk', '点击关闭按钮', '点击关闭按钮']
        scheduler.device.stuck_record_clear = lambda: None
        scheduler.device.screenshot = lambda: shown.pop(0)
        monkeypatch.setattr('tasks.base.guide.guide_on_screen', lambda image: image)
        monkeypatch.setattr('tasks.base.guide.find_waiting_guide', lambda image: '')
        scheduler.errors['RestartGame'] = [GuideWaitsError('点击观测')]
        assert scheduler._run_task('RestartGame') is False
        # it waits while the player goes on with it, a step nobody takes for two looks is for APC
        assert scheduler.waits == [10] * 51 + [2] * 3 and shown == []
        assert scheduler.pause_record.get('RestartGame').tries == {'guide_waits': 1}

    @pytest.mark.parametrize('change', ('restart', 'skip', 'other'))
    def test_player_ends_the_wait_for_a_guide(self, scheduler, monkeypatch, change):
        scheduler.config.ErrorHandling = SimpleNamespace(FirstVisitGuide='stop')
        waits, looks = [], []

        def wait(until):
            waits.append(until)
            if len(waits) > 1:
                return True
            if change == 'restart':
                scheduler.config.next_run['RestartGame'] = getnow()
            elif change == 'skip':
                scheduler.config.ErrorHandling = SimpleNamespace(FirstVisitGuide='skip')
            return False

        monkeypatch.setattr(scheduler, '_restart_wait', wait)
        monkeypatch.setattr(scheduler, '_guide_look', lambda detail: looks.append(1) or ('', False))
        scheduler.errors['RestartGame'] = [GuideWaitsError('点击观测')]
        scheduler._run_task('RestartGame')
        # another setting is no reason to look or to restart early
        assert (len(waits), len(looks)) == ((2, 1) if change == 'other' else (1, 0))

    def test_game_that_can_not_be_looked_at(self, scheduler):
        assert scheduler._guide_look('点击观测') == ('', False)

    def test_only_the_first_pause_of_a_row_is_sent(self, scheduler, sent):
        scheduler.errors['Dungeon'] = stuck(4)
        for _ in range(4):
            scheduler._run_task('Dungeon')
            scheduler._run_task('Gather')
            entry = scheduler.pause_record.get('Dungeon')
            if entry.pauses:
                # The pause is over, else this is a run by the player and starts a new row
                entry.until = getnow() - timedelta(seconds=1)
                scheduler.pause_record.save({'Dungeon': entry})
        assert entry.pauses > 1
        assert [event for event, _, _ in sent] == ['pause']
        _, title, lines = sent[0]
        assert title.startswith('「') and '暂停' in title and 'Dungeon' not in title
        assert '怎么办' in lines[1] and '再试这个任务' in lines[2]

    def test_a_game_that_is_back_is_told(self, scheduler, sent):
        scheduler.errors['RestartGame'] = [GameMaintenanceError('维护')]
        scheduler._run_task('RestartGame')
        scheduler._run_task('RestartGame')
        assert [(event, title) for event, title, _ in sent] == [
            ('pause', '游戏进不去：游戏正在维护'), ('pause', '游戏恢复了')]

    def test_a_task_that_works_again_is_not_told(self, scheduler, sent):
        now = getnow()
        scheduler.notify_resume(PauseEntry(task='Dungeon', reason='stuck', since=now, until=now + timedelta(hours=1)))
        assert sent == []


class TestStop:
    def stop(self, monkeypatch, scheduler, cause):
        def loop(self):
            raise SchedulerError from cause

        monkeypatch.setattr(AlasioScheduler, '_task_loop', loop)
        scheduler.config.task = 'Dungeon'
        with pytest.raises(SchedulerError):
            scheduler._task_loop()

    def test_the_reason_is_sent(self, monkeypatch, scheduler, sent):
        self.stop(monkeypatch, scheduler, NeedPlayerError('no_device'))
        (event, title, lines), = sent
        assert (event, title) == ('stop', 'APC 停了：没找到模拟器')
        assert '模拟器' in lines[1] and lines[2].startswith('停在：')
        assert scheduler.history.today()['tasks']['Dungeon']['error'] == 'no_device'

    def test_the_card_of_the_overview_gets_a_line_per_language(self, monkeypatch, scheduler, sent):
        """The rule is STOP in nowRunning.ts, deploy/patches/0027-frontend-stop-reason.patch"""
        lines = []
        monkeypatch.setattr('module.main.logger.critical', lines.append)
        self.stop(monkeypatch, scheduler, NeedPlayerError('no_device'))
        found = [re.fullmatch(r'Scheduler stopped \[([A-Za-z-]+)\]: (.+)', line) for line in lines]
        reason = explain('no_device')
        assert {m[1]: m[2].split(' | ') for m in found} == {
            lang: [reason.title(lang), reason.cause(lang), reason.step(lang)] for lang in LANGS}

    def test_nothing_works(self, monkeypatch, scheduler, sent):
        scheduler.failure_streak.tasks[:] = ['Dungeon', 'Gather', 'Chest', 'Dungeon', 'Gather']
        self.stop(monkeypatch, scheduler, None)
        assert sent[0][1] == f'APC 停了：{scheduler._stop_reason(None).title()}'
        assert scheduler._stop_reason(None).key == 'nothing_works'

    def test_limit_of_upstream_names_the_last_failure(self, scheduler):
        scheduler._task_error = GameNotRunningError('')
        assert scheduler._stop_reason(TaskRecordError('3 times')).key == 'game_not_running'

    def test_a_failing_message_does_not_hide_the_stop(self, monkeypatch, scheduler):
        def send(*args):
            raise OSError('no network')

        monkeypatch.setattr('module.notify.send', send)
        self.stop(monkeypatch, scheduler, GameStuckError('Wait too long'))


class TestHistory:
    def test_runs_are_counted(self, scheduler):
        scheduler.errors['Dungeon'] = stuck(1)
        scheduler._run_task('Dungeon')
        assert scheduler.history.today()['tasks']['Dungeon']['error'] == 'stuck'
        scheduler._run_task('Dungeon')
        row = scheduler.history.today()['tasks']['Dungeon']
        assert (row['runs'], row['failed'], row['error']) == (2, 1, '')

    def test_a_full_box_is_told_once_a_day(self, monkeypatch, scheduler, sent):
        box = SimpleNamespace(fill=[600, 600])
        monkeypatch.setattr(scheduler.history, 'task_done', lambda *args: {'level': {'box': box.fill}})
        for _ in range(3):
            scheduler._run_task('Gather')
        assert [event for event, _, _ in sent] == ['need_you']

    def test_too_many_lost_cards_are_told_once_a_day(self, monkeypatch, scheduler, sent, lost_cards_file):
        from tasks.kibo.lost_cards import LOST_IN_ROW, LostCards
        from tests.conftest import lost_row
        LostCards(lost_cards_file).add(lost_row(LOST_IN_ROW - 1), special=True)
        scheduler._history_done('KiboCatch', True, None)
        assert sent == []
        LostCards(lost_cards_file).add(lost_row(1), special=True)
        scheduler.config.SpecialKibo = SimpleNamespace(LostCards=0)
        scheduler._history_done('KiboCatch', True, None)
        assert sent == []
        scheduler.config.SpecialKibo.LostCards = LOST_IN_ROW
        for task in ('KiboCatch', 'Chest'):
            scheduler._history_done(task, True, None)
        assert [event for event, _, _ in sent] == ['need_you'] and '特殊奇波' in sent[0][1]
        # The others have a row and a message of their own
        LostCards(lost_cards_file).add(lost_row())
        for task in ('KiboCatch', 'Chest'):
            scheduler._history_done(task, True, None)
        assert len(sent) == 2 and '特殊' not in sent[1][1]

    @pytest.fixture
    def after_home(self, monkeypatch, scheduler):
        """The messages of the others have records of their own"""
        monkeypatch.setattr(scheduler.history, 'task_done', lambda *args: {'level': {}})
        monkeypatch.setattr(scheduler, '_tell_event_shop_closing', lambda: None)
        monkeypatch.setattr(scheduler, '_unstaffed', lambda: [])
        return lambda task='Home': scheduler._history_done(task, True, None)

    def test_a_chore_of_home_that_stays_stuck(self, monkeypatch, after_home, sent, home_stuck_file):
        monkeypatch.setattr('tasks.home.stuck.player_lang', lambda config: 'zh-CN')
        home_stuck_file.save({'feed': [2, server_day()], 'forge': [1, server_day()]})
        after_home()
        assert sent == []
        home_stuck_file.save({'feed': [3, server_day()], 'forge': [1, server_day()]})
        # not after another task, once a day however often it goes on
        after_home('HomeCook')
        assert sent == []
        for visits in (3, 4):
            home_stuck_file.save({'feed': [visits, server_day()], 'forge': [1, server_day()]})
            after_home()
        (event, title, lines), = sent
        assert event == 'need_you' and '「奇波餐桌」连续 3 次' in title and len(lines) == 2
        # each chore has its own
        home_stuck_file.save({'feed': [5, server_day()], 'forge': [3, server_day()]})
        after_home()
        assert len(sent) == 2 and '锻造铺' in sent[1][1]

    def test_a_stuck_chore_that_is_switched_off(self, monkeypatch, after_home, sent, home_stuck_file):
        # nothing ends its row then, and it is no news on any day after
        home_stuck_file.save({'feed': [3, '2026-01-01']})
        after_home()
        assert sent == []

    @pytest.mark.parametrize('lang, name', [('en-US', '"Food table" got stuck 3 times'),
                                            ('ja-JP', '「キボの食堂」が3回続けて')])
    def test_a_stuck_chore_in_the_language_of_the_player(self, monkeypatch, after_home, sent, home_stuck_file, lang,
                                                         name):
        monkeypatch.setattr('tasks.home.stuck.player_lang', lambda config: lang)
        home_stuck_file.save({'feed': [3, server_day()]})
        after_home()
        assert name in sent[0][1] and not any('怎么办' in line for line in sent[0][2])

    def test_a_full_box_told_by_a_throw(self, monkeypatch, scheduler, sent, kibo_box_file):
        # 奇波盘点 is off, or counted long ago
        from tasks.kibo.box_full import KiboBoxFull
        monkeypatch.setattr(scheduler.history, 'task_done', lambda *args: {'level': {'box': [365, 600]}})
        calls = []
        monkeypatch.setattr(scheduler.config, 'task_call', lambda *args, **kwargs: calls.append((args, kwargs)))
        scheduler._history_done('KiboCatch', True, None)
        assert sent == [] and calls == []
        KiboBoxFull(kibo_box_file).add()
        for _ in range(2):
            scheduler._history_done('KiboCatch', True, None)
        assert [event for event, _, _ in sent] == ['need_you']
        # A special kibo waits for it: once more
        KiboBoxFull(kibo_box_file).wait('闪光奇波 库库尔')
        for _ in range(2):
            scheduler._history_done('Chest', True, None)
        assert len(sent) == 2 and '闪光奇波 库库尔' in sent[1][2][-1]
        # Counted once for it, and only for a player who has 奇波盘点 on
        assert calls == [(('KiboBox',), {'force_call': False})]
        KiboBoxFull(kibo_box_file).room()
        KiboBoxFull(kibo_box_file).add()
        # It told so itself
        scheduler._history_done('KiboBox', True, None)
        scheduler._history_done('WorldFight', True, None)
        assert len(calls) == 1 and KiboBoxFull(kibo_box_file).called

    def test_the_first_list_of_an_event_shop_is_told(self, monkeypatch, scheduler, sent):
        from module.base.server_day import server_day
        records = {'10001': {'shop_seen': server_day(), 'shop_plan': [[1001515, 10], [1001514, 4]]}}
        monkeypatch.setattr('tasks.event.record.event_records', lambda config: records)
        monkeypatch.setattr(scheduler.history, 'task_done', lambda *args: {'level': {}})
        for _ in range(2):
            scheduler._history_done('Shop', True, None)
        assert [event for event, _, _ in sent] == ['need_you']
        assert sent[0][2][-1] == '传奇星赐启辉礼盒 x10、永耀之星辰·煌 x4'
        records['10001']['shop_seen'] = '2026-01-01'
        assert scheduler._event_shop_plan() == []

    def test_locked_goods_of_an_event_shop_are_told_once(self, monkeypatch, scheduler, sent):
        records = {'10001': {'shop_locked': [1001513]}}
        monkeypatch.setattr('tasks.event.record.event_records', lambda config: records)
        monkeypatch.setattr('tasks.event.record.event_record_set',
                            lambda config, event, **values: records[event].update(values))
        monkeypatch.setattr(scheduler.history, 'task_done', lambda *args: {'level': {}})
        for _ in range(2):
            scheduler._history_done('Shop', True, None)
        assert [event for event, _, _ in sent] == ['need_you']
        assert sent[0][2][-1] == '青华幼狐的回响: 花会缘结之约4种结局'
        assert records['10001']['shop_told'] == [1001513]

    def test_an_event_shop_that_closes_is_told_once_while_it_is_off(self, monkeypatch, scheduler, sent):
        records = {'10001': {'tab': True, 'end': int((getnow() + timedelta(days=4)).timestamp())}, '99': {'tab': True}}
        monkeypatch.setattr('tasks.event.record.event_records', lambda config: records)
        monkeypatch.setattr('tasks.event.record.event_record_set',
                            lambda config, event, **values: records[str(event)].update(values))
        monkeypatch.setattr(scheduler.history, 'task_done', lambda *args: {'level': {}})
        switches = {}
        monkeypatch.setattr(scheduler.config, 'cross_get', lambda task, group, arg, default=None: switches.get(
            group, default), raising=False)
        scheduler._history_done('Dungeon', True, None)
        assert sent == []
        records['10001']['end'] = int((getnow() + timedelta(days=2)).timestamp())
        # APC buys there: nothing to say
        switches.update(Scheduler=True, ShopEvent=True)
        scheduler._history_done('Dungeon', True, None)
        assert sent == []
        switches.update(Scheduler=False)
        # Without a way to send it the log has it, once, and it is tried again
        with monkeypatch.context() as m:
            m.setattr('module.notify.send', lambda *args: False)
            scheduler._history_done('Dungeon', True, None)
        assert records['10001']['shop_closing'] == 'logged'
        for _ in range(2):
            scheduler._history_done('Dungeon', True, None)
        (event, title, lines), = sent
        assert event == 'need_you' and title.startswith('祖灵战歌: ') and lines[-1].startswith('活动结束：')
        assert records['10001']['shop_closing'] == 'sent'

    def test_rewards_left_in_an_event_are_told_twice_at_most(self, monkeypatch, scheduler, sent):
        now = getnow()
        yesterday, today = server_day(now - timedelta(days=1)), server_day(now)
        tab = {'since': yesterday, 'day': today, 'end': int((now + timedelta(days=5)).timestamp())}
        tabs = {'栗栗花的大计划': tab}
        monkeypatch.setattr('tasks.event.waiting.event_tabs', lambda config: tabs)
        monkeypatch.setattr('tasks.event.waiting.event_tab_told',
                            lambda config, wait, days: tabs[wait.key].update(told=days))
        monkeypatch.setattr(scheduler.history, 'task_done', lambda *args: {'level': {}})
        monkeypatch.setattr(scheduler, '_tell_event_shop_closing', lambda: None)

        def told():
            sent.clear()
            for task in ('Freebies', 'Dungeon', 'Freebies'):
                scheduler._history_done(task, True, None)
            return [lines[-1] for event, _, lines in sent if event == 'need_you']

        assert told() == []
        tab['end'] = int((now + timedelta(days=2, hours=23)).timestamp())
        # Not sent: said again after the next sweep
        with monkeypatch.context() as m:
            m.setattr('module.notify.send', lambda *args: False)
            scheduler._history_done('Freebies', True, None)
        assert 'told' not in tab
        line, = told()
        assert line.startswith('栗栗花的大计划：还剩 3 天（')
        assert told() == []
        tab['end'] = int((now + timedelta(hours=23)).timestamp())
        line, = told()
        assert line.startswith('栗栗花的大计划：还剩 1 天（')
        assert told() == []

    def test_buying_that_went_off_with_the_update_is_told_once(self, monkeypatch, scheduler, sent):
        ran = getnow() - timedelta(hours=8)
        values = {('Shop', 'Scheduler', 'Enable'): False, ('Shop', 'Scheduler', 'NextRun'): ran,
                  ('SpecialExchange', 'Scheduler', 'Enable'): True, ('SpecialExchange', 'Scheduler', 'NextRun'): ran,
                  ('Affinity', 'Affinity', 'Buy'): False, ('Affinity', 'Scheduler', 'NextRun'): ran,
                  # the homestead never ran
                  ('Home', 'HomeTotem', 'Buy'): False, ('Home', 'Scheduler', 'NextRun'): NEVER_RUN}
        monkeypatch.setattr(scheduler.config, 'cross_get', lambda *key, default=None: values.get(key, default),
                            raising=False)
        for _ in range(2):
            scheduler._tell_shop_off()
        (event, title, lines), = sent
        assert event == 'need_you' and '默认关闭' in title and lines[-1] == '商店、角色好感 - 购买礼物'

    def test_a_new_config_is_not_told_later_that_buying_is_off(self, monkeypatch, scheduler, sent):
        values = {(task, group, arg): False for task, group, arg in BUYING}
        values.update({(task, 'Scheduler', 'NextRun'): NEVER_RUN for task, _, _ in BUYING})
        monkeypatch.setattr(scheduler.config, 'cross_get', lambda *key, default=None: values.get(key, default),
                            raising=False)
        scheduler._tell_shop_off()
        # Switched on and off again by the player
        values['Shop', 'Scheduler', 'NextRun'] = getnow()
        scheduler._tell_shop_off()
        assert sent == []

    def test_an_empty_mine_is_told_once_a_day(self, monkeypatch, scheduler, sent):
        from module.base.server_day import server_day
        data = {'unstaffed': ['空铁矿场', '林果园'], 'watched': server_day()}
        monkeypatch.setattr('module.main.ConfigFile', lambda config, name: SimpleNamespace(
            exists=lambda: name == 'labour', load=lambda: data))
        monkeypatch.setattr(scheduler, '_tell_event_shop_closing', lambda: None)
        monkeypatch.setattr(scheduler.history, 'task_done', lambda *args: {'level': {}})
        scheduler._history_done('Gather', True, None)
        assert sent == []
        for _ in range(3):
            scheduler._history_done('Home', True, None)
        assert [event for event, _, _ in sent] == ['need_you']
        assert sent[0][2][-1] == '空铁矿场、林果园'
        # the check of another day says nothing about today
        data['watched'] = '2026-01-01'
        assert scheduler._unstaffed() == []

    def test_history_is_no_reason_to_stop(self, monkeypatch, scheduler):
        def broken(*args):
            raise OSError('disk full')

        monkeypatch.setattr(scheduler.history, 'task_done', broken)
        assert scheduler._run_task('Gather') is True
