import json
import re
import time
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace

import pytest
from alasio.base.image.imfile import image_load
from alasio.testing.screenshot import image

from assets.base.page.asset import MENU_BACK
from assets.base.popup.asset import POPUP_CONFIRM
from assets.grow.kibo.asset import FEED_CHECK, TEAM_CHECK
from assets.kibo.box.asset import RELEASE_PAGE_CHECK
from assets.kibo_grow.asset import FACTOR_DETAIL, ITEM_TIP, PARTNER_CHECK, TRAIN_HELP, VEIN_STAGE, VEIN_TAB_ON
from module.base.button import get_button
from module.base.lang import set_game_lang
from module.config.config import Config
from module.config.config_file import ConfigFile
from tasks.item.keywords import Item
from tasks.kibo import box_full, box_record
from tasks.kibo.box_record import BoxKibo, BoxRecord
from tasks.kibo.keywords import KiboSpecies
from tasks.kibo.shiny import ShinyRecord
from tasks.kibo_grow import grow, train, train_page
from tasks.kibo_grow.feed import FruitCard, KiboFeed, names_of
from tasks.kibo_grow.grow import KiboGrow
from tasks.kibo_grow.plan import GrowLog, fruit_dna
from tasks.kibo_grow.train import TRAIN_LANGS, training_open
from tasks.kibo_grow.train_page import SUPPLY_NAME
from tasks.kibo_planner import model
from tasks.kibo_planner.model import KiboGoal, KiboPlan, kibo_plan_save
from tests.sim import SimDevice

ROOT = Path(__file__).parents[2]
BUG = KiboSpecies.find('小浮蝶')
# The partner of the frames: 4864, without a crown
GRADES = {'hp': 'D', 'atk': 'B', 'def': 'B', 'mdef': 'B', 'crit': 'B', 'spd': 'C'}
GENES = ['锐不可当', '稳重·普通', '洒脱·普通', '倔强·普通']
# The kibo that is trained, after a training of its attack from C to B
TRAINED = {'hp': 'A', 'atk': 'B', 'def': 'D', 'mdef': 'D', 'crit': 'D', 'spd': 'SS'}


@pytest.fixture(autouse=True)
def jp():
    set_game_lang('jp')
    yield
    set_game_lang('cn')


@pytest.fixture(autouse=True)
def own_factor(monkeypatch):
    """The partners of the pictures are 小浮蝶, whose own gold factor keeps every one of them out: here it does not"""
    stays = train.partner_stays
    for module in (train, train_page):
        monkeypatch.setattr(module, 'partner_stays', lambda kibo, trained, rules: stays(kibo.found(), trained, rules))
    return stays


def bug(score=4864, col=1, **kwargs):
    data = dict(name='小浮蝶', level=1, stats=dict(GRADES), genes=list(GENES), gold=1, reads=2, marked=int(time.time()),
                affinity=1)
    data.update(kwargs)
    return BoxKibo(house=3, row=0, col=col, score=score, species_id=BUG.id, **data)


def frame(name):
    return image_load(str(ROOT / f'collection/kibo_grow/{name}.webp')).copy()


@pytest.fixture
def folder(tmp_path, monkeypatch):
    """The side files of the config in a folder of the test"""
    for module in (box_full, box_record, grow, model, train, train_page):
        monkeypatch.setattr(module, 'ConfigFile', lambda config, name: ConfigFile(config, name, folder=str(tmp_path)))
    return tmp_path


def goal(name, kind='combat_build', **kwargs):
    species = KiboSpecies.find(name)
    return KiboGoal(goal_id=name, pillar=1, kind=kind, species_id=species.id, species_name=name, owner='', **kwargs)


def plan_save(config, *goals):
    """The growth plan of a player whose 小浮蝶 fights, and more goals"""
    kibo_plan_save(config, KiboPlan(goals=[goal('森彩灵蝶', current_species_id=BUG.id), *goals]))


class TestPages:
    @image('kibo_grow/jp_train_feed.webp')
    def test_feed(self, main: KiboGrow):
        assert main.train_marked() and main.appear(FEED_CHECK) and not main.appear(TRAIN_HELP)
        species, _, score = main.feed_kibo_parse()
        assert (species, score) == (BUG, 6012)

    @image('kibo_grow/jp_feed_bright.webp')
    def test_feed_bright(self, main: KiboGrow):
        """A bright kibo behind the title, JP 12-28: the page was not known, and each loop on it waited to its end"""
        assert main.appear(FEED_CHECK) and main.fruits_gone() and not main.fruits_shown()
        species, level, score = main.feed_kibo_parse()
        assert (species.cn, level, score) == ('森彩灵蝶', 65, 9427)
        # Over grounds between that one and the dark one of test_feed()
        bright, dark = frame('jp_feed_bright'), frame('jp_train_feed')
        for share in (0.25, 0.5, 0.75):
            main.device.set_image((bright * share + dark * (1 - share)).astype('uint8'))
            assert main.appear(FEED_CHECK), share

    @image('kibo_grow/jp_feed_special.webp')
    def test_feed_special(self, main: KiboGrow):
        """異彩のモルフォーレ: the end of the name was cut off, and the word before it was not known"""
        assert main.feed_kibo_parse()[0].cn == '森彩灵蝶' and main.feed_look == '异色'

    @image('kibo_grow/jp_feed_long.webp')
    def test_feed_long(self, main: KiboGrow):
        """ギガンシャウラ, seven letters are more than the field had, and the pencil behind it reads as ー"""
        assert main.feed_kibo_parse()[0].jp == 'ギガンシャウラ' and main.feed_look == ''

    @image('team/jp_squad_page.webp')
    def test_squad_title(self, main: KiboGrow):
        """编队 with a tree behind the title: 0.84 of the one template, cut wide with a kibo and the sky in it"""
        assert main.appear(TEAM_CHECK) and not main.appear(FEED_CHECK)
        # The list of the squads over it is another page
        main.device.set_image(image_load(str(ROOT / 'collection/kibo_skill/jp_squad_list_bottom.webp')))
        assert not main.appear(TEAM_CHECK)

    @image('kibo_grow/jp_factors_2.webp')
    def test_factors(self, main: KiboGrow):
        assert main.appear(FACTOR_DETAIL)
        assert [dna.cn for dna in main.factors_parse()] == ['锐不可当', '悠闲·普通']

    @image('kibo_grow/jp_fruits_factor.webp')
    def test_fruits(self, main: KiboGrow):
        """The 因子果实 of the JP list. The ー of the kibo is no minus of a fruit"""
        assert main.fruits_shown() and not main.fruits_chosen() and not main.appear(FACTOR_DETAIL)
        names = names_of(item for item in Item.instances.values() if item.type == grow.FACTOR_FRUIT_TYPE)
        cards = main.fruits_parse(names)
        assert [(fruit_dna(card.text).cn, card.x) for card in cards] == [('朴实·卓越', 40), ('敏锐·优良', 314)]

    @image('kibo_grow/jp_factor_chosen.webp')
    def test_factor_chosen(self, main: KiboGrow):
        """敦厚·优良 chosen, JP 12-28: it was given back"""
        assert main.fruits_shown() and main.fruits_chosen() == [(40, 160)]
        assert [main.fruit_is_chosen(FruitCard('', x, 159, '')) for x in (40, 314)] == [True, False]

    @image('kibo_grow/jp_vein_infuse.webp')
    def test_vein(self, main: KiboGrow):
        assert main.appear(VEIN_TAB_ON) and main.appear(VEIN_STAGE) and main.appear(FEED_CHECK)
        assert main.vein_state() == (1, 'infuse', 818)
        for name in ('jp_train_feed', 'jp_feed_bright', 'jp_factors_2'):
            main.device.set_image(frame(name))
            assert not main.appear(VEIN_TAB_ON) and not main.appear(VEIN_STAGE), name

    def test_feed_others(self):
        """No other JP page comes near the title: a feeding spends"""
        templates = get_button(FEED_CHECK).templates
        feeding = ('jp_train_feed', 'jp_feed_bright', 'jp_feed_special', 'jp_feed_long', 'jp_factors_2',
                   'jp_fruits_factor', 'jp_vein_infuse', 'jp_factor_chosen', 'jp_factor_fed')
        files = [file for name in ('kibo_grow', 'kibo', 'kibo_skill', 'team') for file in
                 sorted((ROOT / 'collection' / name).glob('jp_*.webp')) if file.stem not in feeding]
        assert len(files) > 30
        for file in files:
            picture = image_load(str(file))
            for template in templates:
                assert template.match(picture, similarity=0).similarity < 0.65, file.stem

    def test_feed_cn(self):
        """The CN title keeps the common limit. One template: its glyph is found on both pages"""
        set_game_lang('cn')
        templates = get_button(FEED_CHECK).templates
        assert [template.similarity for template in templates] == [0.85]
        for name in ('feed_bat', 'potential_feed'):
            assert any(template.match(frame(name)) for template in templates), name

    @image('kibo_grow/feed_bat.webp')
    def test_no_mark(self, main: KiboGrow):
        assert not main.train_marked()

    @image('kibo_grow/jp_train_stats.webp')
    def test_stats(self, main: KiboGrow):
        assert main.appear(TRAIN_HELP) and not main.appear(PARTNER_CHECK) and not main.appear(FEED_CHECK)

    @image('kibo_grow/jp_train_list.webp')
    def test_list(self, main: KiboGrow):
        assert main.appear(PARTNER_CHECK) and main.appear(TRAIN_HELP)
        assert main.train_grades() == TRAINED
        assert main.train_stat() == 'atk' and not main.train_ready()
        assert [card[2] for card in main.train_cards()] == [6747, 5663]

    @image('kibo_grow/jp_train_moving.webp')
    def test_moving(self, main: KiboGrow):
        """The grades float in: none is read before they stand still"""
        assert main.appear(PARTNER_CHECK) and main.train_grades() == {}

    @image('kibo_grow/train_no_partner.webp')
    def test_cn(self, main: KiboGrow):
        set_game_lang('cn')
        assert main.appear(PARTNER_CHECK) and main.train_stat() == 'atk' and not main.train_ready()
        assert main.train_grades() == {'hp': 'B', 'atk': 'B', 'def': 'B', 'mdef': 'B', 'crit': 'S', 'spd': 'B'}
        assert main.train_cards() == []

    @image('kibo_grow/jp_train_partner.webp')
    def test_partner(self, main: KiboGrow, own_factor):
        assert main.train_ready()
        assert sorted(card[2] for card in main.train_cards()) == [4864, 5663, 6459, 6535, 6747, 6759, 6874]
        blank = replace(bug(), stats={}, genes=[], gold=0)
        assert main.train_panel(blank) == bug(marked=blank.marked)
        assert main.train_panel(bug(score=4865)) is None
        # Without the fixture: the factor on the panel is enough to keep it
        assert own_factor(main.train_panel(blank), bug(6012, 5), train.TrainRules()) == '有金色因子'

    @image('kibo_grow/jp_train_crown.webp')
    def test_crown(self, main: KiboGrow):
        """A crown moves the number: a partner with one never compares"""
        assert main.train_ready() and main.train_panel(bug(score=5663)) is None

    @image('kibo_grow/jp_train_tip.webp')
    def test_tip(self, main: KiboGrow):
        assert main.appear(ITEM_TIP) and main.tip_parse(SUPPLY_NAME) == 1740 and main.tip_parse('尤尼') == 0

    @image('kibo_grow/jp_train_confirm.webp')
    def test_confirm(self, main: KiboGrow):
        assert main.appear(RELEASE_PAGE_CHECK)
        assert main.train_page_right(bug()) and not main.train_page_right(bug(score=5663))
        # A second item, or more than one of the first: something was put into this kibo
        page = main.device.image = main.device.image.copy()
        page[310:425, 860:990] = page[310:425, 700:830]
        assert not main.train_page_right(bug())

    @image('kibo_grow/jp_train_confirm.webp')
    def test_refund(self, main: KiboGrow, monkeypatch):
        for count, right in ((0, False), (1, True), (2, False), (26, False)):
            monkeypatch.setattr(train_page, 'release_page_rewards', lambda image, count=count: count)
            assert main.train_page_right(bug()) == right

    @image('kibo_grow/jp_train_result.webp')
    def test_result(self, main: KiboGrow):
        assert not any(main.appear(asset) for asset in (PARTNER_CHECK, TRAIN_HELP, RELEASE_PAGE_CHECK, FEED_CHECK))


class TestOpen:
    def test_open(self, folder):
        """In no language yet, and by a file made by hand for the config it names"""
        assert TRAIN_LANGS == ()
        config = Config('template')
        file = folder / f'{config.config_name}.train_open.json'
        good = json.dumps({'version': 1, 'config': config.config_name})
        for content in (None, '{}', '{"config": "other"}', '{"config": ', '[]', good.replace('1', '2')):
            if content is not None:
                file.write_text(content, encoding='utf-8')
            assert not training_open(config), content
        file.write_text(good, encoding='utf-8')
        assert training_open(config)

    def test_nobody_writes_the_file(self):
        names = [path.name for part in ('module', 'tasks', 'deploy') for path in (ROOT / part).rglob('*.py')
                 if re.search(r"""['"./]train_open\b['".]""", path.read_text(encoding='utf-8'))]
        assert names == ['train.py']

    def test_run(self, clock, monkeypatch, folder):
        main = KiboGrow(Config('template'), device=SimDevice(clock))
        assert not main.training_on()
        main.config.KiboGrow.Training = True
        assert not main.training_on()
        monkeypatch.setattr(train, 'TRAIN_LANGS', ('jp',))
        assert main.training_on()


class TestRun:
    @pytest.fixture
    def main(self, clock, monkeypatch, folder):
        main = KiboGrow(Config('template'), device=SimDevice(clock))
        self.trained = []
        monkeypatch.setattr(main, 'kibo_queue_enter', lambda row: True)
        monkeypatch.setattr(main, 'feed_kibo_read', lambda: (BUG, 40, 6012))
        monkeypatch.setattr(main.config, 'task_delay', lambda **kwargs: None)
        self.queue = True
        monkeypatch.setattr(main.config, 'cross_get', lambda task, group, arg, default: (
            self.queue if arg == 'QueueKibo' else default))
        monkeypatch.setattr(main, 'train_kibo', lambda species, score, house, log: self.trained.append(
            (species.cn, score, house)) or True)
        record = BoxRecord.for_config(main.config)
        record.house_set(3, [bug()])
        record.save()
        plan_save(main.config)
        rows = [{'kibo': name, 'house': 5, 'row': 1, 'col': 2, 'member': '末音'} for name in ('星云伊欧', '小浮蝶')]
        train_page.ConfigFile(main.config, 'team').save({'kibo_targets': rows})
        return main

    def test_queue(self, main):
        """The leveling queue of TeamSet, only a kibo with a spare one of its species"""
        assert [log.kibo for log in main.train_queue()] == ['末音:小浮蝶'] and self.trained == [('小浮蝶', 6012, 5)]

    def test_stopped(self, main):
        main.train_stopped = True
        assert main.train_queue() == [] == self.trained

    def test_carry_only(self, main):
        main.config.KiboGrow.Members = 'carry'
        assert main.train_queue() == [] == self.trained

    def test_queue_not_raised(self, main):
        self.queue = False
        assert main.train_queue() == [] == self.trained

    @pytest.mark.parametrize('opened', [True, False])
    def test_closed(self, main, monkeypatch, opened):
        """The setting alone uses nothing up"""
        monkeypatch.setattr(grow, 'grow_targets', lambda plan, carry: [])
        main.config.KiboGrow.Training = True
        if opened:
            monkeypatch.setattr(train, 'TRAIN_LANGS', ('jp',))
        main.record.save({'trained': ['before']})
        main.run()
        assert len(self.trained) == opened and main.record.load()['trained'] == ['before']

    @pytest.mark.parametrize('wanted, opened, due, single, waits', [
        (True, True, True, False, True), (True, True, False, False, False), (True, True, True, True, False),
        (True, False, True, False, False), (False, True, True, False, False)])
    def test_after_the_box(self, main, monkeypatch, wanted, opened, due, single, waits):
        """The training waits for the look of KiboBox, which calls the task again. Nothing else does"""
        delays = []
        monkeypatch.setattr(main.config, 'task_delay', lambda **kwargs: delays.append(kwargs))
        monkeypatch.setattr(main.config, 'single_task', single)
        monkeypatch.setattr(main.config, 'get_task_schedule', lambda: (
            [SimpleNamespace(TaskName=name) for name in ['KiboGrow'] + ['KiboBox'] * due], []))
        target = SimpleNamespace(goal=SimpleNamespace(owner='末音'), name='小浮蝶', final=BUG)
        monkeypatch.setattr(grow, 'grow_targets', lambda plan, carry: [target])
        grown = []
        monkeypatch.setattr(main, 'character_enter', lambda: None)
        monkeypatch.setattr(main, 'roster_team_rows', lambda: [0])
        monkeypatch.setattr(main, 'grow_one', lambda *args: grown.append(main.train_later))
        monkeypatch.setattr(main, 'kibo_leave', lambda: None)
        monkeypatch.setattr(train, 'TRAIN_LANGS', ('jp',) * opened)
        main.config.KiboGrow.Training = wanted
        main.run()
        assert delays == [dict(server_update=True)] and grown == [waits]
        assert len(self.trained) == (wanted and opened and not waits)


class TestNamed:
    """KiboGrow.TrainingKibo, the kibo a player wants trained beside those that fight"""

    @pytest.fixture
    def main(self, clock, monkeypatch, folder):
        main = KiboGrow(Config('template'), device=SimDevice(clock))
        self.trained, self.entered, self.score = [], [], 6012
        monkeypatch.setattr(main, 'kibo_queue_enter', lambda row: self.entered.append(row) or True)
        monkeypatch.setattr(main, 'feed_kibo_read', lambda: (BUG, 40, self.score))
        monkeypatch.setattr(main, 'train_kibo', lambda species, score, house, log: self.trained.append(
            (species.cn, score, house)) or True)
        record = BoxRecord.for_config(main.config)
        trained = replace(bug(score=6012, level=40), house=15, row=4, col=3)
        record.house_set(3, [bug()])
        record.house_set(15, [trained], now=1000)
        record.save()
        plan_save(main.config)
        return main

    def test_trained(self, main):
        main.config.KiboGrow.TrainingKibo = '\n小浮蝶 15-5-4\n'
        assert [log.kibo for log in main.train_named()] == ['小浮蝶 15-5-4']
        # The place as TeamSet counts it, ten a row
        assert self.entered == [{'kibo': '小浮蝶', 'house': 15, 'row': 2, 'col': 7}]
        assert self.trained == [('小浮蝶', 6012, 15)]

    @pytest.mark.parametrize('text', [
        '', '小浮蝶', '没有这种 15-5-4', '小浮蝶 15-5-3', '火花雀 15-5-4', '小浮蝶 3-1-2'])
    def test_not_entered(self, main, text):
        """No kibo, another species or nothing on the place. The last one: the only partner there is is the one named"""
        main.config.KiboGrow.TrainingKibo = text
        assert main.train_named() == [] == self.entered == self.trained

    def test_other_score(self, main):
        """Raised since, or another one of its species: KiboBox looks first"""
        main.config.KiboGrow.TrainingKibo = '小浮蝶 15-5-4'
        self.score = 6100
        log, = main.train_named()
        assert self.trained == [] and '等下次盘点核对过再练' in log.actions[0]
        assert BoxRecord.for_config(main.config).times[15] == 0

    def test_stopped(self, main):
        main.config.KiboGrow.TrainingKibo, main.train_stopped = '小浮蝶 15-5-4', True
        assert main.train_named() == [] == self.entered

    def test_who_it_was(self, main):
        """After a sorting by hand another 小浮蝶 may stand on the place: nothing is trained, and nothing used up"""
        main.config.KiboGrow.TrainingKibo = '小浮蝶 15-5-4'
        assert len(main.train_named()) == 1
        first = main.record.load()['named']
        assert first == {'小浮蝶 15-5-4': {'score': 6012, 'level': 40, 'stats': GRADES}}

        def stand(**kibo):
            record = BoxRecord.for_config(main.config)
            record.house_set(15, [replace(bug(**{**dict(score=6012, level=40), **kibo}), house=15, row=4, col=3)])
            record.save()
            return main.train_blocked(record.kibo), len(main.train_named())
        # A training and a few levels made it better
        assert stand(score=6300, level=42, stats={**GRADES, 'crit': 'A'}) == ('', 1)
        why, trained = stand(score=5000, level=40)
        assert '小浮蝶 15-5-4（盘点里这个位置是小浮蝶 评分5000，要的就是现在这只就删掉这行' in why and not trained
        # As good, but one of its grades was better
        why, trained = stand(score=6400, level=42)
        assert why and not trained
        assert main.record.load()['named']['小浮蝶 15-5-4']['score'] == 6300
        # Taken out and written again
        main.config.KiboGrow.TrainingKibo = ''
        assert main.train_blocked([]) == '' and main.record.load()['named'] == {}
        main.config.KiboGrow.TrainingKibo = '小浮蝶 15-5-4'
        assert stand(score=5000, level=40) == ('', 1)

    def test_moved(self, main):
        main.config.KiboGrow.TrainingKibo = '小浮蝶 15-5-4'
        main.train_named()
        record = BoxRecord.for_config(main.config)
        record.house_set(15, [replace(bug(), house=15, col=0)])
        record.house_set(3, [bug(score=6012, col=5, level=40)])
        assert '（盘点里这个位置是空的，原来那只在 3-1-6）' in main.train_blocked(record.kibo)

    def test_house_not_read(self, main):
        main.config.KiboGrow.TrainingKibo = '小浮蝶 7-1-1'
        why = main.train_blocked(BoxRecord.for_config(main.config).kibo)
        assert '空的，或者 7 号小屋还没盘点过' in why

    def test_line_not_understood(self, main):
        """The other lines are right, but one of the partners may be the one the player means"""
        main.config.KiboGrow.TrainingKibo = '小浮蝶 15-5-4\n小浮蝶'
        assert main.train_named() == [] == self.trained
        assert '看不懂' in main.train_blocked(BoxRecord.for_config(main.config).kibo)

    def test_order(self, main, monkeypatch):
        """What the player names comes before the leveling queue, and the queue only without `carry`"""
        order = []
        monkeypatch.setattr(main, 'train_named', lambda: order.append('named') or [])
        monkeypatch.setattr(main, 'train_queue', lambda: order.append('queue') or [])
        monkeypatch.setattr(main, 'training_on', lambda: True)
        monkeypatch.setattr(main.config, 'single_task', True)
        monkeypatch.setattr(main.config, 'task_delay', lambda **kwargs: None)
        monkeypatch.setattr(grow, 'grow_targets', lambda plan, carry: [])
        main.run()
        assert order == ['named', 'queue']


class Training(SimDevice):
    """
    The pages of one training from the frames: the crit rate of a kibo from D, 4864 is the partner. What differs from
    the frames is painted: 训练 grey as long as no partner is picked, the white disc on the crit rate.
    """
    screenshot_cost = 0.3

    def __init__(self, clock, lose=''):
        self.page, self.times, self.lose, self.names = 'feed', 0, lose, []
        shown, plain = frame('jp_train_partner'), frame('jp_train_list')
        grey = (slice(640, 700), slice(840, 1220))
        after = shown.copy()
        after[(slice(120, 170), slice(980, 1060))] = plain[(slice(120, 170), slice(980, 1060))]
        for picture in (shown, after):
            # Of the six discs the crit rate has the white one
            picture[343:372, 768:773], picture[197:226, 1185:1190] = 250, 90
        self.frames = {
            'feed': frame('jp_train_feed'), 'stats': frame('jp_train_stats'), 'picked': shown,
            'confirm': frame('jp_train_confirm'), 'show': frame('jp_train_result'), 'tip': frame('jp_train_tip')}
        before = after.copy()
        before[grey] = plain[grey]
        self.frames['list'] = before
        done = before.copy()
        # D becomes B: the letter of the attack, which is one
        done[299:328, 829:860], done[180:480, 60:430] = before[208:237, 1098:1129], plain[180:480, 60:430]
        self.frames['done'] = done
        super().__init__(clock)

    def render(self):
        if self.page == 'left':
            # After 确认 the partners show for a moment
            self.times += 1
            if self.times > 6:
                self.page = 'show'
        return self.frames.get(self.page, self.frames['picked'])

    def on_click(self, button):
        name = str(button)
        self.names.append(name)
        after = {
            ('feed', 'TRAIN_ENTER'): 'stats', ('stats', 'TRAIN_STAT'): 'list', ('list', 'TRAIN_SUPPLY'): 'tip',
            ('tip', 'TIP_CLOSE'): 'list', ('list', 'MENU_BACK'): 'feed', ('list', 'TRAIN_PARTNER'): 'picked',
            ('picked', 'TRAIN_START'): 'confirm', ('confirm', 'RELEASE_PAGE_OK'): 'left',
            ('show', 'POPUP_BLANK'): 'done', ('confirm', 'RELEASE_PAGE_CANCEL'): 'picked',
            ('picked', 'MENU_BACK'): 'feed', ('done', 'MENU_BACK'): 'feed'}
        if (self.page, name) != self.lose:
            self.page = after.get((self.page, name), self.page)


class TestTraining:
    @pytest.fixture
    def main(self, clock, monkeypatch, folder):
        """Everything but the way through the box, with the crit rate as the only stat worth a training"""
        monkeypatch.setattr(train, 'train_stats', lambda species: ['crit'])
        monkeypatch.setattr(train, 'TRAIN_LANGS', ('jp',))
        main = KiboGrow(Config('template'), device=Training(clock))
        plan_save(main.config)
        monkeypatch.setattr(main, 'ui_ensure', lambda page: setattr(main.device, 'page', 'box'))
        monkeypatch.setattr(main, 'train_return', lambda *args: setattr(main.device, 'page', 'feed') or True)

        def read(self, house, rows, record):
            for kibo in rows:
                record.replace(replace(kibo, reads=kibo.reads + 1))
            return True

        monkeypatch.setattr(train_page.KiboBox, 'box_confirm_reads', read)
        return main

    @staticmethod
    def box(main, *kibo):
        record = BoxRecord.for_config(main.config)
        record.house_set(3, kibo)
        record.save()

    def run(self, main):
        main.device.screenshot()
        log = GrowLog(kibo='小浮蝶')
        assert main.train_kibo(BUG, 6012, 1, log)
        assert main.device.page == 'feed'
        return log.actions

    def test_all(self, main):
        """The frames of one training from 奇波喂食 to 奇波喂食"""
        self.box(main, bug(reads=1), bug(score=5555, col=2, locked=True))
        said = self.run(main)
        assert len(said) == 1 and '暴击率 D -> B' in said[0] and '评分4864' in said[0]
        names = main.device.names
        assert names.count('RELEASE_PAGE_OK') == names.count('TRAIN_PARTNER') == names.count('TRAIN_START') == 1
        record = BoxRecord.for_config(main.config)
        assert [k.score for k in record.kibo] == [5555] and len(record.gone) == 1 and record.times[3] > 0
        rows = main.record.load()['trained']
        assert [(row['stat'], row['from'], row['to']) for row in rows] == [('暴击率', 'D', 'B')]
        assert not main.train_stopped

    @pytest.mark.parametrize('change', [
        dict(level=20), dict(locked=True), dict(used=True), dict(working=True), dict(marked=0), dict(any_crown=True),
        dict(gold=2), dict(rare=True), dict(genes=['锐不可当', '开朗·优良']), dict(sign='标记')])
    def test_no_partner(self, main, change):
        """By the record there is no partner: 潜能训练 is not even opened"""
        self.box(main, bug(**change))
        assert self.run(main) == [] and main.device.names == []

    @pytest.mark.parametrize('setting, untouched', [(False, True), (True, False), (True, True)])
    def test_caught(self, main, monkeypatch, setting, untouched):
        """A partner of Lv.21 only by the setting, and only after a look at its exp"""
        looks = []
        monkeypatch.setattr(main, 'train_untouched', lambda kibo, record: looks.append(kibo.score) or untouched)
        main.config.KiboGrow.TrainingCaught = setting
        self.box(main, bug(level=21))
        said = self.run(main)
        assert looks == [4864] * setting and bool(said) == (setting and untouched)
        assert ('RELEASE_PAGE_OK' in main.device.names) == (setting and untouched)

    def test_caught_now(self, main, monkeypatch):
        """The record says Lv.1, in its house it is Lv.21: the look at its exp is not left out"""
        def read(self, house, rows, record):
            for kibo in rows:
                record.replace(replace(kibo, reads=2, level=21))
            return True

        monkeypatch.setattr(train_page.KiboBox, 'box_confirm_reads', read)
        looks = []
        monkeypatch.setattr(main, 'train_untouched', lambda kibo, record: looks.append(kibo.level))
        main.config.KiboGrow.TrainingCaught = True
        self.box(main, bug(reads=1))
        assert self.run(main) == [] and looks == [21]

    @pytest.mark.parametrize('change, exp, untouched', [
        ({}, None, True), ({}, 40, False), (dict(level=23), None, False), (dict(score=6013), None, False)])
    def test_untouched(self, main, monkeypatch, change, exp, untouched):
        """The frame is a 小浮蝶 Lv.21 of 6012 with 0/300. What shows another kibo says nothing of this one"""
        monkeypatch.setattr(main, 'kibo_house_goto', lambda house: True)
        monkeypatch.setattr(main, 'box_select', lambda species, score: True)
        monkeypatch.setattr(main, 'kibo_feed_open', lambda: setattr(main.device, 'page', 'feed'))
        real = main.kibo_read
        if exp is not None:
            monkeypatch.setattr(main, 'kibo_read', lambda: (replace(real()[0], exp=exp), 80))
        partner = bug(**{'score': 6012, 'level': 21, **change})
        self.box(main, partner)
        main.record.save({'raised': ['1/2/3'], 'trained': []})
        assert main.train_untouched(partner, BoxRecord.for_config(main.config)) == untouched
        assert main.device.page == 'box'
        # Kept as long as it is in the box
        kept = [f'{BUG.id}/6012/21'] if exp else ['1/2/3']
        data = main.record.load()
        assert data['raised'] == kept and data['trained'] == []
        assert main.train_rules().raised == set(kept)

    @pytest.mark.parametrize('feeder', ['train', 'release'])
    def test_untouched_taps(self, main, monkeypatch, feeder):
        """
        奇波喂食 is only looked at. The 喂食 of 奇波小屋, the 喂食 of that page and the 确认喂食 of its fruits lie at
        the same place: it is tapped only while 奇波小屋 shows, also if the game is slow, then nothing but the way back
        """
        taps, slow, main.device.page = [], [3], 'box'

        def click(button, *args, **kwargs):
            taps.append(button.name)
            if button.name == 'KIBO_FEED':
                assert main.device.page == 'box'
                slow[0] -= 1
                main.device.page = 'feed' if not slow[0] else 'box'
            else:
                assert button.name == 'MENU_BACK' and main.device.page == 'feed'
                main.device.page = 'box'

        monkeypatch.setattr(main.device, 'click', click)
        look = main if feeder == 'train' else KiboFeed(main.config, device=main.device)
        monkeypatch.setattr(look, 'appear', lambda button, **kwargs: button.name in {
            'box': ('KIBO_CHECK', 'KIBO_FEED'), 'feed': ('FEED_CHECK', 'FEED_BUTTON', 'MENU_BACK')}[main.device.page])
        monkeypatch.setattr(look, 'wait_until_stable', lambda button, **kwargs: None)
        monkeypatch.setattr(look, 'kibo_house_goto', lambda house: True)
        monkeypatch.setattr(look, 'box_select', lambda species, score: True)
        monkeypatch.setattr(look, 'ui_ensure', lambda page: look.device.click(MENU_BACK))
        assert look.feed_exp(bug(score=6012, level=21)) == 0
        assert taps == ['KIBO_FEED'] * 3 + ['MENU_BACK']

    @pytest.mark.parametrize('exp', [0, 40])
    @pytest.mark.parametrize('look, species', [('', BUG), ('异色', BUG), ('星彩', BUG), ('', None), ('星彩', None)])
    def test_untouched_special(self, main, monkeypatch, look, species, exp):
        """Right in all but its name: a word before it that the record does not know, or it is not read"""
        def parse():
            main.feed_look = look
            return species, 21, 6012

        for name, value in (('kibo_house_goto', True), ('box_select', True), ('kibo_feed_open', None)):
            monkeypatch.setattr(main, name, lambda *args, value=value: value)
        monkeypatch.setattr(main, 'feed_kibo_parse', parse)
        monkeypatch.setattr(main, 'kibo_read', lambda: (SimpleNamespace(level=21, exp=exp, total=300), 80))
        partner = bug(score=6012, level=21)
        self.box(main, partner)
        plain = species is BUG and not look
        assert main.train_untouched(partner, BoxRecord.for_config(main.config)) == (plain and not exp)
        assert bool(main.record.load().get('raised')) == (plain and bool(exp))

    @pytest.mark.parametrize('change', [
        dict(stats={**GRADES, 'hp': 'C'}), dict(genes=GENES[:3]), dict(genes=[*GENES[:3], '坚毅·普通']),
        dict(score=4964), dict(gold=0)])
    def test_other_panel(self, main, change):
        """The page shows another kibo than the record: nothing goes, and no other training is tried"""
        self.box(main, bug(**change))
        said = self.run(main)
        assert '与计划不符' in said[-1] and main.train_stopped
        assert 'TRAIN_START' not in main.device.names and 'RELEASE_PAGE_OK' not in main.device.names
        assert len(BoxRecord.for_config(main.config).kibo) == 1
        main.device.names.clear()
        assert self.run(main) == [] and main.device.names == []

    @pytest.mark.parametrize('page', [
        dict(release_page_scores=[4864, 5663]), dict(release_page_scores=[]), dict(release_page_rewards=2),
        dict(flat=False)])
    def test_other_confirm(self, main, monkeypatch, page):
        for name, value in page.items():
            monkeypatch.setattr(train_page, name, lambda *args, value=value: value)
        self.box(main, bug())
        assert '与计划不符' in self.run(main)[-1]
        names = main.device.names
        assert 'RELEASE_PAGE_OK' not in names and 'RELEASE_PAGE_CANCEL' in names

    @pytest.mark.parametrize('page', ['confirm', 'left'])
    def test_question(self, main, monkeypatch, page):
        """Any question of the game is answered with 取消, before 确认 and after it"""
        appear = main.appear
        asked = []
        monkeypatch.setattr(main, 'appear', lambda button, **kwargs: (
            main.device.page == page and not asked if button is POPUP_CONFIRM else appear(button, **kwargs)))
        monkeypatch.setattr(main, 'handle_popup_cancel', lambda: asked.append(1) or True)
        monkeypatch.setattr(main, 'dialog_text', lambda: '特殊')
        self.box(main, bug())
        assert '与计划不符' in self.run(main)[-1]
        assert asked and main.device.names.count('RELEASE_PAGE_OK') == (page == 'left')

    def test_tap_lost(self, main):
        """确认 is tapped once. Without a show nobody knows if the partner is gone: its house is read again"""
        main.device.lose = ('confirm', 'RELEASE_PAGE_OK')
        self.box(main, bug())
        said = self.run(main)
        assert '可能已经用掉' in said[0] and main.train_stopped
        assert main.device.names.count('RELEASE_PAGE_OK') == 1 and 'RELEASE_PAGE_CANCEL' in main.device.names
        record = BoxRecord.for_config(main.config)
        assert record.times[3] == 0 and not record.gone

    def test_not_open(self, main, monkeypatch):
        """However the page with 确认 was reached, it is not tapped where 潜能训练 is not open"""
        monkeypatch.setattr(train, 'TRAIN_LANGS', ())
        self.box(main, bug())
        self.run(main)
        names = main.device.names
        assert 'TRAIN_START' in names and 'RELEASE_PAGE_OK' not in names and 'RELEASE_PAGE_CANCEL' in names

    def test_kept(self, main):
        """The page tells kibo by their score: of two with the same one none is used. Nor one with a fifth factor"""
        self.box(main, bug(col=1), bug(col=2, stats={**GRADES, 'hp': 'C'}))
        assert self.run(main) == [] and main.device.names == []
        self.box(main, bug(genes=[*GENES, '坚毅·普通']))
        assert self.run(main) == [] and main.device.names == []

    def test_late_tap(self):
        """A second tap on 训练 cannot meet 确认 of the page behind it, which ends at y 659"""
        assert train_page.TRAIN_START.area[1] > 662

    @pytest.mark.parametrize('text, used', [
        ('', 1), ('火花雀', 1), ('火花雀\n小浮蝶', 0), ('浮蝶', 1), ('小浮蝶，没有这种', 0), ('没有这种', 0)])
    def test_species_kept(self, main, monkeypatch, text, used):
        """The species the player never releases. With a name in it that is no kibo nobody knows what he keeps"""
        monkeypatch.setattr(main.config, 'cross_get', lambda task, group, arg, default: (
            text if (task, arg) == ('KiboBox', 'ReleaseKeepSpecies') else default))
        self.box(main, bug())
        assert len(self.run(main)) == main.device.names.count('RELEASE_PAGE_OK') == used

    @pytest.mark.parametrize('goals, used', [
        ([goal('幻蝶', 'codex')], 0), ([goal('小浮蝶', 'labour_build')], 0), ([goal('小浮蝶', 'factor_farm')], 0),
        ([goal('浮蝶')], 0), ([goal('火花雀', 'codex')], 1)])
    def test_goals(self, main, goals, used):
        """What the growth plan still counts on, any stage of the line. The kibo that fights is the trained one"""
        plan_save(main.config, *goals)
        self.box(main, bug())
        assert len(self.run(main)) == main.device.names.count('RELEASE_PAGE_OK') == used

    def test_no_plan(self, main):
        kibo_plan_save(main.config, KiboPlan())
        self.box(main, bug())
        assert self.run(main) == [] and main.device.names == []

    @pytest.mark.parametrize('species, seen, used', [
        ('小浮蝶', False, 0), ('幻蝶', False, 0), ('小浮蝶', True, 1), ('火花雀', False, 1)])
    def test_special_not_seen(self, main, monkeypatch, species, seen, used):
        """By the record the player got a special one of the line, and no mark shows it in the box: it may be anyone"""
        monkeypatch.setattr(ShinyRecord, 'got', lambda self: {KiboSpecies.find(species).id: 1})
        self.box(main, bug(), *[bug(score=5555, col=2, shiny=True)] * seen)
        assert len(self.run(main)) == main.device.names.count('RELEASE_PAGE_OK') == used

    def test_looked_at_yesterday(self, main):
        self.box(main, bug(marked=int(time.time()) - 86400))
        assert self.run(main) == [] and main.device.names == []

    def test_place_given(self, main):
        """A task of APC put a kibo of the species somewhere after the look"""
        self.box(main, bug())
        box_record.marks_drop(main.config, '小浮蝶')
        assert self.run(main) == [] and main.device.names == []

    def test_named(self, main):
        """The kibo the player wants trained are no partners of each other"""
        self.box(main, bug(col=1))
        main.config.KiboGrow.TrainingKibo = '小浮蝶 3-1-2'
        assert self.run(main) == [] and main.device.names == []

    @staticmethod
    def counted(main, *kibo):
        """A box KiboBox looked through today, with other kibo in house 1"""
        record = BoxRecord.for_config(main.config)
        record.house_set(1, [bug(score=9000 + col, col=col, locked=True) for col in range(2)])
        record.house_set(3, kibo)
        record.filled({1: 2, 2: 0, 3: len(kibo)}, 90, time.time())
        record.save()
        return record

    def test_evolve_waits(self, main, monkeypatch):
        """进化 loses the common ones of the form for good: only where no training is left"""
        monkeypatch.setattr(main, 'train_enter', lambda: True)
        monkeypatch.setattr(main, 'train_leave', lambda: None)
        stats = [TRAINED]
        monkeypatch.setattr(main, 'train_read', lambda: dict(stats[0]))
        # The crit rate of the kibo is D, the partner has B
        self.counted(main, bug())
        assert '还有能提升它潜能的陪练' in main.evolve_waits(BUG, 6012)
        stats[0] = {**TRAINED, 'crit': 'B'}
        assert main.evolve_waits(BUG, 6012) == ''
        stats[0] = {}
        assert '没读到' in main.evolve_waits(BUG, 6012)
        # Nobody to train with: the page is not opened
        monkeypatch.setattr(main, 'train_enter', lambda: pytest.fail('opened'))
        for nobody in ([], [bug(locked=True)], [bug(locked=True, unread=['level'])]):
            self.counted(main, *nobody)
            assert main.evolve_waits(BUG, 6012) == ''
        # A run that broke off, no plan, not open
        main.train_stopped = True
        assert '没有做完' in main.evolve_waits(BUG, 6012)
        main.train_stopped = False
        kibo_plan_save(main.config, KiboPlan())
        assert '没有奇波规划' in main.evolve_waits(BUG, 6012)
        monkeypatch.setattr(train_page, 'training_open', lambda config: False)
        assert '还没有开放' in main.evolve_waits(BUG, 6012)

    @pytest.mark.parametrize('changes, why', [
        (dict(marked=0), '今天还没看过'), (dict(marked=0, working=True), '今天还没看过'),
        (dict(unread=['level']), '3-1-2 的奇波没读全'), (dict(stats={}), '3-1-2 的奇波没读全')])
    def test_evolve_waits_for_a_kibo(self, main, monkeypatch, changes, why):
        """One that may be a partner tomorrow"""
        monkeypatch.setattr(main, 'train_enter', lambda: pytest.fail('opened'))
        self.counted(main, bug(**changes))
        assert why in main.evolve_waits(BUG, 6012)
        # Who carries it is only seen where 自动放生 is open
        assert ('自动放生还没有开放' in main.evolve_waits(BUG, 6012)) == ('marked' in changes)
        monkeypatch.setattr(train_page, 'release_open', lambda config: True)
        assert '自动放生' not in main.evolve_waits(BUG, 6012)

    def test_evolve_waits_for_the_box(self, main, monkeypatch):
        """Not known as a whole: no row of the form is no sign that there is no partner"""
        monkeypatch.setattr(main, 'train_enter', lambda: pytest.fail('opened'))
        text = '还没有盘点完整个奇波小屋'
        assert text in main.evolve_waits(BUG, 6012)
        # No name was read
        record = self.counted(main, replace(bug(), species_id=0, name=''))
        assert '没读全' in main.evolve_waits(BUG, 6012)
        record = self.counted(main)
        assert main.evolve_waits(BUG, 6012) == ''
        # Caught since, a house to look at again, one not looked through yet, a count of yesterday
        full = box_full.KiboBoxFull.for_config(main.config)
        full.came_in()
        assert text in main.evolve_waits(BUG, 6012)
        full.came = []
        full.save()
        times = record.look_again([1])
        assert text in main.evolve_waits(BUG, 6012)
        record.times.update(times)
        record.filled({1: 2, 2: 0, 3: 0, 4: 7}, 120, time.time())
        record.save()
        assert text in main.evolve_waits(BUG, 6012)
        record.filled({1: 2, 2: 0, 3: 0}, 90, time.time() - 86400)
        record.save()
        assert text in main.evolve_waits(BUG, 6012)

    def test_evolve_waits_for_the_specials(self, main, monkeypatch):
        """A special one of the line is not found in the box: one of the ordinary ones may be it"""
        monkeypatch.setattr(main, 'train_enter', lambda: pytest.fail('opened'))
        self.counted(main, bug())
        monkeypatch.setattr(train_page, 'specials_unseen', lambda box, got: {BUG.id})
        assert '特殊奇波比记录的少' in main.evolve_waits(BUG, 6012)

    @pytest.mark.parametrize('training, why, evolved', [
        (True, '还有陪练', False), (True, '', True), (False, '还有陪练', True)])
    def test_evolve_asks(self, main, monkeypatch, training, why, evolved):
        main.config.KiboGrow.Training = training
        final = KiboSpecies.find('幻蝶')
        monkeypatch.setattr(grow, 'evolve_next', lambda species, target, level: final if species is BUG else None)
        monkeypatch.setattr(main, 'evolve_waits', lambda species, score: why)
        # Stop where the taps begin
        monkeypatch.setattr(main, 'items_owned', lambda species: False)
        monkeypatch.setattr(BUG, 'evo_items', (('common_item', 1, 1),), raising=False)
        log = GrowLog(kibo='')
        assert main.evolve(None, BUG, 40, 6012, log) is BUG
        assert ('先不进化：还有陪练' in log.actions[0]) != evolved and ('缺' in log.actions[0]) == evolved

    def test_read_again(self, main):
        """The trained one has another score now, KiboBox reads its house in the next run"""
        self.box(main, bug())
        record = BoxRecord.for_config(main.config)
        record.house_set(1, [replace(bug(score=6012), house=1)])
        record.save()
        assert len(self.run(main)) == 1
        times = BoxRecord.for_config(main.config).times
        assert times[1] == 0 and times[3] > 0

    def test_waiting(self, main):
        """A kibo in the leveling queue of TeamSet is no partner"""
        self.box(main, bug(col=1))
        train_page.ConfigFile(main.config, 'team').save(
            {'kibo_targets': [{'kibo': '小浮蝶', 'house': 3, 'row': 0, 'col': 1}]})
        assert self.run(main) == [] and main.device.names == []
