import time
from types import SimpleNamespace

import pytest
from alasio.base.image.imfile import image_load
from alasio.testing.screenshot import image

from assets.base.popup.asset import POPUP_CONFIRM
from assets.kibo_grow.asset import (
    EVOLVE_CHECK, FACTOR_DETAIL, FACTOR_FULL, FACTOR_NEW, ITEM_TIP, MUTATION_APPLY, MUTATION_BUTTON,
    MUTATION_KEEP, MUTATION_REPLACE, MUTATION_RESULT, VEIN_BREAK, VEIN_INFUSE, VEIN_LEVEL, VEIN_STAGE, VEIN_TAB_ON)
from module.base.button import get_button
from module.base.lang import set_game_lang
from module.config.config import Config
from tasks.kibo_grow import feed, grow
from tasks.kibo.box_inspector import KiboBoxInspector
from tasks.item.tip import OCR_TIP_COUNT, OCR_TIP_NAME, cjk
from tasks.kibo_grow.feed import OCR_BOX_NAME
from tasks.kibo_grow.grow import (
    OCR_MUTATION_CHARGES, OCR_MUTATION_FACTOR, OCR_MUTATION_NEW, OCR_MUTATION_OLD, OCR_POPUP_TEXT, OCR_VEIN_STAGE,
    KiboGrow)
from tasks.kibo_grow.plan import GrowLog, GrowTarget, MutationStop, dna_by_name, species_by_name, vein_track
from tasks.planner.model import UNI, Need, Plan
from tests.home.test_sale import collection
from tests.sim import SimDevice, shows

# Of a KiboGoal
OWNER = SimpleNamespace(owner='源千代')


def target_named(owner, kibo):
    species = species_by_name(kibo)
    return GrowTarget(goal=SimpleNamespace(owner=owner), species=species, final=species)


def kept(monkeypatch):
    """kibo_grow.json of the test"""
    data = {}
    monkeypatch.setattr(KiboGrow, 'record', SimpleNamespace(
        load=lambda: dict(data), save=lambda new: data.update(new)))
    return data


class TestFeed:
    @image('kibo_grow/feed_bat.webp')
    def test_kibo(self, main: KiboGrow):
        species, level, score = main.feed_kibo_parse()
        assert species.cn == '小夜蝠' and level == 80 and score == 6367
        assert not main.appear(VEIN_TAB_ON)

    @image('kibo_grow/factors_6.webp')
    def test_factors_6(self, main: KiboGrow):
        assert main.appear(FACTOR_DETAIL)
        assert [d.cn for d in main.factors_parse()] == [
            '开朗·优良', '斗士·普通', '敏锐·普通', '顽强·普通', '茁壮·优良', '执著·优良']

    @image('kibo_grow/factors_3.webp')
    def test_factors_3(self, main: KiboGrow):
        # 2 rows: the popup sits lower, its rows are not those of 3 or 4 rows
        assert [d.cn for d in main.factors_parse()] == ['愉快·优良', '坚毅·普通', '斗士·普通']

    @image('kibo_grow/factors_8.webp')
    def test_factors_8(self, main: KiboGrow):
        assert main.appear(FACTOR_DETAIL) and main.appear(FACTOR_FULL)
        assert [d.cn for d in main.factors_parse()] == [
            '开朗·优良', '斗士·普通', '敏锐·普通', '顽强·普通', '茁壮·优良', '执著·优良', '洞察力·优良', '灵巧·优良']

    @image('kibo_grow/factors_3.webp')
    def test_factor_not_known(self, main: KiboGrow, monkeypatch):
        # A name nobody knows is no free slot
        monkeypatch.setattr(grow, 'dna_by_name', lambda text: None if '坚毅' in text else dna_by_name(text))
        assert main.factors_parse() is None

    def test_factors_not_read(self, clock, monkeypatch):
        # 因子详情 never opens. Before, that was a kibo without factors: it got a fruit and its 因子突变 rolled
        main = KiboGrow(Config('template'), device=SimDevice(clock))
        shows(main, {'FEED_CHECK'})
        assert main.factors_read() is None
        assert {str(click) for click in main.device.clicks} == {'FACTOR_LIST'}

        spent = []
        bat = species_by_name('小夜蝠')
        target = SimpleNamespace(goal=SimpleNamespace(owner='末音'), final=bat)
        for name, value in (('character_detail', (70, 0, '末音', 9000, 80)), ('kibo_enter', 5),
                            ('feed_kibo_read', (bat, 80, 6367)), ('vein_grow', 0),
                            ('tab_set', None), ('kibo_house_goto', True), ('box_select', True), ('ui_ensure', None)):
            monkeypatch.setattr(main, name, lambda *args, value=value, **kwargs: value)
        monkeypatch.setattr(grow, 'target_of', lambda targets, species: target)
        monkeypatch.setattr(main, 'factor_fruit_feed', lambda target, factors, log: spent.append('fruit') or factors)
        monkeypatch.setattr(main, 'mutate', lambda *args: spent.append('mutation'))
        monkeypatch.setattr(grow, 'evolve_next', lambda *args: None)
        main.feed_look = '星彩'
        log = main.grow_one(0, [target])
        assert log.kibo == '末音:星彩小夜蝠'
        assert spent == [] and any('因子没读到' in line for line in log.actions)
        monkeypatch.setattr(main, 'factors_read', lambda: [])
        main.grow_one(0, [target])
        assert spent == ['fruit', 'mutation']

    @pytest.mark.parametrize('lang, done', [('cn', ['factors', 'fruit', 'vein', 'evolve', 'mutation']), ('jp', [])])
    def test_langs(self, clock, monkeypatch, lang, done):
        """源脉, 因子果实, 因子突变 and 进化 stay closed on JP, whatever the settings: not all of them was seen there"""
        main = KiboGrow(Config('template'), device=SimDevice(clock))
        assert main.config.KiboGrow.Vein and main.config.KiboGrow.Mutation and main.config.KiboGrow.FactorFruit
        main.config.KiboGrow.Evolve = True
        bat, called = species_by_name('小夜蝠'), []
        target = GrowTarget(goal=SimpleNamespace(owner='末音'), species=bat, final=bat)
        for name, value in (('character_detail', (70, 0, '末音', 9000, 80)), ('kibo_enter', 5),
                            ('feed_kibo_read', (bat, 80, 6367)), ('kibo_house_goto', True),
                            ('box_select', True), ('ui_ensure', None)):
            monkeypatch.setattr(main, name, lambda *args, value=value, **kwargs: value)
        monkeypatch.setattr(main, 'tab_set', lambda vein: called.append('tab') if vein else None)
        monkeypatch.setattr(main, 'vein_grow', lambda *args: called.append('vein'))
        monkeypatch.setattr(main, 'mutate', lambda *args: called.append('mutation'))
        monkeypatch.setattr(main, 'factors_read', lambda: called.append('factors') or [])
        monkeypatch.setattr(main, 'factor_fruit_feed', lambda target, factors, log: called.append('fruit') or factors)
        monkeypatch.setattr(main, 'evolve', lambda *args: called.append('evolve') or bat)
        monkeypatch.setattr(grow, 'evolve_next', lambda *args: bat)
        set_game_lang(lang)
        try:
            log = main.grow_one(0, [target])
        finally:
            set_game_lang('cn')
        assert called == done and not main.device.clicks
        assert ['日服还没有开放进化' in line for line in log.actions] == ([True] if lang == 'jp' else [])

    @pytest.mark.parametrize('owner, kibo, grown', [
        ('末音', '小夜蝠', True),
        # Swapped by hand since the plan: the planned kibo is with a character it is not planned for
        ('佩拉', '小夜蝠', False),
        ('末音', '星云伊欧', False),
    ])
    def test_owner(self, clock, monkeypatch, owner, kibo, grown):
        main = KiboGrow(Config('template'), device=SimDevice(clock))
        bat = species_by_name('小夜蝠')
        target = GrowTarget(goal=SimpleNamespace(owner='末音'), species=bat, final=bat)
        opened = []
        monkeypatch.setattr(main, 'character_detail', lambda row: (70, 0, owner, 9000, 80))
        monkeypatch.setattr(main, 'kibo_enter', lambda: opened.append(owner) or 5)
        monkeypatch.setattr(main, 'feed_kibo_read', lambda: (species_by_name(kibo), 80, 6367))
        monkeypatch.setattr(main, 'factors_read', lambda: [])
        monkeypatch.setattr(main, 'tab_set', lambda vein: None)
        vein = []
        monkeypatch.setattr(main, 'vein_grow', lambda target, species, log: vein.append(species.cn))
        main.config.KiboGrow.Vein = True
        main.config.KiboGrow.FactorFruit = main.config.KiboGrow.Mutation = False
        log = main.grow_one(1, [target])
        assert (log is not None) == grown and vein == ([kibo] if grown else [])
        # Whose kibo is not planned is not even opened
        assert opened == ([owner] if owner == '末音' else [])

    def test_factors_read_twice(self, clock, monkeypatch):
        # The cards fade in one after the other
        main = KiboGrow(Config('template'), device=SimDevice(clock))
        reads = iter([None, ['a'], ['a', 'b']])
        dna = SimpleNamespace(cn='b')
        shown = {'FACTOR_DETAIL'}
        shows(main, shown)
        monkeypatch.setattr(main, 'click_interval', lambda button, **kwargs: shown.clear())
        monkeypatch.setattr(main, 'factors_parse', lambda: next(reads, [dna, dna]))
        assert main.factors_read() == [dna, dna]

    @image('kibo_grow/factor_new.webp')
    def test_factor_new(self, main: KiboGrow):
        assert main.appear(FACTOR_NEW) and not main.appear(MUTATION_RESULT)


class TestVein:
    @image('kibo_grow/vein_infuse.webp')
    def test_infuse(self, main: KiboGrow):
        assert main.appear(VEIN_TAB_ON) and main.appear(VEIN_STAGE)
        assert main.vein_state() == (1, 'infuse', 717)

    @image('kibo_grow/vein_break.webp')
    def test_break(self, main: KiboGrow):
        assert main.vein_state() == (1, 'break', 842)
        assert main.vein_petals() == 0
        assert not main.appear(VEIN_INFUSE)

    @pytest.mark.parametrize('highest, presses', [(1, 2), (2, 5)])
    def test_last_stage(self, clock, monkeypatch, highest, presses):
        # The screen keeps showing the stage that is done: no press of the next one
        main = KiboGrow(Config('template'), device=SimDevice(clock))
        main.config.KiboGrow.VeinStage = highest
        species = species_by_name('星云伊欧')
        nodes, pressed = [node for node in vein_track(species).nodes if node.type in (1, 2)], [0]
        reads = []

        def state(stage=0):
            reads.append(pressed[0])
            node = nodes[pressed[0]]
            return min(node.group, highest), 'infuse' if node.type == 1 else 'break', pressed[0]

        main.device.on_click = lambda button: pressed.__setitem__(0, pressed[0] + 1)
        monkeypatch.setattr(grow, 'panel_changed', lambda before, after: before != after)
        for name, value in (('vein_panel', lambda: pressed[0]), ('vein_stable', state), ('uni_read', lambda: 10 ** 9),
                            ('tab_set', lambda vein: None), ('screen_settle', lambda *_: None)):
            monkeypatch.setattr(main, name, value)
        target = GrowTarget(goal=OWNER, species=species, final=species)
        assert main.vein_grow(target, species, GrowLog(kibo='')) == presses
        assert max(reads) == presses - 1

    @pytest.mark.parametrize('first, uni, presses', [
        # The stock of the morning says 800,000, the screen less: it decides from the first 注能 on
        ('infuse', 575000, 1),
        ('break', 575000, 2),
        # Not read: the 尤尼 kept for the characters are not touched
        ('infuse', 0, 0),
        ('break', 0, 1),
    ])
    def test_uni_of_now(self, clock, monkeypatch, first, uni, presses):
        main = KiboGrow(Config('template'), device=SimDevice(clock))
        main.config.KiboGrow.UniReserve = 570000
        main.plan = SimpleNamespace(stock={('currency', 2): 800000})
        pressed = [0]
        nodes = [first] + ['infuse'] * 9
        main.device.on_click = lambda button: pressed.__setitem__(0, pressed[0] + 1)
        monkeypatch.setattr(grow, 'panel_changed', lambda before, after: before != after)
        monkeypatch.setattr(grow, 'vein_cost', lambda track, stage: 5000)
        for name, value in (('vein_panel', lambda: pressed[0]),
                            ('vein_stable', lambda stage=1: (stage, nodes[pressed[0]], 0)),
                            ('uni_read', lambda: uni), ('tab_set', lambda vein: None),
                            ('screen_settle', lambda *_: None)):
            monkeypatch.setattr(main, name, value)
        species = species_by_name('星云伊欧')
        target = GrowTarget(goal=OWNER, species=species, final=species)
        log = GrowLog(kibo='')
        assert main.vein_grow(target, species, log) == presses
        assert ('没读到' in log.actions[-1]) == (not uni)

    @pytest.mark.parametrize('start, unread, presses, said', [
        # Without the stage neither the last one nor the price is known
        (0, {0: 0}, 0, True), (0, {1: 0}, 1, True), (9, {0: 0}, 0, True),
        # III read as I after the 源脉蜕变 of II, IV as I within it
        (0, {5: 1}, 5, True), (9, {1: 1}, 1, True),
        # All read
        (3, {}, 17, False)])
    def test_stage_not_read(self, clock, monkeypatch, start, unread, presses, said):
        main = KiboGrow(Config('template'), device=SimDevice(clock))
        monkeypatch.setattr(main.config.KiboGrow, 'UniReserve', 0)
        kibo = species_by_name('星云伊欧')
        nodes = [node for node in vein_track(kibo).nodes if node.type in (1, 2)]

        def state():
            done = len(main.device.clicks)
            if start + done == len(nodes):
                return 5, '', 0
            node = nodes[start + done]
            return unread.get(done, node.group), 'infuse' if node.type == 1 else 'break', 0

        for name, value in (('tab_set', None), ('uni_read', 10 ** 7), ('screen_settle', None)):
            monkeypatch.setattr(main, name, lambda *args, value=value, **kwargs: value)
        monkeypatch.setattr(main, 'vein_state', state)
        monkeypatch.setattr(main, 'vein_panel', lambda: len(main.device.clicks))
        monkeypatch.setattr(grow, 'panel_changed', lambda before, after: before != after)
        log = GrowLog(kibo='')
        assert main.vein_grow(GrowTarget(goal=OWNER, species=kibo, final=kibo), kibo, log) == presses
        assert ('没读到' in log.actions[-1]) == said

    @pytest.mark.parametrize('text, stage', [('3/5', 3), ('315', 3), ('3/6', 0), ('6/5', 0), ('', 0), ('35', 0)])
    def test_stage_label(self, clock, monkeypatch, text, stage):
        main = KiboGrow(Config('template'), device=SimDevice(clock))
        monkeypatch.setattr(grow.OCR_VEIN_STAGE, 'ocr_single_line', lambda image: OCR_VEIN_STAGE.format_result(text))
        monkeypatch.setattr(grow.OCR_VEIN_ATK, 'ocr_single_line', lambda image: 0)
        shows(main, {'VEIN_INFUSE'})
        monkeypatch.setattr(main, 'vein_petals', lambda: 2)
        assert main.vein_state() == (stage, 'infuse', 0)
        # IV read as III: three petals are done
        monkeypatch.setattr(main, 'vein_petals', lambda: 3)
        assert main.vein_state() == (0, 'infuse', 0)

    @pytest.mark.parametrize('plan_first, days, unread, ahead', [
        (True, 1, {}, 100000), (False, 1, {}, 0),
        # No growth plan, or one that is too old to say what the characters take
        (True, 5, {}, 0), (True, None, {}, 0),
        # One that does not have all of them
        (True, 1, {'兰香子': ''}, None), (False, 1, {'兰香子': ''}, 0)])
    def test_plan_first(self, clock, monkeypatch, plan_first, days, unread, ahead):
        main = KiboGrow(Config('template'), device=SimDevice(clock))
        monkeypatch.setattr(main.config.KiboGrow, 'PlanFirst', plan_first)
        needs = [Need(item=UNI, amount=100000, owner='源千代', part='gear')]
        plan = None if days is None else Plan(time=int(time.time() - days * 86400), player_level=30, unread=unread,
                                              needs=needs)
        monkeypatch.setattr(grow, 'plan_load', lambda config: plan)
        assert main.vein_ahead() == ahead

    @pytest.mark.parametrize('replaced, ahead, said', [
        # TeamSet has a better one for her that is being raised: nothing goes into the one she has
        ('小黑小白', 0, '小黑小白'), ('', None, '没读到'), ('', 230000, '角色养成还要 230000')])
    def test_waits(self, clock, monkeypatch, replaced, ahead, said):
        main = KiboGrow(Config('template'), device=SimDevice(clock))
        monkeypatch.setattr(main.config.KiboGrow, 'UniReserve', 200000)
        for name, value in (('vein_replaced', replaced), ('vein_ahead', ahead), ('tab_set', None), ('uni_read', 431000),
                            ('vein_stable', (1, 'infuse', 0))):
            monkeypatch.setattr(main, name, lambda *args, value=value, **kwargs: value)
        species = species_by_name('星云伊欧')
        target = GrowTarget(goal=OWNER, species=species, final=species)
        log = GrowLog(kibo='')
        assert main.vein_grow(target, species, log) == 0
        assert main.device.clicks == [] and said in log.actions[-1]

    def test_level_needed(self, clock, monkeypatch):
        # 前往升级 of stage II: Lv50, not the Lv60 of the stage after it
        main = KiboGrow(Config('template'), device=SimDevice(clock))
        monkeypatch.setattr(main, 'vein_stable', lambda stage=0: (2, 'level', 0))
        monkeypatch.setattr(main, 'tab_set', lambda vein: None)
        species = species_by_name('星云伊欧')
        log = GrowLog(kibo='')
        assert main.vein_grow(GrowTarget(goal=OWNER, species=species, final=species), species, log) == 0
        assert log.actions == ['源脉 阶段2: 需奇波等级 50']

    @image('kibo_grow/vein_level.webp')
    def test_level(self, main: KiboGrow):
        stage, button, _ = main.vein_state()
        assert (stage, button) == (3, 'level')
        assert main.vein_petals() == 2
        assert not main.appear(VEIN_BREAK)
        assert main.appear(VEIN_LEVEL)

    @pytest.mark.parametrize('start, reserve, presses', [
        # Stages 1 to 3 are 2 + 3 + 4 nodes. The stage after them is not begun, nor is one lowered that is further
        (0, 200000, 9), (6, 200000, 3), (9, 200000, 0), (12, 200000, 0),
        # 尤尼 first: a dry run that only reads the stage, and one that stops on the way
        (0, 99999999, 0), (0, 780000, 2)])
    def test_highest_stage(self, clock, monkeypatch, start, reserve, presses):
        main = KiboGrow(Config('template'), device=SimDevice(clock))
        monkeypatch.setattr(main.config.KiboGrow, 'VeinStage', 3)
        monkeypatch.setattr(main.config.KiboGrow, 'UniReserve', reserve)
        kibo = species_by_name('星云伊欧')
        nodes = [node for node in vein_track(kibo).nodes if node.type in (1, 2)]

        def state(stage=0):
            node = nodes[start + len(main.device.clicks)]
            return node.group, 'infuse' if node.type == 1 else 'break', 0

        for name, value in (('tab_set', None), ('uni_read', 800000), ('screen_settle', None)):
            monkeypatch.setattr(main, name, lambda *args, value=value, **kwargs: value)
        monkeypatch.setattr(main, 'vein_stable', state)
        monkeypatch.setattr(main, 'vein_panel', lambda: len(main.device.clicks))
        monkeypatch.setattr(grow, 'panel_changed', lambda before, after: before != after)
        assert main.vein_grow(GrowTarget(goal=OWNER, species=kibo, final=kibo), kibo, GrowLog(kibo='')) == presses

    @pytest.mark.parametrize('looks, count', [
        # The digits fade in
        ([0, 82, 826000, 826000], 826000), ([826000, 826000], 826000),
        # Another item, and one that never reads the same twice
        ([0, 0], 0), ([1, 2, 3, 4, 5, 6], 0)])
    def test_tip_twice(self, clock, monkeypatch, looks, count):
        main = KiboGrow(Config('template'), device=SimDevice(clock))
        shown, reads = set(), iter(looks)
        shows(main, shown)
        monkeypatch.setattr(main, 'tip_parse', lambda name: next(reads))
        main.device.on_click = lambda button: \
            shown.discard('ITEM_TIP') if button.name == 'TIP_CLOSE' else shown.add('ITEM_TIP')
        assert main.tip_count(grow.VEIN_MATERIALS[0], '尤尼') == count
        assert not shown and next(reads, None) is None

    @image('kibo_grow/tip_uni.webp')
    def test_tip(self, main: KiboGrow):
        image = main.device.image
        assert main.appear(ITEM_TIP)
        assert cjk(OCR_TIP_NAME.ocr_single_line(image)) == '尤尼'
        assert OCR_TIP_COUNT.ocr_single_line(image) == 1209362


class TestEvolve:
    @image('kibo_grow/evolve_dialog.webp')
    def test_dialog(self, main: KiboGrow):
        assert main.appear(EVOLVE_CHECK) and main.appear(POPUP_CONFIRM)


class TestMutation:
    @image('kibo_grow/box_mutation.webp')
    def test_box(self, main: KiboGrow):
        image = main.device.image
        assert KiboBoxInspector(main.config, device=main.device).box_index() == 5
        assert species_by_name(cjk(OCR_BOX_NAME.ocr_single_line(image))).cn == '小夜蝠'
        assert main.appear(MUTATION_BUTTON)
        assert OCR_MUTATION_CHARGES.ocr_single_line(image) == 2

    def test_box_select(self, clock):
        class House(SimDevice):
            def render(self):
                return image_load(collection('kibo_grow/box_mutation.webp'))

        main = KiboGrow(config=Config('template', task='KiboGrow'), device=House(clock))
        # The cell of score 6367 is row 1, column 5; it is selected already so no tap is needed
        assert main.box_select(species_by_name('小夜蝠'), 6367) and not main.device.clicks
        assert main.box_cell == (0, 4) and main.box_shows(species_by_name('小夜蝠')) == 6367
        assert main.box_shows(species_by_name('星云伊欧')) == 0

    @pytest.fixture
    def turned(self, clock, monkeypatch):
        """turned(frame, names, at): the house of a picture, `names` {cell: species}, that in `at` selected"""
        class House(SimDevice):
            # Taps that select nothing, screenshots the panel stays behind
            lost, late, behind = False, 0, 0

            def __init__(self, frame, at):
                self.frame, self.at, self.panel = image_load(collection(f'{frame}.webp')), at, at
                super().__init__(clock)

            def render(self):
                self.behind = max(self.behind - 1, 0)
                self.panel = self.panel if self.behind else self.at
                return self.frame

            def on_click(self, button):
                if not self.lost:
                    self.at, self.behind = divmod(int(button.name[len('BOX_CELL_'):]), 6), self.late

        def make(frame, names, at):
            device = House(frame, at)
            main = KiboGrow(config=Config('template', task='KiboGrow'), device=device)
            scores = [ocr.ocr_single_line(device.frame) for ocr in feed.BOX_SCORES]
            monkeypatch.setattr(feed, 'kibo_slot_is_selected', lambda image, row, col: (row, col) == device.at)
            monkeypatch.setattr(feed, 'kibo_panel_score', lambda image: scores[device.panel[0] * 6 + device.panel[1]])
            monkeypatch.setattr(OCR_BOX_NAME, 'ocr_single_line', lambda image: names.get(device.panel, '菜鸡') + '80')
            return main
        return make

    @pytest.mark.parametrize('late', [0, 3])
    @pytest.mark.parametrize('at', [(0, 0), (3, 5), (2, 2)])
    def test_two_species_of_one_score(self, turned, at, late):
        """3063 under the first and the 24th: the planned one is found, whichever was selected before"""
        names = {(0, 0): '小夜蝠', (3, 5): '小浮蝶'}
        for name, cell in (('小夜蝠', (0, 0)), ('小浮蝶', (3, 5))):
            main = turned('kibo/box_locks', names, at)
            main.device.late = late
            assert main.box_select(species_by_name(name), 3063)
            assert main.box_cell == cell == main.device.at and main.box_shows(species_by_name(name)) == 3063
        assert not main.box_select(species_by_name('星云伊欧'), 3063) and main.box_cell is None

    @pytest.mark.parametrize('frame', ['grow/kibo_box', 'kibo/box_grade_ss'])
    @pytest.mark.parametrize('at', [(4, 0), (4, 1), (0, 0)])
    def test_twins_of_one_score(self, turned, frame, at):
        """6113 twice in the last row: nothing tells which one is the planned one"""
        main = turned(frame, {(4, 0): '小夜蝠', (4, 1): '小夜蝠'}, at)
        assert not main.box_select(species_by_name('小夜蝠'), 6113) and main.box_cell is None

    def test_one_of_a_score_is_not_read(self, turned):
        main = turned('kibo/box_locks', {(0, 0): '小夜蝠', (3, 5): '??'}, (0, 0))
        assert not main.box_select(species_by_name('小夜蝠'), 3063)

    @pytest.mark.parametrize('taken', [True, False])
    def test_box_select_another_of_its_species(self, turned, monkeypatch, taken):
        """The panel shows the one selected before, its name alone is no sign that the tap took"""
        main = turned('kibo_grow/box_mutation', {(0, 4): '小夜蝠', (1, 3): '小夜蝠'}, (0, 4))
        main.device.lost = not taken
        bat, rolled = species_by_name('小夜蝠'), []
        assert main.box_select(bat, 4351) is taken and main.device.clicks

        # What is rolled behind it cannot be taken back, and the page of 因子突变 shows no score
        main.device.at = 0, 4
        for name, value in (('character_detail', (70, 0, '末音', 9000, 80)), ('kibo_enter', 5),
                            ('feed_kibo_read', (bat, 80, 4351)), ('vein_grow', 0), ('factors_read', []),
                            ('factor_fruit_feed', []), ('tab_set', None), ('kibo_house_goto', True),
                            ('ui_ensure', None)):
            monkeypatch.setattr(main, name, lambda *args, value=value, **kwargs: value)
        target = SimpleNamespace(goal=SimpleNamespace(owner='末音'), final=bat)
        monkeypatch.setattr(grow, 'target_of', lambda targets, species: target)
        monkeypatch.setattr(grow, 'evolve_next', lambda *args: None)
        monkeypatch.setattr(main, 'mutate', lambda *args: rolled.append((main.device.at, args[-1])))
        log = main.grow_one(0, [target])
        assert rolled == ([((1, 3), 4351)] if taken else [])
        assert any('没能确定哪一只是它' in line for line in log.actions) != taken

    def test_box_select_without_a_score(self):
        # An empty cell has none either
        assert not KiboGrow.box_select(SimpleNamespace(), species_by_name('小夜蝠'), 0)

    @image('kibo_grow/mutation_replace.webp')
    def test_replace(self, main: KiboGrow):
        assert main.appear(MUTATION_REPLACE) and main.appear(MUTATION_KEEP) and main.appear(MUTATION_APPLY)
        image = main.device.image
        assert dna_by_name(cjk(OCR_MUTATION_OLD.ocr_single_line(image))).cn == '敏锐·普通'
        assert dna_by_name(cjk(OCR_MUTATION_NEW.ocr_single_line(image))).cn == '实干家·优良'

    @image('kibo_grow/mutation_keep_dialog.webp')
    def test_keep_dialog(self, main: KiboGrow):
        assert main.appear(POPUP_CONFIRM)
        assert '放弃突变' in OCR_POPUP_TEXT.ocr_single_line(main.device.image)

    @image('kibo_grow/mutation_result.webp')
    def test_result(self, main: KiboGrow):
        assert not main.appear(MUTATION_REPLACE)
        assert main.appear(MUTATION_RESULT)
        assert dna_by_name(cjk(OCR_MUTATION_FACTOR.ocr_single_line(main.device.image))).cn == '好胜·普通'

    def test_roll_without_result(self, clock, monkeypatch):
        # the page did not answer the button: the kibo keeps its factors, nothing is rolled again
        main = KiboGrow(Config('template'), device=SimDevice(clock))
        rolls = []
        monkeypatch.setattr(main, 'appear', lambda *args, **kwargs: True)
        monkeypatch.setattr(OCR_MUTATION_CHARGES, 'ocr_single_line', lambda image: 3)
        monkeypatch.setattr(MutationStop, 'next_roll', lambda self, *args: True)
        monkeypatch.setattr(main, 'mutation_roll', lambda *args: rolls.append(args))
        monkeypatch.setattr(main, 'box_shows_still', lambda species: 6367)
        record = kept(monkeypatch)
        target = target_named('源千代', '星云伊欧')
        assert main.mutate(target, target.species, ('old',), None, 6367) == ['old']
        # It may have taken a charge all the same
        assert len(rolls) == 1 and record['mutated']['rolls'] == {'源千代:星云伊欧': 1}

    @pytest.fixture
    def house(self, clock, monkeypatch):
        """奇波小屋 with a 小夜蝠 selected, `score` on its panel. A tap on 因子突变 calls `rolls` for the next score"""
        class House(SimDevice):
            frame = image_load(collection('kibo_grow/box_mutation.webp'))
            score, charges, page, taps = 6367, 2, 'box', 0
            # Score after each roll, and if its result is seen
            rolls = [(6500, True), (6600, True)]

            def render(self):
                return self.frame

            def on_click(self, button):
                if button.name == 'MUTATION_BUTTON':
                    assert self.page == 'box'
                    (self.score, seen), self.taps = self.rolls[self.taps], self.taps + 1
                    self.charges, self.page = self.charges - 1, 'result' if seen else 'box'
                else:
                    self.page = 'box'

        main = KiboGrow(Config('template'), device=House(clock))
        device, buttons = main.device, {'box': ('MUTATION_BUTTON', 'KIBO_CHECK'), 'result': ('MUTATION_RESULT',)}
        monkeypatch.setattr(main, 'appear', lambda button, interval=0, similarity=None: (
            get_button(button).name in buttons[device.page]
            and (not interval or main.get_interval_timer(get_button(button), interval=interval, renew=True).reached())))
        monkeypatch.setattr('tasks.kibo_grow.feed.kibo_panel_score', lambda image: device.score)
        monkeypatch.setattr(OCR_MUTATION_CHARGES, 'ocr_single_line', lambda image: device.charges)
        monkeypatch.setattr(OCR_MUTATION_FACTOR, 'ocr_single_line', lambda image: '好胜·普通')
        monkeypatch.setattr(MutationStop, 'next_roll', lambda self, charges, *args: charges > 0)
        main.box_cell, main.seen, main.log = (0, 4), kept(monkeypatch), GrowLog(kibo='')
        return main

    def roll(self, main, score=6367, species='小夜蝠'):
        main.mutate(target_named('源千代', species), species_by_name(species), (), main.log, score)
        return main.device.taps

    def test_every_roll_is_for_the_planned_kibo(self, house):
        assert self.roll(house) == 2 and house.seen['mutated']['rolls'] == {'源千代:小夜蝠': 2}

    @pytest.mark.parametrize('change', [
        dict(score=4351), dict(score=0), dict(cell=(0, 3)), dict(cell=None), dict(species='星云伊欧')])
    def test_no_roll_on_another_one(self, house, change):
        """It cannot be taken back: its score is another one or not read, it is not in its cell, or no 星云伊欧"""
        house.device.score, house.box_cell = change.get('score', 6367), change.get('cell', (0, 4))
        assert self.roll(house, species=change.get('species', '小夜蝠')) == 0 and not house.device.clicks
        assert not house.seen and '没有确认选中的就是计划的那只' in house.log.actions[-1]

    def test_no_second_tap_when_the_first_one_took(self, house):
        house.device.rolls = [(6500, False)]
        assert self.roll(house) == 1

    def test_budget_of_a_day(self, clock, monkeypatch):
        """The task runs again on the same day, after KiboBox: the budget is not for each run"""
        record, days, rolls = kept(monkeypatch), iter(['2026-12-26'] * 99), []
        monkeypatch.setattr(grow, 'server_day', lambda: next(days))
        monkeypatch.setattr(OCR_MUTATION_CHARGES, 'ocr_single_line', lambda image: 9)

        def run(kibo):
            main = KiboGrow(Config('template'), device=SimDevice(clock))
            main.config.KiboGrow.MutationBudget = 4
            shows(main, {'MUTATION_BUTTON'})
            monkeypatch.setattr(main, 'mutation_roll', lambda *args: rolls.append(kibo) or (None, None))
            monkeypatch.setattr(main, 'box_shows_still', lambda species: 6367 + len(rolls))
            before = len(rolls)
            target = target_named('源千代', kibo)
            main.mutate(target, target.species, (), GrowLog(kibo=''), 6367 + before)
            return len(rolls) - before
        assert [run('星云伊欧'), run('星云伊欧'), run('小浮蝶')] == [4, 0, 4]
        assert record['mutated'] == {'day': '2026-12-26', 'rolls': {'源千代:星云伊欧': 4, '源千代:小浮蝶': 4}}
        # The next day
        days = iter(['2026-12-27'] * 99)
        assert run('星云伊欧') == 4 and record['mutated']['rolls'] == {'源千代:星云伊欧': 4}
