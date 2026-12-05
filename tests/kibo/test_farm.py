import numpy as np
import pytest

from module.config.config import Config
from module.config.config_file import ConfigFile
from tasks.combat.boss_catch import BossCatchOutcome
from tasks.kibo.farm import (
    FarmSpot,
    farm_species_options,
    load_planner_catch_queue,
    parse_reborn_seconds,
    resolve_farm_spots,
    resolve_species,
    select_next_farm_spot,
    species_family,
)
from tasks.kibo.kibo import KiboCatch
from tasks.kibo.keywords import KiboSpecies
from tasks.kibo.stock import CardStockRecord
from tasks.world.keywords import WorldBoss


class TestSpeciesResolution:
    def test_parse_reborn_seconds(self):
        assert parse_reborn_seconds('6|60') == 60
        assert parse_reborn_seconds('6|600') == 600
        assert parse_reborn_seconds('60') == 0
        assert parse_reborn_seconds('') == 0
        assert parse_reborn_seconds(0) == 0

    def test_resolve_butterfly_family(self):
        for spec in ('森彩灵蝶', 500185, 'KiboSpecies_500185', '小浮蝶'):
            assert resolve_species(spec) is not None
        fam = species_family('森彩灵蝶', include_family=True)
        assert [s.id for s in fam] == [500043, 500044, 500045, 500185]
        # Resolving from the base stage yields the exact same 4-stage butterfly evolution chain
        assert [s.id for s in species_family('小浮蝶', include_family=True)] == [500043, 500044, 500045, 500185]
        # Exact single species mode excludes sibling evolution stages
        single = species_family('森彩灵蝶', include_family=False)
        assert [s.id for s in single] == [500185]
        # String ID and sentinel values
        assert resolve_species('500185') == KiboSpecies.find(500185)
        assert resolve_species('KiboSpecies_500185') == KiboSpecies.find(500185)
        assert resolve_species('_none') is None
        assert resolve_species('any') is None

    def test_farm_species_options_and_default(self):
        options = farm_species_options()
        assert len(options) >= 100
        assert all(s.catchable and s.cn for s in options)
        butterfly = KiboSpecies.find('KiboSpecies_500185')
        assert butterfly in options
        # Catchable WorldBosses appear near the top
        assert options.index(butterfly) < 10
        # Generated config default is the keyword name and resolves to 500185
        cfg = Config('template', task='KiboCatch')
        assert cfg.KiboCatch.FarmSpecies == 'KiboSpecies_500185'
        assert resolve_species(cfg.KiboCatch.FarmSpecies) == butterfly


class TestResolveFarmSpots:
    def test_butterfly_boss_only_wild_only_auto(self):
        boss_spots = resolve_farm_spots('森彩灵蝶', include_family=True, method='boss_only')
        assert len(boss_spots) == 1
        b = boss_spots[0]
        assert b.kind == 'boss'
        assert b.boss == WorldBoss.find('WorldBoss_1001004')
        assert b.reborn_seconds == 60

        wild_spots = resolve_farm_spots('森彩灵蝶', include_family=True, method='wild_only')
        assert wild_spots and all(s.kind in ('wild', 'fight') for s in wild_spots)
        assert any(s.species.id == 500043 for s in wild_spots)  # 小浮蝶 wild spawns

        auto_spots = resolve_farm_spots('森彩灵蝶', include_family=True, method='auto')
        assert auto_spots[0].kind == 'boss'
        assert len(auto_spots) == len(boss_spots) + len(wild_spots)

    def test_uncatchable_world_boss_excluded(self):
        bird = WorldBoss.find('WorldBoss_1001001')  # 巨刺凶鸟
        assert resolve_farm_spots(bird.cn, include_family=False, method='boss_only', boss_id=bird.id) == []

    def test_select_next_farm_spot_prefers_ready_then_shortest_wait(self):
        sp = KiboSpecies.find(500185)
        s1 = FarmSpot(key='a', kind='boss', species=sp, plane=100000, position=(0, 0), reborn_seconds=60, metres=90)
        s2 = FarmSpot(key='b', kind='boss', species=sp, plane=100000, position=(10, 0), reborn_seconds=60, metres=180)
        spot, wait = select_next_farm_spot([s1, s2], cooldowns={'a': 140.0, 'b': 110.0}, now=100.0)
        assert spot is s2 and wait == pytest.approx(10.0)

        # Unready spot 'a' waits 40s, 'b' ready now
        spot, wait = select_next_farm_spot([s1, s2], cooldowns={'a': 140.0, 'b': 95.0}, now=100.0)
        assert spot is s2 and wait == 0.0

        # Blocked spot ignored
        spot, wait = select_next_farm_spot([s1, s2], cooldowns={'a': 140.0, 'b': 95.0}, now=100.0, blocked={'b'})
        assert spot is s1 and wait == pytest.approx(40.0)

        spot, wait = select_next_farm_spot([s1, s2], cooldowns={}, now=100.0, blocked={'a', 'b'})
        assert spot is None


class _FakeDev:
    def __init__(self):
        self.image = np.zeros((720, 1280, 3), dtype=np.uint8)

    def sleep(self, t):
        pass

    def stuck_record_clear(self):
        pass


class StubFarmKibo(KiboCatch):
    def __init__(self, tmp_path, clock_now=None, outcomes=(), wild_results=()):
        super().__init__(
            config=Config('template', task='KiboCatch'),
            device=_FakeDev(),
        )
        self.stock = CardStockRecord(ConfigFile('apc', 'cards', folder=str(tmp_path)))
        self.stock.set_card(1000004, 20)  # 闪耀紫
        self.stock.set_card(1000002, 30)  # 奇特绿
        self.teleport_locked = set()
        self.now = [clock_now or 1000.0]
        self.slept = []
        self.outcomes = list(outcomes)
        self.wild_results = list(wild_results)
        self.boss_calls = []
        self.gotos = []
        self.follower_states = []
        self.caught_log = []

    def kibo_card_stock(self):
        return self.stock

    def kibo_follower_away(self):
        pass

    def ui_goto_main(self):
        pass

    def follower_set(self, state):
        self.follower_states.append(state)

    def farm_goto_spot(self, spot):
        self.gotos.append(spot.key)
        return True

    def boss_weaken_and_catch(self, boss, card='boss', reserve=5, max_throws=5, shiny_action='abort', on_shiny=None):
        self.boss_calls.append((boss.id, card, reserve, shiny_action))
        out = self.outcomes.pop(0)
        if out.status == 'caught':
            # Simulate spending one purple card
            self.stock.consume(1000004, 1)
        return out

    def farm_wild_spot(self, spot, card='cheapest', reserve=5, max_throws=5):
        return self.wild_results.pop(0) if self.wild_results else 'none'

    def kibo_caught_add(self, spot):
        self.kibo_caught += 1
        self.caught_log.append(spot.key)


class TestKiboFarmLoop:
    def test_single_boss_shadie_loop_waits_respawn_and_hits_count(self, tmp_path):
        main = StubFarmKibo(
            tmp_path,
            outcomes=[
                BossCatchOutcome(status='caught', throws=1, cards_spent=1),
                BossCatchOutcome(status='caught', throws=1, cards_spent=1),
                BossCatchOutcome(status='caught', throws=1, cards_spent=1),
            ],
        )

        def fake_sleep(sec):
            main.slept.append(sec)
            main.now[0] += sec

        caught = main.kibo_farm(
            '森彩灵蝶',
            count=3,
            method='boss_only',
            boss_reserve=5,
            now_fn=lambda: main.now[0],
            sleep_fn=fake_sleep,
        )
        assert caught == 3
        assert len(main.boss_calls) == 3
        assert all(call[0] == 1001004 for call in main.boss_calls)
        # Waited 60s reborn twice between the 3 kills of 森彩灵蝶
        assert sum(main.slept) == pytest.approx(120.0)
        assert main.stock.count(1000004) == 17
        assert not main.kibo_no_card

    def test_boss_card_reserve_stops_farm_and_triggers_no_card(self, tmp_path):
        main = StubFarmKibo(
            tmp_path,
            outcomes=[
                BossCatchOutcome(status='caught', throws=1, cards_spent=1),
                BossCatchOutcome(status='caught', throws=1, cards_spent=1),
            ],
        )
        main.stock.set_card(1000004, 6)  # Reserve=5 -> allows 1 catch then hits reserve=5!

        caught = main.kibo_farm(
            '森彩灵蝶',
            count=5,
            method='boss_only',
            boss_reserve=5,
            now_fn=lambda: main.now[0],
            sleep_fn=lambda s: main.now.__setitem__(0, main.now[0] + s),
        )
        assert caught == 1
        assert main.kibo_no_card
        assert main.stock.count(1000004) == 5

    def test_shiny_boss_blocks_spot_and_does_not_retry(self, tmp_path):
        main = StubFarmKibo(
            tmp_path,
            outcomes=[BossCatchOutcome(status='shiny', shiny_name='异色森彩灵蝶')],
        )
        caught = main.kibo_farm(
            '森彩灵蝶',
            count=3,
            method='boss_only',
            now_fn=lambda: main.now[0],
            sleep_fn=lambda s: main.now.__setitem__(0, main.now[0] + s),
        )
        assert caught == 0
        assert len(main.boss_calls) == 1


class TestPlannerQueueAndModeDispatch:
    def test_load_planner_catch_queue(self, tmp_path, monkeypatch):
        from tasks.kibo import farm as kf
        monkeypatch.setattr(kf, 'ConfigFile', lambda name, kind: ConfigFile(name, kind, folder=str(tmp_path)))

        cfg = type('Cfg', (), {'config_name': 'apc', 'is_template_config': False})()
        assert load_planner_catch_queue(cfg) == []

        f = ConfigFile('apc', 'kibo_planner', folder=str(tmp_path))
        f.save({
            'catch_queue': [
                {'species': '森彩灵蝶', 'method': 'boss', 'count': 4, 'boss_id': 1001004},
                {'species': '小浮蝶', 'route_source': 'wild', 'count': 6, 'goal_type': 'factor_farm'},
            ]
        })
        q = load_planner_catch_queue(cfg)
        assert len(q) == 2
        assert q[0] == {'species': '森彩灵蝶', 'method': 'boss_only', 'count': 4, 'family': False, 'boss_id': 1001004}
        assert q[1] == {'species': '小浮蝶', 'method': 'wild_only', 'count': 6, 'family': True, 'boss_id': 0}

    def test_run_mode_planner_fallback_and_farm(self, monkeypatch):
        kibo = KiboCatch(
            config=Config('template', task='KiboCatch'),
            device=type('Dev', (), {'image': np.zeros((720, 1280, 3), dtype=np.uint8)})(),
        )
        called = []
        monkeypatch.setattr(kibo, 'ui_goto_main', lambda: None)
        monkeypatch.setattr(kibo, 'kibo_missing', lambda: 2)
        monkeypatch.setattr(kibo, 'kibo_hunt', lambda need: called.append(('hunt', need)) or 2)
        monkeypatch.setattr(
            kibo,
            'kibo_farm',
            lambda sp, **kw: called.append(('farm', sp, kw['count'], kw['method'])) or kw['count'],
        )
        monkeypatch.setattr(kibo, '_kibo_post_run', lambda caught, need, **kw: called.append(('post', caught, need)))

        # Mode='planner' with no queue falls back gracefully to codex hunt
        kibo.config.KiboCatch.Mode = 'planner'
        kibo.run()
        assert called == [('hunt', 2), ('post', 2, 2)]

        # Mode='planner' with catch_queue runs kibo_farm per queue item
        called.clear()
        monkeypatch.setattr(
            'tasks.kibo.kibo.load_planner_catch_queue',
            lambda cfg: [
                {'species': '森彩灵蝶', 'method': 'boss_only', 'count': 3, 'family': True, 'boss_id': 1001004},
            ],
        )
        kibo.run()
        assert called == [('farm', '森彩灵蝶', 3, 'boss_only'), ('post', 3, 3)]

        # Mode='farm' runs targeted farm with keyword name, numeric ID string, and legacy CN name
        for raw_species in ('KiboSpecies_500185', '500185', '森彩灵蝶'):
            called.clear()
            kibo.config.KiboCatch.Mode = 'farm'
            kibo.config.KiboCatch.FarmSpecies = raw_species
            kibo.config.KiboCatch.FarmMethod = 'boss_only'
            kibo.config.KiboCatch.FarmCount = 5
            kibo.run()
            assert called == [('farm', raw_species, 5, 'boss_only'), ('post', 5, 5)]

    def test_farm_wild_spot_never_provokes_fight_when_no_kibo_seen(self, monkeypatch):
        from tasks.kibo.farm import FarmSpot

        kibo = KiboCatch(
            config=Config('template', task='KiboCatch'),
            device=type('Dev', (), {'image': np.zeros((720, 1280, 3), dtype=np.uint8)})(),
        )
        fight_called = []
        monkeypatch.setattr(kibo, 'kibo_follower_away', lambda: None)
        monkeypatch.setattr(kibo, 'kibo_look', lambda: None)
        monkeypatch.setattr(kibo, 'field_fight', lambda **kw: fight_called.append(kw) or 'clear')

        spot = FarmSpot(
            key='fight:500138:100000:503,-140',
            kind='fight',
            species=None,
            plane=100000,
            position=(503.2, -140.3),
            reborn_seconds=600,
            detail='Fight 红宝虫 (1)',
        )
        assert kibo.farm_wild_spot(spot) == 'none'
        assert fight_called == []
