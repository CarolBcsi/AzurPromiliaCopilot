"""
The progress 日渡尘影 keeps of a lost stage: how a loss is measured, when the save is stuck, what is told and what
Abyss.GiveUpSave does. 恒溯圜影Ⅶ on 12-19 to 12-25: room 2 lost five times on the clock, no other stage could be fought.
"""
import datetime

import cv2
import numpy as np
import pytest

from module.base.server_day import server_day
from module.config.config import Config
from tasks.abyss.abyss import (
    ABYSS_SAVE_EXIT, GIVEN_UP_DAYS, OCR_ABYSS_CONFIRM_BODY, OCR_ABYSS_SAVED_STAGE, Abyss, AbyssOverToday,
)
from tasks.abyss.keywords import AbyssMode, AbyssStage
from tasks.abyss.save import AbyssSave, RoomMeter, stuck_message
from tasks.base.page import page_abyss
from tasks.combat.boss_catch import BossBar
from tests.combat.test_boss_bar import strip
from tests.sim import SimDevice

VII = AbyssStage.find(20007)


def day(back=0):
    return (datetime.date.fromisoformat(server_day()) - datetime.timedelta(days=back)).isoformat()


def frame(name):
    return cv2.cvtColor(cv2.imread(f'collection/{name}.webp'), cv2.COLOR_BGR2RGB)


class TestRoomMeter:
    def test_bars_of_the_data(self):
        # The boss of room 2 of 恒溯圜影Ⅶ, 「2|3」: 40 % and 60 % of its HP
        assert [room.hp_bars for room in VII.rooms] == [(), (2, 3)]

    @pytest.mark.parametrize('hp_bars, bars, missing', [
        # 12-25: 37 % of the last bar left, 22 % of the boss
        ((2, 3), [(1, .37)], 29),
        ((2, 3), [(2, .5)], 400),
        # Bars not in the data: as many as were seen, all alike
        ((), [(2, .1), (1, .37)], 23),
        ((), [(1, .5)], 100),
        # Nothing done, nothing read
        ((), [(1, 1.)], 999),
        ((2, 3), [], None),
        ((2, 3), [(0, .3), (1, None)], None),
        # An effect over the bar on one look
        ((2, 3), [(1, .38), (1, .37), (1, .02), (1, .37), (1, .36)], 29),
    ])
    def test_missing(self, hp_bars, bars, missing):
        meter = RoomMeter(hp_bars)
        for i, (lives, ratio) in enumerate(bars):
            # The first bar is long gone at the end
            meter.add_bar(BossBar(ratio, lives), now=100. * (lives < 2) + i)
        assert meter.missing == missing

    def test_an_old_read_says_nothing_about_the_end(self):
        meter = RoomMeter()
        meter.add_bar(BossBar(.5, 1), now=100.)
        meter.add_bar(None, now=120.)
        assert meter.missing == 100
        meter.add_bar(None, now=140.)
        assert meter.missing is None

    @pytest.mark.parametrize('clocks, ended', [
        ([300, 40, 13, 9], True), ([300, 14, 2, None], True), ([300, 40], False), ([300, 299, 9], False),
        ([3], False), ([], False),
    ])
    def test_on_clock(self, clocks, ended):
        meter = RoomMeter()
        for seconds in clocks:
            meter.add_clock(seconds)
        assert meter.on_clock is ended

    def test_the_hud(self):
        """剩余 08:21 in a stage of two teams, with a bar of another fight at its place"""
        screen = frame('combat/windup_ring_abyss_boss')
        screen[:75] = strip(9)[:75]
        meter = RoomMeter((2, 3))
        for now in (100., 100.2, 101., 129., 131.):
            meter.look(screen, now)
        # The bar twice a second, the clock seldom while there is much left
        assert list(meter._clocks) == [501, 501] and len(meter._bars) == 4
        assert not meter.on_clock and meter.missing == 405


class TestRecord:
    def test_text(self):
        save = AbyssSave(stage=20007, room=1, lost=3, clock=3, missing=28, level=70, day='2026-12-25', state='told')
        assert save.dump() == '20007:1:3:3:28:70:2026-12-25:told'
        assert AbyssSave.load(save.dump()) == save
        for text in ('', '20007', '20007:1:3:3:28:70', 'a:1:3:3:28:70:2026-12-25:told'):
            assert AbyssSave.load(text) is None

    @pytest.mark.parametrize('lost, clock, missing, stuck', [
        (3, 3, 28, True), (2, 2, 28, False), (3, 2, 28, False), (3, 3, 10, False), (4, 4, -1, False),
        # However it was lost
        (5, 0, -1, True), (5, 5, 2, True),
    ])
    def test_stuck(self, lost, clock, missing, stuck):
        assert AbyssSave(20007, 1, lost=lost, clock=clock, missing=missing).stuck is stuck

    @pytest.mark.parametrize('lang', ('zh-CN', 'en-US'))
    def test_messages(self, lang):
        save = AbyssSave(20007, 1, lost=3, clock=3, missing=28)
        title, lines = stuck_message(lang, '恒溯圜影Ⅶ', save, False)
        content = '\n'.join(lines)
        assert '恒溯圜影Ⅶ' in title and '28%' in content and '放弃挑战' in content
        assert ('自动放弃打不过的进度' if lang == 'zh-CN' else 'Give Up a Stuck Stage') in content
        # Lost by the team falling, no bar read
        content = '\n'.join(stuck_message(lang, '恒溯圜影Ⅶ', AbyssSave(20007, 1, lost=5), False)[1])
        assert '%' not in content and '时间用完' not in content and 'the time ran out' not in content


@pytest.fixture
def sent(monkeypatch):
    sent = []
    monkeypatch.setattr('module.notify.send', lambda config, event, title, lines: sent.append((event, title)) or True)
    return sent


@pytest.fixture
def task(clock, monkeypatch, sent):
    """Returns a function: the Abyss on a device with these frames"""
    def build(device=None):
        main = Abyss(config=Config('template', task='Abyss'),
                     device=device or Screen(clock, {'question': 'abyss/resume_prompt_lost_today'}))
        monkeypatch.setattr(main.config, 'cross_set', lambda *args, **kwargs: None, raising=False)
        for group in (main.config.AbyssLossesToday, main.config.AbyssRetriesToday):
            monkeypatch.setattr(type(group), 'update', lambda self: None)
            monkeypatch.setattr(type(group), 'add', lambda self, value=1: None)
        main.config.AbyssLossesToday.Value = main.config.AbyssRetriesToday.Value = 0
        main.config.GrowTeamLevel.Value = 70
        main.config.Abyss.Misses = ''
        return main

    return build


def name_of(button):
    return str(getattr(button, 'name', button))


class Screen(SimDevice):
    """The question of the stage in progress, and where its buttons go"""

    def __init__(self, clock, frames, ways=()):
        self.frames = {k: frame(v) if isinstance(v, str) else v for k, v in frames.items()}
        self.state = 'question'
        self.ways = dict(ways)
        super().__init__(clock)

    def render(self):
        return self.frames[self.state]

    def on_click(self, button):
        self.state = self.ways.get((self.state, name_of(button)), self.state)

    @property
    def names(self):
        return [name_of(button) for button in self.clicks]


class Meter:
    def __init__(self, on_clock, missing):
        self.on_clock, self.missing = on_clock, missing


def lose(main, resumed=True, room=1, on_clock=True, missing=28, stage=VII):
    main._abyss_room_index = room
    main._abyss_meter = Meter(on_clock, missing)
    main.abyss_progress_kept = True
    main.abyss_stage_record(stage, gained=False, lost=True, resumed=resumed)
    return AbyssSave.load(main.config.Abyss.SaveRecord)


class TestLosses:
    def test_three_on_the_clock_are_told_once(self, task, sent):
        main = task()
        saves = [lose(main, resumed=False), lose(main), lose(main), lose(main)]
        assert [(s.lost, s.clock, s.stuck, s.state) for s in saves] == [
            (1, 1, False, ''), (2, 2, False, ''), (3, 3, True, 'told'), (4, 4, True, 'told')]
        assert sent == [('need_you', '日渡尘影卡在恒溯圜影Ⅶ')]

    def test_a_team_that_fell_starts_the_count_on_the_clock_anew(self, task, sent):
        main = task()
        lose(main, resumed=False)
        lose(main)
        assert not lose(main, on_clock=False, missing=None).stuck
        # The fifth loss in a row is enough
        assert not lose(main).stuck and not sent
        assert lose(main).stuck and len(sent) == 1

    def test_a_fresh_start_or_another_room_is_a_new_save(self, task):
        main = task()
        for _ in range(3):
            lose(main)
        assert lose(main, resumed=False).lost == 1
        assert lose(main, room=0).lost == 1
        assert lose(main, room=0).lost == 2
        # Room 1 won out of the save, room 2 lost: Misses counts seven fights of the stage without a gain by now
        save = lose(main)
        assert main.config.Abyss.Misses.startswith('20007:7:') and (save.lost, save.stuck) == (1, False)

    def test_a_run_cut_off_is_no_loss(self, task):
        """The stage started anew after a save that was stuck, was cut off in the same room and gone on with"""
        main = task()
        for _ in range(4):
            lose(main)
        main.abyss_save_reset(VII)
        assert lose(main).lost == 1

    def test_losses_of_before_the_record_count(self, task, sent):
        """Five losses since 12-19: the next one says it"""
        main = task()
        main.config.Abyss.Misses = '20007:5:70:2026-12-25'
        save = lose(main)
        assert (save.lost, save.clock, save.stuck) == (6, 1, True) and len(sent) == 1

    def test_a_stage_that_keeps_nothing(self, task):
        main = task()
        main.abyss_progress_kept = False
        main.abyss_stage_record(VII, gained=False, lost=True)
        assert main.config.Abyss.SaveRecord == ''

    @pytest.mark.parametrize('kept', (True, False))
    def test_a_stage_that_starts_ends_the_old_record(self, task, monkeypatch, kept):
        """Given up or won by hand, the record of the save is still there"""
        main = task()
        stuck(main)
        main.config.Abyss.GivenUp = f'10007:7:70:{day()};20007:7:70:{day()}'
        records = []
        monkeypatch.setattr(main, 'abyss_stage_open', lambda mode, index: True)
        monkeypatch.setattr(main, 'abyss_teams_fill', lambda stage: kept)
        monkeypatch.setattr(main, 'abyss_buff_choose', lambda *args, **kwargs: None)
        monkeypatch.setattr(main, 'abyss_boxes_claim', lambda *args, **kwargs: None)
        monkeypatch.setattr(main, 'abyss_fight', lambda: records.append(main.config.Abyss.SaveRecord) or True)
        main.abyss_stage_run(AbyssMode.find(2), VII)
        if kept:
            save = AbyssSave.load(records[0])
            assert (save.stage, save.lost, save.stuck, save.state) == (20007, 0, False, '')
            assert main.config.Abyss.GivenUp == f'10007:7:70:{day()}'
        else:
            # Not started: no team
            assert not records and AbyssSave.load(main.config.Abyss.SaveRecord).stuck

    def test_a_room_won_out_of_the_save(self, task, monkeypatch):
        main = task()
        stuck(main)
        main._abyss_stage = VII
        monkeypatch.setattr(main, 'combat_execute_end', lambda: True)
        monkeypatch.setattr(main, 'combat_finish', lambda: None)
        assert main.combat_leftover() and AbyssSave.load(main.config.Abyss.SaveRecord).lost == 0


def stuck(main, back=1, state='told', level=70, lost=3, room=1):
    main.config.Abyss.Misses = f'20007:{lost}:{level}:{day(back)}'
    main.config.Abyss.SaveRecord = AbyssSave(
        20007, room, lost=lost, clock=lost, missing=28, level=level, day=day(back), state=state).dump()


class TestQuestion:
    """The question names 恒溯圜影VII·第2间"""

    def closed(self, main):
        main.device.screenshot()
        with pytest.raises(AbyssOverToday):
            main.handle_abyss_resume()
        return main.device.names == ['ABYSS_DIALOG_CLOSE']

    def clicked(self, main):
        main.device.screenshot()
        assert main.handle_abyss_resume() is True
        return main.device.names

    def test_a_stuck_room_waits_for_the_team(self, task):
        main = task()
        stuck(main)
        assert self.closed(main)

    @pytest.mark.parametrize('kwargs', (
        # The team grew, two days went by, it may be won yet, another room of the stage was lost
        dict(level=60), dict(back=2), dict(lost=2), dict(room=0)))
    def test_it_is_tried_again(self, task, kwargs):
        main = task()
        stuck(main, **kwargs)
        assert self.clicked(main) == ['ABYSS_SAVE_EXIT'] and main.abyss_resumed

    @pytest.mark.parametrize('back', (0, 1, 9))
    def test_given_up_with_the_setting(self, task, back):
        main = task()
        main.config.Abyss.GiveUpSave = True
        stuck(main, back=back)
        assert self.clicked(main) == ['ABYSS_GIVE_UP'] and not main.abyss_resumed

    @pytest.mark.parametrize('kwargs, click', (
        (dict(level=60), 'ABYSS_SAVE_EXIT'), (dict(lost=2), 'ABYSS_SAVE_EXIT'),
        (dict(state='failed', back=2), 'ABYSS_SAVE_EXIT'), (dict(room=0), 'ABYSS_SAVE_EXIT')))
    def test_not_given_up(self, task, kwargs, click):
        main = task()
        main.config.Abyss.GiveUpSave = True
        stuck(main, **kwargs)
        assert self.clicked(main) == [click]

    def test_a_room_not_readable_is_not_given_up(self, task, monkeypatch):
        main = task()
        main.config.Abyss.GiveUpSave = True
        stuck(main, room=0)
        monkeypatch.setattr(OCR_ABYSS_SAVED_STAGE, 'ocr_single_line', lambda image: '当前进度：恒溯圜影VII·第间')
        assert self.clicked(main) == ['ABYSS_SAVE_EXIT']
        # The HUD tells the room then
        monkeypatch.setattr(main, 'is_combat_executing', lambda: True)
        monkeypatch.setattr(main, 'combat_leftover', lambda skip_first_screenshot: True)
        assert main.abyss_resume_fight() and main._abyss_room_check_needed

    def test_no_try_left(self, task, monkeypatch):
        main = task()
        main.config.Abyss.GiveUpSave = True
        stuck(main)
        monkeypatch.setattr(Abyss, 'abyss_tries_left', lambda self: 0)
        assert self.closed(main)


class TestGiveUp:
    def build(self, task, clock, frames=(), ways=()):
        main = task(Screen(clock, {'question': 'abyss/resume_prompt_lost_today', **dict(frames)}, ways))
        main.config.Abyss.GiveUpSave = True
        stuck(main)
        main.device.screenshot()
        return main

    def test_to_the_mode_page(self, task, clock, sent):
        main = self.build(task, clock, {'modes': 'abyss/modes'}, {('question', 'ABYSS_GIVE_UP'): 'modes'})
        main.ui_ensure(page_abyss)
        assert main.device.names == ['ABYSS_GIVE_UP']
        assert AbyssSave.load(main.config.Abyss.SaveRecord).state == 'giving'
        main.abyss_gave_up()
        save = AbyssSave.load(main.config.Abyss.SaveRecord)
        assert (save.lost, save.state) == (0, '') and main.config.Abyss.GivenUp == f'20007:7:70:{day()}'
        assert sent == [('need_you', '已放弃恒溯圜影Ⅶ的进度')]
        # Once
        main.abyss_gave_up()
        assert len(sent) == 1

    def test_the_mode_is_entered_after_it(self, task, clock, monkeypatch):
        main = self.build(task, clock, {'stages': 'abyss/stages'}, {('question', 'ABYSS_GIVE_UP'): 'stages'})
        assert main.handle_abyss_resume()
        main.device.screenshot()
        assert main.abyss_mode_enter(AbyssMode.find(1))
        assert main.config.Abyss.GivenUp == f'20007:7:70:{day()}'

    @pytest.mark.parametrize('gone', (True, False))
    def test_a_run_stuck_behind_the_click(self, task, clock, sent, gone):
        """The next run finds the mode page, or the question again: it does not click a second time"""
        main = self.build(task, clock)
        stuck(main, state='giving')
        if gone:
            main.abyss_gave_up()
            assert main.config.Abyss.GivenUp and sent == [('need_you', '已放弃恒溯圜影Ⅶ的进度')]
            return
        with pytest.raises(AbyssOverToday):
            main.handle_abyss_resume()
        assert main.device.names == ['ABYSS_DIALOG_CLOSE']
        assert AbyssSave.load(main.config.Abyss.SaveRecord).state == 'failed'
        assert sent == [('need_you', '恒溯圜影Ⅶ：请手动放弃挑战')]

    def test_the_question_stays(self, task, clock, sent):
        """The click does nothing: three times, then the player is asked, and not again for this save"""
        main = self.build(task, clock)
        with pytest.raises(AbyssOverToday):
            for _ in range(200):
                main.handle_abyss_resume()
                main.device.screenshot()
        assert main.device.names == ['ABYSS_GIVE_UP'] * 3 + ['ABYSS_DIALOG_CLOSE']
        assert sent == [('need_you', '恒溯圜影Ⅶ：请手动放弃挑战')]
        assert AbyssSave.load(main.config.Abyss.SaveRecord).state == 'failed'
        # Still on screen on the way out: only closed
        main.interval_clear(ABYSS_SAVE_EXIT)
        with pytest.raises(AbyssOverToday):
            main.handle_abyss_resume()
        assert main.device.names[-1] == 'ABYSS_DIALOG_CLOSE' and len(sent) == 1

    @pytest.fixture
    def second(self, task, clock, monkeypatch):
        """Returns a function: the Abyss with a second question of this text on screen. No frame of it: the dialog of a
        dungeon that is left"""
        def build(body, giving_up=True):
            dialog = frame('combat/leave_confirm')
            main = self.build(task, clock, {'second': dialog, 'done': np.zeros_like(dialog)}, {
                ('question', 'ABYSS_GIVE_UP'): 'second', ('second', 'POPUP_CONFIRM'): 'done',
                ('second', 'POPUP_CANCEL'): 'done'})
            if giving_up:
                assert main.handle_abyss_resume()
            else:
                main.device.state = 'second'
            monkeypatch.setattr(OCR_ABYSS_CONFIRM_BODY, 'ocr_single_line', lambda image: body)
            monkeypatch.setattr('tasks.abyss.abyss.save_frame', lambda *args, **kwargs: 'frame.png')
            main.device.clicks.clear()
            main.device.screenshot()
            return main
        return build

    @pytest.mark.parametrize('body', (
        '是否要放弃当前挑战', '重置后需从本关卡第一间开始重新挑战，是否需要重置？', '現在の挑戦を諦めますか？',
        'リセットすると本ステージの最初の部屋から再挑戦する必要があります。リセットしますか？'))
    def test_a_second_question_is_confirmed(self, second, body):
        main = second(body)
        assert main.handle_abyss_resume() is True
        assert main.device.names == ['POPUP_CONFIRM']

    @pytest.mark.parametrize('body', (
        '编队调整后，关卡将被重置，是否放弃当前挑战',
        '編成を調整するとステージがリセットされます。現在の挑戦を放棄しますか？',
        '是否消耗100秘虹晶', ''))
    def test_any_other_is_cancelled(self, second, sent, body):
        main = second(body)
        start = main.device.clock.now
        with pytest.raises(AbyssOverToday):
            for _ in range(200):
                main.handle_abyss_resume()
                main.device.screenshot()
        assert main.device.names == ['POPUP_CANCEL'] and main.device.clock.now - start >= 5
        assert sent == [('need_you', '恒溯圜影Ⅶ：请手动放弃挑战')]

    def test_a_dialog_without_the_click_is_not_touched(self, second):
        main = second('是否要放弃当前挑战', giving_up=False)
        assert main.handle_abyss_resume() is False and not main.device.clicks

    def test_its_stage_waits_for_the_team(self, task):
        main = task()
        for back, level, waits in ((1, 70, True), (GIVEN_UP_DAYS - 1, 70, True), (GIVEN_UP_DAYS, 70, False),
                                   (1, 60, False)):
            stuck(main, back=back, level=level)
            main.config.Abyss.GivenUp = f'20007:{GIVEN_UP_DAYS}:{level}:{day(back)}'
            # Another stage of two teams was lost since, the record is of its save
            lose(main, stage=AbyssStage.find(20003))
            assert main.abyss_stage_waits(VII) is waits
        # One not given up: two days
        main.config.Abyss.GivenUp = ''
        stuck(main, back=2)
        assert main.abyss_stage_waits(VII) is False
