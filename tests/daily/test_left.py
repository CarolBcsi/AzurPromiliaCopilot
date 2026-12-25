"""What keeps the daily activity below 100 points (tasks/daily/left.py)"""
import json
from contextlib import nullcontext
from pathlib import Path
from types import SimpleNamespace

import pytest

from module.base.lang import set_game_lang
from tasks.daily import left
from tasks.daily.activity import QuestRow
from tasks.daily.calls import daily_quests
from tasks.daily.keywords import (
    ActivityQuest_1, ActivityQuest_3, ActivityQuest_4, ActivityQuest_5, ActivityQuest_6, ActivityQuest_9,
    ActivityQuest_11)
from tasks.daily.left import QUEST_TASKS, quests_left, quests_left_tell

TASKS = {task for tasks in QUEST_TASKS.values() for task in tasks}


def config(off=(), **settings):
    """All tasks are on but `off`"""
    values = {(task, 'Scheduler', 'Enable'): task not in off for task in TASKS} | {
        ('Grow', 'Grow', 'DailyQuest'): True} | settings.get('values', {})
    return SimpleNamespace(
        cross_get=lambda task, group, arg, default=None: values.get((task, group, arg), default),
        batch_set=nullcontext, DailyLeft=SimpleNamespace(Progress=0, Eta=''))


def rows(*open_):
    return [QuestRow('', 0, 1, 'in_progress' if quest in open_ else 'claimed', button=None, quest=quest)
            for quest in daily_quests()]


def test_every_daily_quest_has_a_task():
    # The login is done by starting the game
    assert set(QUEST_TASKS) == set(daily_quests()) - {ActivityQuest_1}
    names = json.loads(Path('module/config/_index/queue.index.json').read_text(encoding='utf-8'))
    assert TASKS <= set(names)


def test_tasks_that_are_off():
    open_ = rows(ActivityQuest_3, ActivityQuest_4, ActivityQuest_5, ActivityQuest_6, ActivityQuest_11)
    line, card = quests_left(config(off=('Grow', 'WorldFight', 'BossDaily')), 40, open_, 'zh-CN')
    assert line == ('日活跃 40/100，还没完成：提升1次角色等级、提升1次灵子等级、提升1次奇波等级（「养成」没有开启）；'
                    '击败或星结1只头目或特异体奇波（「野外头目」没有开启）；星结1只奇波。开着的任务最多做到 60 点')
    assert card == '养成、野外头目 没有开启，最多 60 点'
    # One of its tasks is on
    line, card = quests_left(config(off=('Grow', 'WorldFight')), 40, open_, 'zh-CN')
    assert '野外头目' not in line and card == '养成 没有开启，最多 80 点'


def test_enough_without_them():
    # Nobody has to switch 养成 on for the 100 points
    line, card = quests_left(config(off=('Grow',)), 80, rows(ActivityQuest_3, ActivityQuest_9), 'en-US')
    assert line == ('Daily activity 80/100, still open: 提升1次角色等级 ("Growth" is off); 参与1次任意模式的奇波对决. '
                    'The tasks that are on can reach 100')
    assert card == 'The tasks that are on can reach 100'
    line, card = quests_left(config(), 100, rows(ActivityQuest_3), 'zh-CN')
    assert not line and card == '已满'


def test_a_switch_of_the_task():
    conf = config(values={('Grow', 'Grow', 'DailyQuest'): False})
    line, card = quests_left(conf, 60, rows(ActivityQuest_3), 'zh-CN')
    assert '「养成 - ' in line and card.startswith('养成 - ')


def test_a_quest_not_in_the_list(monkeypatch):
    # JP 12-25: 危機討伐 was open and not found, its row had another button
    warnings = []
    monkeypatch.setattr(left.logger, 'warning', warnings.append)
    found = [row for row in rows() if row.quest.id != 8]
    line, _ = quests_left(config(), 40, found, 'zh-CN')
    assert '完成1次危机讨伐' in line and len(warnings) == 1


@pytest.fixture
def jp():
    set_game_lang('jp')
    yield
    set_game_lang('cn')


def test_words_of_a_japanese_game(jp, monkeypatch):
    lines = []
    monkeypatch.setattr(left.logger, 'info', lines.append)
    conf = config(off=('Grow',))
    quests_left_tell(conf, 40, rows(ActivityQuest_3))
    assert lines == ['デイリー活躍度 40/100、未達成：キャラクターを1回レベルアップする（「キャラ・キボ育成」がオフ）。'
                     'オンのタスクだけでは最大40までです']
    assert conf.DailyLeft.Eta == 'キャラ・キボ育成がオフ、最大40' and conf.DailyLeft.Progress == 40
