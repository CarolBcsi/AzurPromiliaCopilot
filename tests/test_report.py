import json
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest

from module.base.server_day import server_day
from module.config.config import Config
from module.exception import GameStuckError
from module.history import DayHistory, day_start, week_start
from module.pause import PauseRecord
from module.report import SALE_CAP, event_wait_text, report, report_of
from tasks.daily.daily_quest import DailyQuest
from tasks.event.keywords import GameEvent
from tasks.home.sale import WEEKLY_SALE_CAP
from tasks.kibo.keywords import KiboSpecies
from tasks.shop.keywords import ShopGoods
from tests.test_message_langs import NO_JAPANESE

CN = timezone(timedelta(hours=8))
# Tuesday
NOON = datetime(2026, 12, 22, 12, tzinfo=CN)
YEAR_2020 = datetime(2020, 1, 1, tzinfo=timezone.utc)


class Account:
    """A template config whose dashboard is set with a time, and the history of its days in tmp_path"""

    def __init__(self, folder):
        self.config = Config('template', task='DataUpdate')
        self.folder = str(folder)
        self.history = DayHistory(self.config, folder=self.folder)

    def set(self, now, **values):
        for group, value in values.items():
            task = {'DungeonRunsToday': 'Dungeon'}.get(group, 'Dashboard')
            if isinstance(value, tuple):
                value, total = value
                self.config.cross_set(task, group, 'Total', total)
            self.config.cross_set(task, group, 'Value', value)
            self.config.cross_set(task, group, 'Time', now)

    def done(self, now, task='DataUpdate', error=None):
        return self.history.task_done(task, error is None, error, seconds=60, now=now)


@pytest.fixture
def account(tmp_path, monkeypatch):
    monkeypatch.setattr(DailyQuest, 'quests', {})
    return Account(tmp_path)


def test_days():
    assert server_day(NOON) == '2026-12-22'
    assert server_day(datetime(2026, 12, 23, 3, 59, tzinfo=CN)) == '2026-12-22'
    # 20:00 UTC is 04:00 of the next day on the server
    assert server_day(datetime(2026, 12, 22, 20, tzinfo=timezone.utc)) == '2026-12-23'
    assert day_start('2026-12-22') == datetime(2026, 12, 22, 4, tzinfo=CN)
    assert week_start('2026-12-27') == week_start('2026-12-21') == datetime(2026, 12, 21, 4, tzinfo=CN)


class TestHistory:
    def test_counters_of_the_day(self, account):
        # Yesterday's count is still in the config when the first task of today ends
        account.set(NOON - timedelta(days=1), DungeonRunsToday=6)
        assert account.done(NOON)['gain'] == {}
        account.set(NOON, DungeonRunsToday=2)
        assert account.done(NOON)['gain'] == {'dungeon': 2}
        assert account.done(NOON)['gain'] == {'dungeon': 2}
        account.set(NOON + timedelta(hours=1), DungeonRunsToday=7)
        assert account.done(NOON + timedelta(hours=1))['gain'] == {'dungeon': 7}
        # A new day begins at 0, also when its first count is higher than the last one
        tomorrow = NOON + timedelta(days=1)
        account.set(tomorrow, DungeonRunsToday=8)
        assert account.done(tomorrow)['gain'] == {'dungeon': 8}

    def test_weekly_and_endless_counters(self, account):
        account.set(NOON, HomeOrderWeek=9, KiboShinySeen=4)
        # Never seen before: nobody knows how much of it is of today
        assert account.done(NOON)['gain'] == {}
        later = NOON + timedelta(hours=1)
        account.set(later, HomeOrderWeek=11, KiboShinySeen=5)
        assert account.done(later)['gain'] == {'order': 2, 'shiny_seen': 1}
        monday = NOON + timedelta(days=6)
        account.set(monday, HomeOrderWeek=12, KiboShinySeen=6)
        assert account.done(monday)['gain'] == {'order': 12, 'shiny_seen': 1}

    def test_amounts(self, account):
        account.set(NOON - timedelta(hours=10), Uni=1000)
        account.done(NOON - timedelta(hours=10))
        account.set(NOON, Uni=1500)
        assert account.done(NOON)['amount'] == {'uni': [1000, 1500]}
        # Not readable is no poverty
        account.set(NOON, Uni=0)
        assert account.done(NOON)['amount'] == {'uni': [1000, 1500]}
        # A gap of days says nothing about today
        later = NOON + timedelta(days=3)
        account.set(later, Uni=9000)
        assert account.done(later)['amount'] == {'uni': [9000, 9000]}

    def test_days_are_appended_once(self, account):
        account.set(NOON, DailyActivity=100)
        account.done(NOON)
        assert account.history.days() == []
        account.done(NOON + timedelta(days=1))
        account.done(NOON + timedelta(days=1, hours=2))
        days = account.history.days()
        assert [day['day'] for day in days] == ['2026-12-22']
        assert days[0]['level']['daily'][0] == 100
        assert 'last' not in days[0]
        with open(account.history.log_file, 'a', encoding='utf-8') as f:
            f.write('{"day": "2026-1\n')
        assert [day['day'] for day in account.history.days()] == ['2026-12-22']

    def test_tell_once_a_day(self, account):
        answers = [False, True, True]
        assert account.history.tell('box', lambda: answers.pop(0), now=NOON) is False
        # It did not get through, it is tried again
        assert account.history.tell('box', lambda: answers.pop(0), now=NOON) is True
        assert account.history.tell('box', lambda: answers.pop(0), now=NOON) is False
        assert account.history.tell('box', lambda: answers.pop(0), now=NOON + timedelta(days=1)) is True


def test_cap_of_the_trading_post():
    assert SALE_CAP == WEEKLY_SALE_CAP


class TestReport:
    def _report(self, account, now=NOON, lang='zh-CN'):
        row = account.history.today(now)
        # Whatever a test has in its records, the Japanese report says it without a word of Chinese
        title, lines = report(account.config, row, 'ja-JP', folder=account.folder, now=now)
        assert not NO_JAPANESE.search('\n'.join([title, *lines])), lines
        title, lines = report(account.config, row, lang, folder=account.folder, now=now)
        return title, '\n'.join(lines)

    def test_a_finished_day(self, account):
        account.config.get_all_tasks = lambda: []
        account.set(NOON, DailyActivity=100, WeeklyActivity=60, Uni=2000)
        account.done(NOON, task='DailyQuest')
        account.set(NOON, DungeonRunsToday=4, Uni=5000)
        account.done(NOON, task='Dungeon')
        title, content = self._report(account)
        assert title == 'APC 日报 12-22：日常 100/100'
        assert '日常委托 4 次' in content and '尤尼 +3,000（现有 5,000）' in content
        # Weekly goals are a matter of Sunday
        assert '没有落下的' in content

    def test_what_is_left_and_why(self, account):
        quest = SimpleNamespace(cn='收服1只奇波')
        DailyQuest.quests = {'daily': [SimpleNamespace(quest=quest, title='', current=0, total=1, state='goto')]}
        account.set(NOON, DailyActivity=80, KiboBoxFill=(600, 600))
        account.done(NOON, task='DailyQuest')
        account.done(NOON, task='Abyss', error=GameStuckError('Wait too long'))
        account.done(NOON, task='Home', error=GameStuckError('Wait too long'))
        account.done(NOON, task='Home')
        pause = PauseRecord(account.config, folder=account.folder)
        for _ in range(2):
            pause.fail('Crisis', GameStuckError('x'), reset=NOON + timedelta(hours=16), now=NOON)
        account.config.get_all_tasks = lambda: ['Chest', 'Dungeon', 'Crisis']
        for task, enable in (('Chest', False), ('Dungeon', True), ('Crisis', True)):
            account.config.cross_set(task, 'Scheduler', 'Enable', enable)
            account.config.cross_set(task, 'Scheduler', 'NextRun', YEAR_2020)
        with open(f'{account.folder}/{account.config.config_name}.duel.json', 'w', encoding='utf-8') as f:
            json.dump({'version': 1, 'blocked': ['米砂'], 'quests': ['弗利斯强者对决·一'],
                       'left': {'3006': [1, 'unstarted']}}, f)
        content = self._report(account)[1]
        assert '日常活跃 80/100，还差：收服1只奇波 0/1' in content
        assert '日渡尘影：卡在一个画面不动了' in content
        assert '危机讨伐：卡在一个画面不动了，' in content and '再试' in content
        # It worked in the end
        assert '- 家园' not in content
        assert '今天还没轮到：日常委托' in content and '野外宝箱' not in content
        assert '奇波小屋满了' in content
        assert '米砂' in content
        assert '「弗利斯强者对决·一」后开放下一地区等级（任务页里还没有它）' in content
        # What the player has to do before APC can go to the master
        with open(f'{account.folder}/{account.config.config_name}.duel.json', 'w', encoding='utf-8') as f:
            json.dump({'version': 1, 'quests': ['新芽山谷强者对决·一'], 'left': {'3001': [1, 'other', 1]}}, f)
        content = self._report(account)[1]
        assert '「新芽山谷强者对决·一」后开放下一地区等级（要先由你做完支线「奇波对决地区等级」：找忒拉拉' in content

    def _file(self, account, name, data):
        with open(f'{account.folder}/{account.config.config_name}.{name}.json', 'w', encoding='utf-8') as f:
            json.dump(data, f)

    def test_side_quests(self, account):
        account.config.get_all_tasks = lambda: []
        account.done(NOON)
        skipped = {'1': {'name': '甲', 'target': 1, 'reason': 'photo_minigame'},
                   '2': {'name': '乙', 'target': 0, 'reason': 'no_progress'}}
        skipped.update({str(i): {'name': f'丙{i}', 'target': 0, 'reason': 'items'} for i in range(3, 9)})
        self._file(account, 'side_story', {'day': '2026-12-22', 'skipped': skipped})
        content = self._report(account)[1]
        assert '支线等你来做：甲（要拍照）、丙3（背包里缺要交的物品）' in content and '丙7' not in content
        assert '等 7 条' in content
        assert '第二天再试：乙\n' in content
        # Of an earlier day: the quests may be done since
        self._file(account, 'side_story', {'day': '2026-12-21', 'skipped': skipped})
        assert '支线' not in self._report(account)[1]

    def test_events(self, account):
        account.config.get_all_tasks = lambda: []
        account.set(NOON, DailyActivity=100)
        account.done(NOON)
        end = int((NOON + timedelta(days=9)).timestamp())
        goods = next(g for g in ShopGoods.instances.values() if g.cn == '青华幼狐的回响' and g.unlock_text)
        records = {'10001': {'end': end, 'shop_locked': [goods.id]}, '60001': {'sim': {'left': '2026-12-22'}},
                   '60002': {'sim': {'early': '2026-12-22'}}}
        self._file(account, 'events', {'version': 1, 'events': records})
        content = self._report(account)[1]
        assert '花会缘结之约：打开的页面不是这个活动' in content
        assert '刃鸣！狩猎盛典！：要先完成前面的剧情；也可以在「养成活动」里打开' in content
        assert f'留着货币：青华幼狐的回响（{goods.unlock_text}）' in content
        account.config.cross_set('EventSim', 'EventSim', 'EarlyUnlock', True)
        assert 'APC 没有替你提前解锁' in self._report(account)[1]
        # Another day, and the event is over
        for ident in ('60001', '60002'):
            records[ident]['sim'] = dict.fromkeys(records[ident]['sim'], '2026-12-21')
        records['10001']['end'] = int(NOON.timestamp()) - 60
        self._file(account, 'events', {'version': 1, 'events': records})
        assert '没有落下的' in self._report(account)[1]

    def test_event_rewards_left(self, account):
        account.config.get_all_tasks = lambda: []
        account.set(NOON, DailyActivity=100)
        account.done(NOON)
        end = int((NOON + timedelta(days=2, hours=5)).timestamp())
        tabs = {'栗栗花的大计划': {'since': '2026-12-21', 'day': '2026-12-22', 'end': end}}

        def report():
            self._file(account, 'event_waits', {'version': 1, 'tabs': tabs})
            return self._report(account)[1]

        assert '栗栗花的大计划' not in report()
        account.config.cross_set('Freebies', 'Freebies', 'EventDelivery', False)
        content = report()
        assert '要你自己去做：栗栗花的大计划：还剩 3 天（' in content
        assert '，打开「免费福利 → 活动交付」后 APC 也会做' in content
        # A task that is off would play it
        tabs['花会缘结之约'] = dict(tabs['栗栗花的大计划'], end=end - 3600)
        account.config.cross_set('EventSim', 'Scheduler', 'Enable', False)
        content = report()
        assert '要你自己去做：花会缘结之约：还剩 3 天（' in content
        assert '，打开「养成活动」后 APC 也会做；栗栗花的大计划：' in content
        account.config.cross_set('EventSim', 'Scheduler', 'Enable', True)
        assert '花会缘结之约' not in report()
        # Done since: the last sweep has not seen its dot
        tabs['栗栗花的大计划']['day'] = '2026-12-21'
        assert '没有落下的' in report()

    def test_event_deliveries(self, account):
        account.config.get_all_tasks = lambda: []
        account.set(NOON, DailyActivity=100)
        account.done(NOON)
        end = NOON + timedelta(days=2, hours=5)
        sugar = {'common_item:360004': 5}
        record = {'end': int(end.timestamp()), 'handed': {'day': '2026-12-22', 'ids': [101, 102]},
                  'wait': {'107': {'open': False, 'why': 'short', 'items': sugar}}}

        def report():
            self._file(account, 'events', {'version': 1, 'events': {'30001': record}})
            return self._report(account)[1]

        content = report()
        assert ('栗栗花的大计划：交了第 1、2 份（尘石 x5、桃荔子 x5、软木 x5、汁石 x5），得到'
                '纯粹忆痕 x4、尤尼 x10000、纯澈的星脉结晶 x12\n') in content.split('没做完')[0]
        assert '结束）：第 7 份（还没开放）还差 白糖 x5' in content
        # The next day nothing went in
        record['handed']['day'] = '2026-12-21'
        record['wait'] = {'107': {'open': True, 'why': 'short', 'items': sugar},
                          '103': {'open': True, 'why': 'kept', 'items': {'common_item:317001': 5}}}
        content = report()
        assert '交了第' not in content
        assert '：第 7 份还差 白糖 x5；第 3 份没有交，养成规划或家园还缺 纤维 x5' in content
        # Once in the report, though the notice before the end names it as well
        self._file(account, 'event_waits', {'version': 1, 'tabs': {'栗栗花的大计划': {
            'since': '2026-12-21', 'day': '2026-12-22', 'end': int(end.timestamp())}}})
        assert '要你自己去做' not in report()
        from tasks.event.waiting import EventWait
        wait = EventWait('栗栗花的大计划', GameEvent.find(30001), end, '', 0, {'107': record['wait']['107']})
        assert event_wait_text(wait, 'zh-CN', NOON).endswith('结束），第 7 份还差 白糖 x5')
        assert event_wait_text(wait, 'en-US', NOON).endswith(', delivery 7 is short of 白糖 x5')
        record['wait'] = {'0': {'open': True, 'why': 'talk', 'items': {}}}
        assert '要先做它的活动任务，在家园说一次话' in report()

    def test_crisis_stages_left_out(self, account):
        account.config.get_all_tasks = lambda: []
        account.done(NOON)
        for day, told in (('2026-12-22', True), ('2026-12-21', False)):
            with open(f'{account.folder}/{account.config.config_name}.tiers.json', 'w', encoding='utf-8') as f:
                json.dump({'unproven': {'crisis': {'day': day, 'stages': ['外围清扫', '机会难得']}}}, f)
            content = self._report(account)[1]
            assert ('危机讨伐：自动选关跳过了「外围清扫」、「机会难得」' in content) is told

    def test_planned_gear_in_the_bag(self, account):
        account.config.get_all_tasks = lambda: []
        account.done(NOON)
        loose = {'pieces': {'源千代': ['暗华缭乱', '散月之华']},
                 'whole': {'damage': 1.02, 'who': '源千代', 'hp': 0.61, 'pieces': ['暗华缭乱', '散月之华']},
                 'next': {'damage': 1.08, 'who': '源千代', 'hp': 1.0, 'pieces': ['暗华缭乱 +8'],
                          'missing': {'普通的灵粹': 10}, 'unread': ['移形软壳']}}

        def report(data, hours=0, refused=()):
            when = int((NOON + timedelta(hours=hours)).timestamp())
            self._file(account, 'grow', {'time': when, 'short': [], 'loose': data, 'refused': list(refused)})
            return self._report(account)[1]

        content = report(loose)
        assert '背包里有规划的装备没穿（源千代：暗华缭乱、散月之华）' in content
        assert '全队伤害约 ×1.02，源千代生命 ×0.61' in content
        assert '下一步是暗华缭乱 +8：全队伤害约 ×1.08，还缺普通的灵粹 10、移形软壳（库存还没读到）' in content
        assert '全额返还' in content
        better = {'pieces': loose['pieces'], 'better': loose['next']}
        assert '可以手动换上' in report(better) and '按规划穿戴' in report(better)
        account.config.cross_set('Grow', 'Grow', 'GearEquip', 'plan')
        assert '这次没换上' in report(better)
        # Given up after two runs: named on that day, and not again
        row = {'who': '源千代', 'name': '暗华缭乱', 'gear': 1, 'level': 0, 'runs': 2, 'day': '2026-12-22', 'apc': '1.0'}
        assert '暗华缭乱没能换到源千代身上' in report(better, refused=[row])
        assert '下次养成再试' not in report(better, refused=[{**row, 'name': '暗华缭乱 +8'}])
        assert '没能换到' not in report(better, refused=[{**row, 'day': '2026-12-21'}])
        assert '没能换到' not in report(better, refused=[{**row, 'runs': 1}])
        # Nothing known but that they are there
        assert report({'pieces': loose['pieces']}).count('背包里有规划的装备没穿') == 1
        # Somebody outside the team wears one
        outside = {'pieces': {'源千代': ['暗华缭乱']}, 'better': loose['next']}
        content = report({'pieces': {}, 'outside': outside})
        assert '规划的装备正被队伍以外的角色穿着（源千代：暗华缭乱），按计算换过来后全队伤害约 ×1.08；' in content
        assert '「换给队伍」' in content and '背包里有规划的装备没穿' not in content
        account.config.cross_set('Grow', 'Grow', 'GearOutside', 'take')
        content = report({'pieces': {}, 'outside': outside})
        assert '有两名角色穿着一样的，分不清该换谁的，请手动换' in content and '「换给队伍」' not in content
        content = report({**loose, 'outside': {'pieces': outside['pieces']}})
        assert '（源千代：暗华缭乱）。背包里有规划的装备没穿（源千代：' in content and '「换给队伍」' not in content
        # A run of days ago, and one that found nothing
        assert '规划的装备' not in report(loose, hours=-48) and '规划的装备' not in report({})

    def test_gear_put_on(self, account):
        account.config.get_all_tasks = lambda: []
        account.done(NOON)
        swap = {'day': '2026-12-22', 'who': '源千代', 'old': '燃铁之响 +8', 'new': '暗华缭乱', 'level': 2,
                'what': 'damage', 'from': 2, 'set': '', 'pieces': 0}

        def report(**changes):
            self._file(account, 'grow', {'time': int(NOON.timestamp()), 'swaps': [{**swap, **changes}]})
            return self._report(account)[1]

        assert '换装：源千代：燃铁之响 +8 换成暗华缭乱，从 +2 起全队伤害更高，现在 +2\n' in report()
        assert '，全队伤害更高，现在 +9' in report(**{'from': 0, 'level': 9})
        assert '源千代：空位穿上暗华缭乱，现在 +2\n' in report(old='', what='')
        assert '规划的套装行旅磨锋有 3 件了' in report(set='行旅磨锋', pieces=3)
        assert '换装' not in report(day='2026-12-21')

    def test_queued_kibo_is_ready(self, account):
        account.config.get_all_tasks = lambda: []
        account.done(NOON)
        ready = [{'member': '源千代', 'kibo': '小黑小白', 'level': 80, 'current': '影蝠', 'current_level': 80}]
        # the day of the run, a run of days ago, and TeamSet has swapped it since
        for hours, queue, told in ((0, ready, True), (-48, ready, False), (0, [], False)):
            when = int((NOON + timedelta(hours=hours)).timestamp())
            self._file(account, 'grow', {'time': when, 'short': [], 'kibo': ready})
            self._file(account, 'team', {'kibo_targets': queue})
            assert ('给源千代准备的小黑小白已经升到 Lv80，可以换下影蝠了' in self._report(account)[1]) is told

    def test_stations_of_the_homestead(self, account):
        account.config.get_all_tasks = lambda: []
        account.done(NOON)
        stations = {'1': {'name': {'zh-CN': '磨坊', 'en-US': 'Mill'}, 'stopped_h': 3.5,
                          'causes': {'material': 2., 'not_visited': 1.5}},
                    '2': {'name': '烹饪锅', 'stopped_h': 0.2, 'causes': {}},
                    '3': {'name': '料理铺', 'stopped_h': 9., 'causes': {'not_started': 9.}},
                    '4': {'name': '元素石炉', 'stopped_h': 24., 'causes': {'not_used': 24.}}}
        with open(f'{account.folder}/{account.config.config_name}.home_loop.json', 'w', encoding='utf-8') as f:
            json.dump({'version': 1, 'days': {'2026-12-22': {'stations': stations, 'income': 326000}}}, f)
        content = self._report(account)[1]
        assert '磨坊停工 3.5 小时：缺材料' in content and '烹饪锅' not in content
        assert '料理铺停工 9.0 小时：去过但没有开工' in content and '元素石炉' not in content
        assert '326,000' in content

    def test_home_income_beside_the_plan(self, account):
        account.config.get_all_tasks = lambda: []
        account.done(NOON)
        stations = {'2023': {'name': '工作室', 'stopped_h': 6.2, 'causes': {'material': 6.2},
                             'lacks': {'common_item:303007': 5.0, 'common_item:301001': 1.2}},
                    '13013': {'name': '空铁矿场', 'stopped_h': 24.0, 'causes': {'worker': 24.0},
                              'lacks': {'common_item:303007': 24.0}}}
        day = {'stations': stations, 'income': 980000, 'planned': 1400000, 'hours': 24.0}
        with open(f'{account.folder}/{account.config.config_name}.home_loop.json', 'w', encoding='utf-8') as f:
            json.dump({'version': 1, 'days': {'2026-12-22': day}}, f)
        content = self._report(account)[1]
        assert '家园收入：980,000 硬币，循环模式试算 1,400,000（70%，统计 24 小时）' in content
        assert '空铁矿场停工 24.0 小时：缺人手' in content and '工作室停工 6.2 小时：缺材料（空铁矿）' in content

    def test_home_coins(self, account):
        account.config.get_all_tasks = lambda: []

        def day(hours, coins, least):
            account.set(NOON + timedelta(hours=hours), HomeCoin=coins)
            account.config.cross_set('Dashboard', 'HomeCoin', 'AtLeast', least)
            account.done(NOON + timedelta(hours=hours))
            return [self._report(account, now=NOON + timedelta(hours=hours), lang=lang)[1]
                    for lang in ('zh-CN', 'en-US', 'ja-JP')]

        # 15m on the board is 14 million at least, and the difference of two such numbers is none
        assert '收支：闪亮的硬币 至少 14,000,000\n' in day(0, 14000000, True)[0]
        zh, en, ja = day(1, 15000000, True)
        assert '闪亮的硬币 至少 15,000,000\n' in zh and 'at least 15,000,000' in en and '15,000,000 以上' in ja
        assert '闪亮的硬币 现有 15,479,000\n' in day(2, 15479000, False)[0]
        # From the next day on both ends are known
        assert '闪亮的硬币 +2,754,103（现有 18,233,103）' in day(24, 18233103, False)[0]

    def test_uni_above_a_million(self, account):
        account.config.get_all_tasks = lambda: []

        def day(hours, uni, least=False):
            account.set(NOON + timedelta(hours=hours), Uni=uni)
            account.config.cross_set('Dashboard', 'Uni', 'AtLeast', least)
            account.done(NOON + timedelta(hours=hours))
            return self._report(account, now=NOON + timedelta(hours=hours))[1]

        # Noted as a whole number by an older version, though the bag said 1m: the difference to it is none either
        assert '收支：尤尼 至少 1,000,000\n' in day(0, 1000000)
        assert '收支：尤尼 现有 1,235,260\n' in day(1, 1235260)
        assert '收支：尤尼 +64,740（现有 1,300,000）\n' in day(24, 1300000)
        assert '收支：尤尼 至少 2,000,000\n' in day(25, 2000000, True)
        row = {'day': '2026-12-22', 'amount': {'uni': [1000000, 1235260]}, 'least': {'uni': [False, False]}}
        row = {**account.history.today(NOON), **row}
        lines = '\n'.join(report(account.config, row, 'zh-CN', folder=account.folder, now=NOON)[1])
        assert '尤尼 现有 1,235,260' in lines

    def test_home_coins_of_an_older_version(self, account):
        account.config.get_all_tasks = lambda: []
        row = {**account.history.today(NOON), 'amount': {'coin': [12000000, 15000000], 'uni': [1, 3]}}
        del row['least']
        lines = '\n'.join(report(account.config, row, 'zh-CN', folder=account.folder, now=NOON)[1])
        assert '收支：尤尼 +2（现有 3）、闪亮的硬币 至少 15,000,000\n' in lines

    @pytest.mark.parametrize('sold, note', [
        (7321551, ''), (8100000, '，快满了，还能卖 1,900,000，周一 04:00 重置'),
        (10000000, '，已经卖满，剩下的货等周一 04:00 重置后再卖')])
    def test_week_of_the_trading_post(self, account, sold, note):
        account.config.get_all_tasks = lambda: []
        account.set(NOON, HomeSaleWeek=sold)
        account.done(NOON)
        assert f'本周交易站 {sold:,} / 10,000,000{note}\n' in self._report(account)[1]
        assert f'Trading post sales this week: {sold:,} / 10,000,000' in self._report(account, lang='en-US')[1]
        # On Monday the number is of last week until the next visit
        account.done(NOON + timedelta(days=6))
        assert '交易站' not in self._report(account, now=NOON + timedelta(days=6))[1]

    def test_released_kibo(self, account):
        account.config.get_all_tasks = lambda: []
        wolf, fox = (KiboSpecies.find(name).id for name in ('迅狼', '小芽狐'))
        hours = {-48: [wolf], -1: [fox, wolf], 0: [wolf]}
        self._file(account, 'kibo_box', {'released': [
            {'time': int((NOON + timedelta(hours=h)).timestamp()), 'species_id': i} for h in hours for i in hours[h]]})
        account.set(NOON, KiboBoxFill=(555, 600))
        account.done(NOON)
        assert '放生奇波 3 只：迅狼 ×2、小芽狐。奇波小屋还空 45 格' in self._report(account)[1]
        assert '3 kibo released: 迅狼 ×2, 小芽狐. 45 places free' in self._report(account, lang='en-US')[1]
        # A day without one
        self._file(account, 'kibo_box', {'released': [], 'houses': {}})
        assert '放生' not in self._report(account)[1]

    def test_english_has_no_chinese_of_its_own(self, account):
        account.config.get_all_tasks = lambda: ['Dungeon']
        account.set(NOON, DailyActivity=80, DungeonRunsToday=1, Uni=5)
        account.done(NOON, error=GameStuckError('x'))
        title, content = self._report(account, lang='en-US')
        assert not any('\u4e00' <= c <= '\u9fff' for c in title + content), content

    def test_which_day(self, account):
        account.config.get_all_tasks = lambda: []
        account.set(NOON, DailyActivity=100)
        account.done(NOON)
        folder = account.folder
        evening = NOON + timedelta(hours=10)
        assert '12-22' in report_of(account.config, when=evening, folder=folder, now=evening)[0]
        # After the reset the day before is told, also at the first start in the afternoon after
        for now, when in ((NOON - timedelta(hours=4), None), (NOON + timedelta(hours=3), evening - timedelta(days=1))):
            tomorrow = now + timedelta(days=1)
            due = when + timedelta(days=1) if when else None
            assert '12-22' in report_of(account.config, when=due, folder=folder, now=tomorrow)[0]


class TestDailyReportTask:
    def test_first_run_only_waits_for_the_hour(self, monkeypatch):
        import tasks.tool.daily_report as tool

        sent, delays = [], []
        monkeypatch.setattr(tool, 'send', lambda *a: sent.append(a))
        monkeypatch.setattr(tool, 'report_of', lambda *a, **kw: ('title', ['line']))
        config = Config('template', task='DailyReport')
        config.task_delay = lambda **kw: delays.append(kw)
        tool.DailyReport(config).run()
        assert sent == [] and delays[0]['target'].hour == 22

        config.Scheduler.NextRun = NOON
        tool.DailyReport(config).run()
        assert sent[0][1:] == ('report', 'title', ['line']) and len(delays) == 2
        # The button shows it, without a message and without moving the next one
        config.single_task = True
        tool.DailyReport(config).run()
        assert len(sent) == 1 and len(delays) == 2
