import os

from alasio.base.image.imfile import image_load
import numpy as np
import pytest

from module.config.config import Config
from tasks.combat.boss_catch import (
    BOSS_CARDS,
    BOSS_HP_BAR,
    BOSS_HP_WIDTH,
    BossCatchMixin,
    boss_card_choice,
    boss_card_families,
    boss_catch_hp_ratio,
    boss_hp_ratio,
    boss_name_is_special,
    boss_name_says_special,
    boss_name_ocr,
    is_boss_catchable,
    mask_and_save_boss_screenshot,
)
from tasks.combat.controller import THROTTLE_TAP_PAUSE
from tasks.combat.enemy import EnemyBar
from tasks.combat.field import FieldCombat
from tasks.combat.world_fight import WorldFight, WorldFightOver
from tasks.kibo.keywords import KiboSpecies, StarlinkCardKind
from tasks.kibo.stock import CardStockRecord
from tasks.map.route.planner import RouteStop
from tasks.map.route.target import RouteTarget
from tasks.world.keywords import WorldBoss
from tests.combat.test_field import field, frame


def collection_image(rel):
    return image_load(os.path.join(os.path.dirname(__file__), '..', '..', 'collection', rel))


def make_boss_hp_frame(ratio):
    """Clone `combat/field_elite.webp` and truncate its top boss red fill to `ratio`."""
    img = frame('combat/field_elite').copy()
    hp_blue = frame('combat/hp_blue')
    x1, y1, x2, y2 = BOSS_HP_BAR
    # Real unfilled dark track column from hp_blue.webp (where HP is 37%)
    dark_col = hp_blue[y1:y2 + 1, 700:701].copy()
    # Columns 440..540 are clean red fill pixels in field_elite.webp
    red_col = img[y1:y2 + 1, 460:461].copy()
    fill_cols = int(round(ratio * BOSS_HP_WIDTH))
    for i in range(BOSS_HP_WIDTH):
        col = red_col if i < fill_cols else dark_col
        img[y1:y2 + 1, x1 + i:x1 + i + 1] = col
    return img


class TestBossHpBar:
    def test_golden_real_boss_bars(self):
        assert boss_hp_ratio(collection_image('combat/field_elite.webp')) == pytest.approx(1.0, abs=0.01)
        assert boss_hp_ratio(collection_image('combat/hp_blue.webp')) == pytest.approx(0.3714, abs=0.02)

    @pytest.mark.parametrize('rel', [
        'combat/team_s1_start.webp',
        'combat/hud_xiaoyu.webp',
        'combat/enemy_golem.webp',
        'combat/manual_weapon_elite.webp',
        'home/hatch_showcase.webp',
        'kiboduel/battle.webp',
    ])
    def test_non_boss_screens_return_none(self, rel):
        assert boss_hp_ratio(collection_image(rel)) is None

    def test_synthetic_ratios(self):
        from tasks.combat.boss_catch import boss_active_layer_ratio

        assert boss_hp_ratio(make_boss_hp_frame(0.0)) == 0.0
        assert boss_hp_ratio(make_boss_hp_frame(0.14)) == pytest.approx(0.14, abs=0.01)
        assert boss_hp_ratio(make_boss_hp_frame(0.15)) == pytest.approx(0.15, abs=0.01)
        assert boss_hp_ratio(make_boss_hp_frame(0.30)) == pytest.approx(0.30, abs=0.01)
        assert boss_hp_ratio(make_boss_hp_frame(0.50)) == pytest.approx(0.50, abs=0.01)

        # Multi-layer World Boss bar (e.g. Orange upper bar draining over Red lower bar on hpIndex="3|7" / "4|7"):
        # `boss_hp_ratio` stays 1.0 (so `catch_hp` never triggers prematurely on an upper bar), while
        # `boss_active_layer_ratio` tracks the exact draining upper bar so `HP-lock` never holds bursts!
        base = collection_image('combat/field_elite.webp').copy()
        x1, y1, _x2, y2 = BOSS_HP_BAR
        for ratio in (0.85, 0.50, 0.20):
            layered = base.copy()
            split = int(round(ratio * BOSS_HP_WIDTH))
            layered[y1:y2 + 1, x1:x1 + split] = (242, 138, 52)
            assert boss_hp_ratio(layered) == pytest.approx(1.0, abs=0.01)
            assert boss_active_layer_ratio(layered) == pytest.approx(ratio, abs=0.01)
        # 4-bar WorldBoss (`hpIndex="4|7"`, e.g. 炎鬃霸主) Bar 4 (orange-red) draining over dark-blue Bar 3:
        # `boss_hp_ratio` MUST return `None` (never mistaking dark-blue Bar 3 for the neutral charcoal empty track),
        # while `boss_active_layer_ratio` tracks Bar 4 cleanly!
        for ratio in (0.60, 0.16):
            bar4 = base.copy()
            split = int(round(ratio * BOSS_HP_WIDTH))
            bar4[y1:y2 + 1, x1:x1 + split] = (232, 92, 48)
            bar4[y1:y2 + 1, x1 + split:x1 + BOSS_HP_WIDTH] = (52, 84, 126)
            assert boss_hp_ratio(bar4) is None
            assert boss_active_layer_ratio(bar4) == pytest.approx(ratio, abs=0.02)
        for rel in ('combat/team_s1_start.webp', 'combat/hud_xiaoyu.webp', 'kiboduel/battle.webp'):
            assert boss_active_layer_ratio(collection_image(rel)) is None

    def test_golden_boss_name_ocr(self):
        assert boss_name_ocr(collection_image('combat/field_elite.webp')) == '钻山蜥'
        assert boss_name_ocr(collection_image('combat/hp_blue.webp')) == '菜鸡'


class TestShinyNameGuard:
    def test_normal_and_special_names(self):
        butterfly = WorldBoss.find('WorldBoss_1001004')  # 森彩灵蝶
        lizard = WorldBoss.find('WorldBoss_1001017')     # 钻山蜥
        chick = WorldBoss.find('WorldBoss_1001010')      # 菜鸡
        phantom = WorldBoss.find('WorldBoss_1011002')    # 幻域兽·柯瑞夏

        assert not boss_name_is_special('钻山蜥', boss=lizard)
        assert not boss_name_is_special('菜鸡', boss=chick)
        assert not boss_name_is_special('森彩灵蝶', boss=butterfly)
        assert not boss_name_is_special('柯瑞夏', boss=phantom)
        assert not boss_name_is_special('幻域兽·柯瑞夏', boss=phantom)

        for name in ('异色森彩灵蝶', '星彩角斗蜥', '珍迹菜鸡', '闪光森彩灵蝶', '特殊森彩灵蝶', '异也森彩灵蝶'):
            assert boss_name_is_special(name, boss=butterfly)
        assert boss_name_is_special('异色柯瑞夏', boss=phantom)
        assert boss_name_is_special('星彩幻域兽·柯瑞夏', boss=phantom)

    def test_every_boss_both_languages(self):
        # 12-22: the JP client writes 異彩の<name>, read as a normal boss: it would have been attacked
        for boss in WorldBoss.instances.values():
            pet = boss.pet_keyword
            for name in {boss.cn, boss.jp, *((pet.cn, pet.jp) if pet is not None else ())} - {''}:
                assert not boss_name_is_special(name, boss=boss), name
            for name, prefix in ((boss.cn, '异色'), (boss.cn, '星彩'), (boss.jp, '異彩の'), (boss.jp, '星彩の')):
                assert boss_name_is_special(prefix + name, boss=boss), prefix + name
                assert boss_name_says_special(prefix + name)
            # the prefix misread, the name still tells
            if len(boss.jp) >= 2:
                assert boss_name_is_special('興彩の' + boss.jp, boss=boss)

    def test_mask_and_save_boss_screenshot(self, tmp_path, monkeypatch):
        from tasks.combat import boss_catch as bc
        # the log file opens at its first line, before the root is moved
        bc.logger.info('Boss screenshot')
        monkeypatch.setattr(bc.env, 'PROJECT_ROOT', tmp_path)
        img = np.full((720, 1280, 3), 200, dtype=np.uint8)
        saved = mask_and_save_boss_screenshot(img, prefix='test_shiny')
        assert saved and os.path.exists(saved)
        loaded = image_load(saved)
        # UID bar at bottom-left must be blacked out
        assert int(loaded[695:715, 90:270].max()) <= 5


class TestBossRulesAndCards:
    def test_catchable_and_catch_hp(self):
        bird = WorldBoss.find('WorldBoss_1001001')      # 巨刺凶鸟: pet=0, catch_hp=0
        butterfly = WorldBoss.find('WorldBoss_1001004') # 森彩灵蝶: pet=500185, catch_hp=1500
        lizard = WorldBoss.find('WorldBoss_1001017')    # 钻山蜥: catch_hp=3000

        assert not is_boss_catchable(bird)
        assert boss_catch_hp_ratio(bird) == 0.0
        assert is_boss_catchable(butterfly)
        assert boss_catch_hp_ratio(butterfly) == 0.15
        assert is_boss_catchable(lizard)
        assert boss_catch_hp_ratio(lizard) == 0.30

        # Game table invariant: 26/27 WorldBoss entries catchable, 1001001 is the only exception
        catchable = [b for b in WorldBoss.instances.values() if is_boss_catchable(b)]
        assert len(catchable) == 26
        assert all(b.id != 1001001 for b in catchable)

    def test_boss_cards_never_chromatic_1000091(self):
        chromatic = StarlinkCardKind.find(10)  # item=1000091 幻彩的星结卡
        assert chromatic.item == 1000091
        assert chromatic.fixed
        assert all(c.item != 1000091 and c.id != 10 for c in BOSS_CARDS)
        assert [c.id for c in BOSS_CARDS] == [4, 6, 5, 9]
        assert [c.item for c in BOSS_CARDS] == [1000004, 1000006, 1000005, 1000009]

    def test_boss_card_choice_prefers_purple_then_gold(self, tmp_path):
        from module.config.config_file import ConfigFile
        record = CardStockRecord(ConfigFile('apc', 'cards', folder=str(tmp_path)))
        record.set_card(1000091, 99)   # 幻彩: MUST NEVER BE CHOSEN
        record.set_card(1000004, 8)    # 闪耀紫
        record.set_card(1000006, 6)    # 卓然紫
        record.set_card(1000005, 7)    # 鎏光金
        record.set_card(1000009, 5)    # 无瑕金

        fam, kind = boss_card_choice(stock_record=record, reserve=5, card='boss')
        assert fam == 'purple' and kind.item == 1000004

        record.set_card(1000004, 5)
        fam, kind = boss_card_choice(stock_record=record, reserve=5, card='boss')
        assert fam == 'purple' and kind.item == 1000006

        record.set_card(1000006, 5)
        fam, kind = boss_card_choice(stock_record=record, reserve=5, card='boss')
        assert fam == 'gold' and kind.item == 1000005

        record.set_card(1000005, 4)
        record.set_card(1000009, 5)
        fam, kind = boss_card_choice(stock_record=record, reserve=5, card='boss')
        assert fam == '' and kind is None
        assert boss_card_families('boss', stock_record=record, reserve=5) == []

    def test_boss_card_choice_ignores_cheaper_only_partial_stock(self, tmp_path):
        from module.config.config_file import ConfigFile
        record = CardStockRecord(ConfigFile('partial', 'cards', folder=str(tmp_path)))
        # Truncated 5-slot viewport only recorded cheaper cards (no bag scan, no purple/gold keys)
        record.update_counts({1000001: 10, 1000002: 50, 1000003: 7}, full=False, now=100)
        assert record.known
        fam, kind = boss_card_choice(stock_record=record, reserve=5, card='boss')
        assert fam == 'purple' and kind is None
        assert boss_card_families('boss', stock_record=record, reserve=5) == ['purple', 'gold']
        assert boss_card_families(('purple', 'gold'), stock_record=record, reserve=5) == ['purple', 'gold']


class StubController(FieldCombat):
    def __init__(self, image_arr):
        from alasio.testing.screenshot_device import ScreenshotDevice
        super().__init__(
            config=Config('template', task='WorldFight'),
            device=ScreenshotDevice(image_arr),
        )
        self.device.stuck_record_clear = lambda: None
        self.inputs = []
        self._manual_locked = True
        self._control_held = False
        self._control_throttle_next = 0.0
        self.control_kits = False
        self.bars = [EnemyBar(500, 48, 300, 8)]

    def is_in_main(self):
        return True

    def is_hp_bar(self):
        return True

    def hp_ratio(self):
        return 0.9

    def is_combo(self):
        return False

    def is_skill_ready(self):
        return True

    def is_ultimate_ready(self):
        return True

    def is_kibo_ready(self):
        return True

    def team_side_hp(self):
        return [0.9, 0.9]

    def appear(self, button, interval=0):
        return False

    def combat_enemy_elements(self):
        return ()

    def control_tap(self, button):
        self.inputs.append(('tap', str(button)))

    def control_hold(self):
        self._control_held = True
        self.inputs.append(('hold',))

    def control_release(self):
        if self._control_held:
            self._control_held = False
            self.inputs.append(('release',))

    def _control_grab(self):
        pass

    def _control_ungrab(self):
        pass

    def _control_open_log(self):
        pass

    def field_switch(self, hp):
        return False


class TestThrottleController:
    def test_throttle_blocks_bursts_and_paces_taps(self, monkeypatch):
        from tasks.combat import controller as cc
        from tasks.combat.field import FIGHT_ATTACK
        now = [100.0]
        monkeypatch.setattr(cc.time, 'time', lambda: now[0])

        ctrl = StubController(collection_image('combat/field_elite.webp'))
        ctrl.control_reset(record_ocr=False)

        # Stage 2 throttle: first acquires lockon if unlocked, then spaced basic taps only (no ultimate/skill/kibo/swap)
        assert ctrl.control_step(ctrl.bars, throttle=True) == 'lockon'
        assert ctrl.control_step(ctrl.bars, throttle=True) == 'attack'
        atk = str(FIGHT_ATTACK)
        assert [('tap', 'FIGHT_LOCKON'), ('tap', atk)] == [i for i in ctrl.inputs if i[0] != 'release']
        assert not ctrl._control_held

        # Second step within THROTTLE_TAP_PAUSE does NOT attack again
        now[0] += THROTTLE_TAP_PAUSE * 0.5
        assert ctrl.control_step(ctrl.bars, throttle=True) == 'wait'
        assert sum(1 for i in ctrl.inputs if i == ('tap', atk)) == 1

        # After pause elapses, another gentle tap fires
        now[0] += THROTTLE_TAP_PAUSE
        assert ctrl.control_step(ctrl.bars, throttle=True) == 'attack'
        assert sum(1 for i in ctrl.inputs if i == ('tap', atk)) == 2

        # Emergency low HP swap STILL triggers under throttle
        ctrl.hp_ratio = lambda: 0.25
        ctrl.field_switch = lambda hp: ctrl.control_tap('TEAM_SIDE_TOP') or True
        assert ctrl.control_step(ctrl.bars, throttle=True) == 'switch'
        assert ctrl.inputs[-1] == ('tap', 'TEAM_SIDE_TOP')


class TestFieldCatchHpAndShinyGuard:
    def test_two_stage_weaken_stops_at_catch_hp(self, clock, monkeypatch):
        from tasks.combat import field as cf
        hp_50 = make_boss_hp_frame(0.50)
        hp_25 = make_boss_hp_frame(0.25)   # Inside Stage 2: (0.15, 0.30]
        hp_14 = make_boss_hp_frame(0.14)   # <= catch_hp 0.15
        seq = [hp_50] * 3 + [hp_25] * 2 + [hp_14] * 3
        idx = [0]
        throttles = []

        def next_frame():
            im = seq[min(idx[0], len(seq) - 1)]
            idx[0] += 1
            return im

        monkeypatch.setattr(cf, 'boss_name_ocr', lambda im: '森彩灵蝶')
        main = field(clock, next_frame)
        orig_step = main.control_step

        def spy_step(bars, approach=False, throttle=False, no_burst=False):
            throttles.append(throttle)
            main.inputs.append(('step', throttle))
            return orig_step(bars, approach=approach, throttle=throttle, no_burst=no_burst)

        main.control_step = spy_step
        butterfly = WorldBoss.find('WorldBoss_1001004')
        res = main.field_fight(timeout=30, provoke=True, catch_hp=0.15, boss=butterfly)
        assert res == 'catch_ready'
        assert False in throttles and True in throttles
        assert not main._control_held

    @pytest.mark.parametrize('name', ['异色森彩灵蝶', '星彩森彩灵蝶', '珍迹森彩灵蝶'])
    def test_shiny_boss_aborts_with_zero_attacks(self, clock, tmp_path, monkeypatch, name):
        from tasks.combat import boss_catch as bc
        from tasks.combat import field as cf
        monkeypatch.setattr(bc.env, 'PROJECT_ROOT', tmp_path)
        monkeypatch.setattr(cf, 'boss_name_ocr', lambda im: name)

        main = field(clock, frame('combat/field_elite'))
        main.control_attack = 'hold'
        main.control_hold()
        butterfly = WorldBoss.find('WorldBoss_1001004')
        seen_cb = []
        warnings = []
        orig_warn = cf.logger.warning

        def spy_warn(msg, *args, **kwargs):
            warnings.append(str(msg))
            orig_warn(msg, *args, **kwargs)

        monkeypatch.setattr(cf.logger, 'warning', spy_warn)
        res = main.field_fight(
            timeout=30,
            provoke=True,
            catch_hp=0.15,
            boss=butterfly,
            shiny_action='abort',
            on_shiny=lambda n, p: seen_cb.append((n, p)),
        )

        assert res == 'shiny'
        assert any(f'发现异色/特殊头目 {name}' in w for w in warnings)
        assert not main._control_held
        # Zero offensive attacks/taps/skills made; only release + retreat
        assert ('release-attack',) in main.inputs
        assert all(it[0] in ('release-attack', 'hold') for it in main.inputs[main.inputs.index(('release-attack',)):])
        assert all(it[0] != 'attack' for it in main.inputs)
        assert len(seen_cb) == 1 and seen_cb[0][0] == name and os.path.exists(seen_cb[0][1])

    def test_shiny_boss_starlink_only_mode(self, clock, tmp_path, monkeypatch):
        from tasks.combat import boss_catch as bc
        from tasks.combat import field as cf
        monkeypatch.setattr(bc.env, 'PROJECT_ROOT', tmp_path)
        monkeypatch.setattr(cf, 'boss_name_ocr', lambda im: '异色森彩灵蝶')

        main = field(clock, frame('combat/field_elite'))
        butterfly = WorldBoss.find('WorldBoss_1001004')
        res = main.field_fight(
            timeout=30,
            provoke=True,
            catch_hp=0.15,
            boss=butterfly,
            shiny_action='starlink_only',
        )
        assert res == 'shiny_starlink'
        assert all(it[0] != 'attack' for it in main.inputs)


class StubBossCatch(BossCatchMixin):
    def __init__(self, tmp_path, fight_results, catch_runs):
        self.config = Config('template', task='WorldFight')
        self.stock = CardStockRecord(ConfigFile_at(tmp_path))
        self.stock.set_card(1000004, 12)  # 闪耀紫
        self.fight_results = list(fight_results)
        self.catch_runs = list(catch_runs)
        self.device = type('D', (), {'image': make_boss_hp_frame(0.14)})()
        self.fight_calls = 0
        self.catch_calls = 0
        self.combat_enemies = ()
        self.throws_log = []
        self.caught_kibo = None
        self.released = 0
        self.retreated = 0

    def kibo_card_stock(self):
        return self.stock

    def kibo_follower_away(self):
        pass

    def field_must_leave(self, groups=(), boss=None):
        return False

    def field_fight(self, **kwargs):
        self.fight_calls += 1
        return self.fight_results.pop(0)

    def catch(self, card='boss', reserve=5, throws=5, boss=True, stop_on_escape=True):
        self.catch_calls += 1
        res, log, kibo, post_img = self.catch_runs.pop(0)
        self.throws_log = list(log)
        self.caught_kibo = kibo
        if post_img is not None:
            self.device.image = post_img
        return res

    def control_release(self):
        self.released += 1

    def field_retreat(self):
        self.retreated += 1


def ConfigFile_at(tmp_path):
    from module.config.config_file import ConfigFile
    return ConfigFile('apc', 'cards', folder=str(tmp_path))


class TestBossWeakenAndCatch:
    def test_escape_while_hp_above_reweakens_then_catches(self, tmp_path, monkeypatch):
        from tasks.combat import boss_catch as bc
        monkeypatch.setattr(bc, 'boss_name_ocr', lambda im: '森彩灵蝶')

        butterfly = WorldBoss.find('WorldBoss_1001004')
        hp_high = make_boss_hp_frame(0.22)  # > 0.15 catch_hp
        stub = StubBossCatch(
            tmp_path,
            fight_results=['catch_ready', 'catch_ready'],
            catch_runs=[
                ('escaped', [{'result': 'hit_failed'}], None, hp_high),
                ('caught', [{'result': 'caught'}], KiboSpecies.find(500185), None),
            ],
        )
        out = stub.boss_weaken_and_catch(butterfly, card='boss', reserve=5, max_throws=5)
        assert out.status == 'caught'
        assert out.throws == 2 and out.cards_spent == 2
        assert out.caught_kibo == KiboSpecies.find(500185)
        assert stub.fight_calls == 2 and stub.catch_calls == 2

    def test_escape_while_hp_below_catch_hp_skips_reweaken(self, tmp_path, monkeypatch):
        from tasks.combat import boss_catch as bc
        monkeypatch.setattr(bc, 'boss_name_ocr', lambda im: '森彩灵蝶')

        butterfly = WorldBoss.find('WorldBoss_1001004')
        hp_low = make_boss_hp_frame(0.12)  # <= 0.15 catch_hp
        stub = StubBossCatch(
            tmp_path,
            fight_results=['catch_ready'],
            catch_runs=[
                ('escaped', [{'result': 'hit_failed'}], None, hp_low),
                ('caught', [{'result': 'caught'}], KiboSpecies.find(500185), None),
            ],
        )
        out = stub.boss_weaken_and_catch(butterfly, card='boss', reserve=5, max_throws=5)
        assert out.status == 'caught'
        assert stub.fight_calls == 1 and stub.catch_calls == 2

    def test_escapes_without_counted_throws_are_bounded(self, tmp_path, monkeypatch):
        # JP live 12-20: star-link opened and left again at a boss under its catch HP until GameTooManyClickError
        from tasks.combat import boss_catch as bc
        from tasks.combat.boss_catch import MAX_BOSS_REALIGNS
        monkeypatch.setattr(bc, 'boss_name_ocr', lambda im: '森彩灵蝶')
        butterfly = WorldBoss.find('WorldBoss_1001004')
        hp_low = make_boss_hp_frame(0.12)
        stub = StubBossCatch(
            tmp_path,
            fight_results=['catch_ready'],
            catch_runs=[('escaped', [{'result': 'miss_refunded'}], None, hp_low)] * 30,
        )
        out = stub.boss_weaken_and_catch(butterfly, card='boss', reserve=5, max_throws=5)
        assert out.status == 'escaped'
        assert stub.catch_calls <= 5 + MAX_BOSS_REALIGNS + 2

    def test_missed_does_not_loop_forever(self, tmp_path, monkeypatch):
        from tasks.combat import boss_catch as bc
        monkeypatch.setattr(bc, 'boss_name_ocr', lambda im: '森彩灵蝶')
        butterfly = WorldBoss.find('WorldBoss_1001004')
        stub = StubBossCatch(
            tmp_path,
            fight_results=['catch_ready'],
            catch_runs=[('missed', [{'result': 'miss_refunded'}], None, None)] * 5,
        )
        out = stub.boss_weaken_and_catch(butterfly, card='boss', reserve=5, max_throws=3)
        assert out.status == 'missed'
        # 1 initial throw + MAX_BOSS_REALIGNS (3) retries, then stops cleanly
        assert stub.catch_calls == 4

    def test_missed_knockback_rechecks_hp_and_reweakens_or_recatches(self, tmp_path, monkeypatch):
        from tasks.combat import boss_catch as bc
        monkeypatch.setattr(bc, 'boss_name_ocr', lambda im: '森彩灵蝶')
        butterfly = WorldBoss.find('WorldBoss_1001004')

        # Knocked out of Star-link while boss healed above catch_hp -> re-weaken then catch
        hp_high = make_boss_hp_frame(0.24)
        stub1 = StubBossCatch(
            tmp_path,
            fight_results=['catch_ready', 'catch_ready'],
            catch_runs=[
                ('missed', [{'result': 'unknown'}], None, hp_high),
                ('caught', [{'result': 'caught'}], KiboSpecies.find(500185), None),
            ],
        )
        out1 = stub1.boss_weaken_and_catch(butterfly, card='boss', reserve=5, max_throws=5)
        assert out1.status == 'caught'
        assert stub1.fight_calls == 2 and stub1.catch_calls == 2

        # Knocked out of Star-link while boss still <= catch_hp -> re-enter Star-link without re-weakening
        hp_low = make_boss_hp_frame(0.11)
        stub2 = StubBossCatch(
            tmp_path,
            fight_results=['catch_ready'],
            catch_runs=[
                ('missed', [{'result': 'unknown'}], None, hp_low),
                ('caught', [{'result': 'caught'}], KiboSpecies.find(500185), None),
            ],
        )
        out2 = stub2.boss_weaken_and_catch(butterfly, card='boss', reserve=5, max_throws=5)
        assert out2.status == 'caught'
        assert stub2.fight_calls == 1 and stub2.catch_calls == 2

        # Knocked out and boss HP bar gone -> returns 'missed' (not false 'died')
        stub3 = StubBossCatch(
            tmp_path,
            fight_results=['catch_ready'],
            catch_runs=[('missed', [{'result': 'unknown'}], None, np.zeros((720, 1280, 3), dtype=np.uint8))],
        )
        out3 = stub3.boss_weaken_and_catch(butterfly, card='boss', reserve=5, max_throws=5)
        assert out3.status == 'missed'
        assert stub3.catch_calls == 1

    def test_flying_boss_allows_three_realigns_on_none(self, tmp_path):
        butterfly = WorldBoss.find('WorldBoss_1001004')
        stub = StubBossCatch(
            tmp_path,
            fight_results=['catch_ready'] * 4,
            catch_runs=[
                ('none', [], None, None),
                ('none', [], None, None),
                ('none', [], None, None),
                ('caught', [{'result': 'caught'}], KiboSpecies.find(500185), None),
            ],
        )
        out = stub.boss_weaken_and_catch(butterfly, card='boss', reserve=5, max_throws=5)
        assert out.status == 'caught'
        assert stub.fight_calls == 4 and stub.catch_calls == 4

        # 4th 'none' exceeds MAX_BOSS_REALIGNS=3 and returns 'none'
        stub_fail = StubBossCatch(
            tmp_path,
            fight_results=['catch_ready'] * 5,
            catch_runs=[('none', [], None, None)] * 5,
        )
        out_fail = stub_fail.boss_weaken_and_catch(butterfly, card='boss', reserve=5, max_throws=5)
        assert out_fail.status == 'none'
        assert stub_fail.fight_calls == 4 and stub_fail.catch_calls == 4

    def test_box_full_aborts_boss_catch_cleanly(self, tmp_path):
        butterfly = WorldBoss.find('WorldBoss_1001004')
        stub = StubBossCatch(
            tmp_path,
            fight_results=['catch_ready'],
            catch_runs=[('box_full', [], None, None)],
        )
        out = stub.boss_weaken_and_catch(butterfly, card='boss', reserve=5, max_throws=5)
        assert out.status == 'box_full'
        assert stub.fight_calls == 1 and stub.catch_calls == 1 and stub.retreated == 0

    def test_uncatchable_and_no_cards(self, tmp_path):
        bird = WorldBoss.find('WorldBoss_1001001')
        butterfly = WorldBoss.find('WorldBoss_1001004')
        stub = StubBossCatch(tmp_path, [], [])
        assert stub.boss_weaken_and_catch(bird).status == 'uncatchable'

        stub.stock.set_card(1000004, 5)  # right at reserve=5
        assert stub.boss_weaken_and_catch(butterfly, reserve=5).status == 'no_boss_cards'

    def test_world_fight_no_cards_calls_home_produce(self, monkeypatch):
        wf = WorldFight(config=Config('template', task='WorldFight'),
                        device=type('D', (), {'image': np.zeros((720, 1280, 3), dtype=np.uint8)})())
        wf.config.WorldFight.CatchBoss = True
        calls = []
        monkeypatch.setattr(wf.config, 'task_call', lambda name, force_call=False: calls.append(name))
        monkeypatch.setattr(wf.config, 'cross_get', lambda *a, **kw: True)
        monkeypatch.setattr(wf, 'world_fight_team_ok', lambda: True)
        monkeypatch.setattr(wf, '_world_fight_follower_away', lambda: None)
        monkeypatch.setattr(wf, 'boss_weaken_and_catch', lambda *a, **kw: type('O', (), {'status': 'no_boss_cards'})())

        butterfly = WorldBoss.find('WorldBoss_1001004')
        stop = RouteStop(
            position=butterfly.position,
            kind='boss',
            target=RouteTarget(
                position=butterfly.position,
                kind='boss',
                object_id=0,
                spawner=0,
                plane=butterfly.plane_id,
                ref=butterfly.enemy_group,
            ),
        )
        with pytest.raises(WorldFightOver, match='no_boss_cards'):
            wf.world_fight_stop(stop)
        assert wf.world_fight_no_cards
        assert calls == ['HomeProduce']
