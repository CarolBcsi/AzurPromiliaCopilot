from datetime import datetime
import math

import numpy as np
import pytest

from module.config.config import Config
from module.config.config_file import ConfigFile
from tasks.combat.boss_catch import BossCatchOutcome
from tasks.kibo.farm import (
    BOSS_DAILY_LIMIT,
    BOSS_EXCLUSION_METRES,
    BossDailyRecord,
    FarmSpot,
    farm_species_options,
    load_planner_catch_queue,
    parse_reborn_seconds,
    resolve_farm_spots,
    resolve_species,
    select_next_farm_spot,
    server_date_key,
    species_family,
)
from tasks.kibo.kibo import KiboCatch
from tasks.kibo.keywords import KiboSpecies
from tasks.kibo.stock import CardStockRecord
from tasks.map.route.record import SERVER_TZ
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

    def test_butterfly_filters_boss_duplicate_story_and_near_boss_fight_spots(self):
        auto_spots = resolve_farm_spots('森彩灵蝶', include_family=True, method='auto')
        fight_spots = [s for s in auto_spots if s.kind == 'fight']
        # No boss-duplicate or uncatchable story fight spots (group 103/476/523) for 500185 森彩灵蝶
        assert all(s.species.id != 500185 for s in fight_spots)
        # No fight spot within BOSS_EXCLUSION_METRES (25m) of any WorldBoss on the same plane
        all_bosses = WorldBoss.all()
        for spot in fight_spots:
            for boss in all_bosses:
                if boss.plane_id == spot.plane:
                    dist = math.hypot(spot.position[0] - boss.position[0], spot.position[1] - boss.position[1])
                    assert dist > BOSS_EXCLUSION_METRES
        # Legitimate sibling fight spots (小浮蝶/浮蝶/幻蝶) are preserved
        assert {s.species.id for s in fight_spots} >= {500043, 500044, 500045}

        # 500360 怯影之翼 story fight (group 523) is also filtered out
        wing_wild = resolve_farm_spots('怯影之翼', include_family=False, method='wild_only')
        assert wing_wild == []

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

    def test_select_next_farm_spot_plane_locality_and_boss_wait(self):
        sp_boss = KiboSpecies.find(500185)
        sp_wild = KiboSpecies.find(500044)
        boss = FarmSpot(key='boss:1001004', kind='boss', species=sp_boss, plane=100000,
                        position=(-301.5, 167.3), reborn_seconds=60, metres=276.0)
        w_other_plane = FarmSpot(key='w:200000', kind='wild', species=sp_wild, plane=200000,
                                 position=(-3.6, 52.0), reborn_seconds=300, metres=129.0)
        w_same_far = FarmSpot(key='w:100000:far', kind='wild', species=sp_wild, plane=100000,
                              position=(-199.8, -345.1), reborn_seconds=300, metres=155.0)
        w_same_near = FarmSpot(key='w:100000:near', kind='wild', species=sp_wild, plane=100000,
                               position=(-113.3, -747.5), reborn_seconds=300, metres=175.0)

        # Unblocked boss with wait <= 65s finishes cleanly instead of thrashing away to wild spots
        spot, wait = select_next_farm_spot(
            [boss, w_other_plane, w_same_near],
            cooldowns={'boss:1001004': 160.0},
            now=100.0,
            current_plane=100000,
            current_pos=(-301.5, 167.3),
        )
        assert spot is boss and wait == pytest.approx(60.0)

        # Boss with wait > 65s yields to ready wild spots on the current plane
        spot, wait = select_next_farm_spot(
            [boss, w_other_plane, w_same_far, w_same_near],
            cooldowns={'boss:1001004': 200.0},
            now=100.0,
            current_plane=100000,
            current_pos=(-122.5, -689.6),
        )
        # Nearby spot on plane=100000 (~59m away) beats farther spot on 100000 AND smaller-metres spot on plane=200000
        assert spot is w_same_near and wait == 0.0

        # Next ready spot on plane=100000 STILL precedes plane=200000 (no map ping-pong)
        spot2, _ = select_next_farm_spot(
            [boss, w_other_plane, w_same_far, w_same_near],
            cooldowns={'boss:1001004': 200.0, 'w:100000:near': 400.0},
            now=100.0,
            current_plane=100000,
            current_pos=(-113.3, -747.5),
        )
        assert spot2 is w_same_far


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
        self.now = [clock_now or 1000.0]
        self.stock = CardStockRecord(ConfigFile('apc', 'cards', folder=str(tmp_path)))
        self.stock.set_card(1000004, 20)  # 闪耀紫
        self.stock.set_card(1000002, 30)  # 奇特绿
        self.boss_daily = BossDailyRecord(ConfigFile('apc', 'boss_daily', folder=str(tmp_path)), now=self.now[0])
        self.teleport_locked = set()
        self.slept = []
        self.outcomes = list(outcomes)
        self.wild_results = list(wild_results)
        self.boss_calls = []
        self.wild_calls = []
        self.gotos = []
        self.reloads = []
        self.follower_states = []
        self.caught_log = []

    def kibo_card_stock(self):
        return self.stock

    def kibo_boss_daily(self, now=None):
        return self.boss_daily

    def kibo_follower_away(self):
        pass

    def ui_goto_main(self):
        pass

    def follower_set(self, state):
        self.follower_states.append(state)

    def farm_reload_spot(self, spot):
        self.reloads.append(spot.key)
        self.minimap.position = (0.0, 0.0)
        return True

    def farm_goto_spot(self, spot):
        self.gotos.append(spot.key)
        self.minimap.plane = spot.plane
        self.minimap.position = spot.position
        return True

    def boss_weaken_and_catch(self, boss, card='boss', reserve=5, max_throws=5, shiny_action='abort', on_shiny=None):
        self.boss_calls.append((boss.id, card, reserve, shiny_action))
        out = self.outcomes.pop(0)
        if out.status == 'caught':
            # Simulate spending one purple card
            self.stock.consume(1000004, 1)
        return out

    def farm_wild_spot(self, spot, card='cheapest', reserve=5, max_throws=5):
        self.wild_calls.append(spot.key)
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

    def test_boss_daily_record_0400_reset_and_persistence(self, tmp_path):
        before_reset = datetime(2026, 12, 5, 3, 59, 59, tzinfo=SERVER_TZ).timestamp()
        at_reset = datetime(2026, 12, 5, 4, 0, 0, tzinfo=SERVER_TZ).timestamp()
        assert server_date_key(before_reset) == '2026-12-04'
        assert server_date_key(at_reset) == '2026-12-05'

        rec = BossDailyRecord.for_config('daily_test', folder=str(tmp_path), now=before_reset)
        for _ in range(BOSS_DAILY_LIMIT):
            rec.add(1001004, now=before_reset)
        rec.save()

        reloaded = BossDailyRecord.for_config('daily_test', folder=str(tmp_path), now=before_reset)
        assert reloaded.count(1001004, now=before_reset) == 5
        assert reloaded.is_exhausted(1001004, now=before_reset)
        assert reloaded.remaining(1001004, now=before_reset) == 0

        # Across 04:00 CN reset, counter resets to 0
        assert reloaded.count(1001004, now=at_reset) == 0
        assert not reloaded.is_exhausted(1001004, now=at_reset)
        assert reloaded.remaining(1001004, now=at_reset) == BOSS_DAILY_LIMIT

    def test_boss_daily_limit_5_switches_seamlessly_to_wild_spots(self, tmp_path):
        main = StubFarmKibo(
            tmp_path,
            outcomes=[BossCatchOutcome(status='caught', throws=1, cards_spent=1)] * 6,
            wild_results=['caught', 'caught', 'caught'],
        )
        caught = main.kibo_farm(
            '森彩灵蝶',
            count=7,
            method='auto',
            family=True,
            boss_reserve=5,
            now_fn=lambda: main.now[0],
            sleep_fn=lambda s: main.now.__setitem__(0, main.now[0] + s),
        )
        assert caught == 7
        # Exactly 5 boss catches (daily respawn cap), then 2 wild catches
        assert len(main.boss_calls) == 5
        assert len(main.wild_calls) == 2
        assert main.boss_daily.is_exhausted(1001004, now=main.now[0])

        # Second session same day skips boss completely and farms wild spots directly
        main.boss_calls.clear()
        main.wild_calls.clear()
        main.wild_results = ['caught']
        caught2 = main.kibo_farm(
            '森彩灵蝶',
            count=1,
            method='auto',
            family=True,
            boss_reserve=5,
            now_fn=lambda: main.now[0],
            sleep_fn=lambda s: main.now.__setitem__(0, main.now[0] + s),
        )
        assert caught2 == 1
        assert main.boss_calls == []
        assert len(main.wild_calls) == 1

    def test_boss_none_zone_reload_retry_and_exhaust_fallback_to_wild(self, tmp_path):
        # Case A: Standing in place after catch #1 -> 'none' -> 1 zone reload -> boss respawns and is caught
        main = StubFarmKibo(
            tmp_path,
            outcomes=[
                BossCatchOutcome(status='caught', throws=1, cards_spent=1),
                BossCatchOutcome(status='none'),
                BossCatchOutcome(status='caught', throws=1, cards_spent=1),
            ],
        )
        caught = main.kibo_farm(
            '森彩灵蝶',
            count=2,
            method='boss_only',
            now_fn=lambda: main.now[0],
            sleep_fn=lambda s: main.now.__setitem__(0, main.now[0] + s),
        )
        assert caught == 2
        assert main.reloads == ['boss:1001004']
        assert len(main.boss_calls) == 3

        # Case B: Still 'none' after zone reload -> marks boss exhausted & switches to wild spots in auto mode
        main2 = StubFarmKibo(
            tmp_path / 'b',
            outcomes=[
                BossCatchOutcome(status='caught', throws=1, cards_spent=1),
                BossCatchOutcome(status='none'),
                BossCatchOutcome(status='none'),
            ],
            wild_results=['caught', 'caught'],
        )
        caught2 = main2.kibo_farm(
            '森彩灵蝶',
            count=3,
            method='auto',
            family=True,
            now_fn=lambda: main2.now[0],
            sleep_fn=lambda s: main2.now.__setitem__(0, main2.now[0] + s),
        )
        assert caught2 == 3
        assert main2.reloads == ['boss:1001004']
        assert main2.boss_daily.is_exhausted(1001004, now=main2.now[0])
        assert len(main2.wild_calls) == 2

    def test_separate_boss_and_wild_failure_counters(self, tmp_path):
        # Boss fails BOSS_FAILURES_IN_ROW (4) times -> only boss is blocked; wild farming continues and succeeds
        main = StubFarmKibo(
            tmp_path,
            outcomes=[BossCatchOutcome(status='missed')] * 4,
            wild_results=['caught', 'caught'],
        )
        main.field_retreat = lambda: None
        caught = main.kibo_farm(
            '森彩灵蝶',
            count=2,
            method='auto',
            family=True,
            now_fn=lambda: main.now[0],
            sleep_fn=lambda s: main.now.__setitem__(0, main.now[0] + s),
        )
        assert caught == 2
        assert len(main.boss_calls) == 4
        assert len(main.wild_calls) == 2

    def test_auto_mode_boss_card_exhaustion_continues_wild_and_schedules_produce(self, tmp_path, monkeypatch):
        main = StubFarmKibo(
            tmp_path,
            outcomes=[BossCatchOutcome(status='caught', throws=1, cards_spent=1)],
            wild_results=['caught', 'caught'],
        )
        main.stock.set_card(1000004, 6)  # Reserve=5: hits reserve after 1 boss catch
        caught = main.kibo_farm(
            '森彩灵蝶',
            count=3,
            method='auto',
            family=True,
            boss_reserve=5,
            now_fn=lambda: main.now[0],
            sleep_fn=lambda s: main.now.__setitem__(0, main.now[0] + s),
        )
        # Seamlessly continued to wild spots instead of aborting at 1/3!
        assert caught == 3
        assert len(main.boss_calls) == 1
        assert len(main.wild_calls) == 2
        assert main.kibo_boss_no_card is True
        assert main.kibo_no_card is False

        # _kibo_post_run still calls HomeProduce when kibo_boss_no_card is True
        called = []
        monkeypatch.setattr(main.config, 'task_call', lambda name, force_call=False: called.append(name))
        monkeypatch.setattr(main.config, 'task_delay', lambda **kw: None)
        monkeypatch.setattr(main.config, 'cross_get', lambda *a, **kw: True)
        monkeypatch.setattr('tasks.kibo.kibo.CardStockRecord.for_config', lambda cfg: main.stock)
        monkeypatch.setattr('tasks.kibo.kibo.needs_card_crafting', lambda cfg, stock_record=None: False)
        main._kibo_post_run(caught, 3)
        assert 'HomeProduce' in called

    def test_box_full_aborts_farm_cleanly_on_boss_and_wild(self, tmp_path):
        main_boss = StubFarmKibo(tmp_path / 'boss', outcomes=[BossCatchOutcome(status='box_full')])
        caught_boss = main_boss.kibo_farm(
            '森彩灵蝶',
            count=5,
            method='auto',
            family=True,
            now_fn=lambda: main_boss.now[0],
            sleep_fn=lambda s: main_boss.now.__setitem__(0, main_boss.now[0] + s),
        )
        assert caught_boss == 0
        assert main_boss.kibo_box_full is True
        assert len(main_boss.boss_calls) == 1 and main_boss.wild_calls == []

        main_wild = StubFarmKibo(tmp_path / 'wild', wild_results=['box_full'])
        caught_wild = main_wild.kibo_farm(
            '森彩灵蝶',
            count=5,
            method='wild_only',
            family=True,
            now_fn=lambda: main_wild.now[0],
            sleep_fn=lambda s: main_wild.now.__setitem__(0, main_wild.now[0] + s),
        )
        assert caught_wild == 0
        assert main_wild.kibo_box_full is True
        assert len(main_wild.wild_calls) == 1

    def test_farm_goto_spot_exits_immediately_when_target_boss_aggros(self, tmp_path):
        main = KiboCatch(config=Config('template', task='KiboCatch'), device=_FakeDev())
        butterfly = WorldBoss.find('WorldBoss_1001004')
        spot = FarmSpot(
            key='boss:1001004',
            kind='boss',
            species=KiboSpecies.find(500185),
            plane=butterfly.plane_id,
            position=tuple(butterfly.position[:2]),
            reborn_seconds=60,
            boss=butterfly,
            detail='WorldBoss 森彩灵蝶 (1001004)',
        )
        main.minimap.plane = butterfly.plane_id
        main.minimap.position = (butterfly.position[0] + 30.0, butterfly.position[1])
        goto_calls = []
        main.world_position = lambda toward=None: (butterfly.plane, main.minimap.position)
        main.world_start = lambda *a, **kw: None
        main.WALK_LIMIT = 100.0
        main.nav_walk = lambda plane: None

        def fake_goto(*waypoints):
            goto_calls.append(len(waypoints))
            return ['is_world_combat']

        main.goto = fake_goto
        assert main.farm_goto_spot(spot) is True
        # Must NOT loop back into goto() after handle_world_combat() returns False!
        assert len(goto_calls) == 1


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

    def test_farm_wild_spot_box_full_and_refused_fight_guard(self, monkeypatch):
        kibo = KiboCatch(
            config=Config('template', task='KiboCatch'),
            device=type('Dev', (), {'image': np.zeros((720, 1280, 3), dtype=np.uint8)})(),
        )
        fight_called = []
        monkeypatch.setattr(kibo, 'kibo_follower_away', lambda: None)
        monkeypatch.setattr(kibo, 'kibo_look', lambda: 90.0)
        monkeypatch.setattr(kibo, 'kibo_approach', lambda bearing, far=True: 1)
        monkeypatch.setattr(kibo, 'field_fight', lambda **kw: fight_called.append(kw) or 'win')
        kibo.kibo_sighted = {'plate_y': 350, 'bearing': 90}

        spot = FarmSpot(
            key='fight:500043:100000:-301,24',
            kind='fight',
            species=None,
            plane=100000,
            position=(-300.6, 23.9),
            reborn_seconds=600,
            detail='Fight 小浮蝶 (1)',
        )

        # 'box_full' must propagate cleanly with zero attacks
        monkeypatch.setattr(kibo, 'catch', lambda **kw: 'box_full')
        assert kibo.farm_wild_spot(spot) == 'box_full'
        assert fight_called == []

        # 'refused' without active combat indicators must NOT invoke field_fight
        monkeypatch.setattr(kibo, 'catch', lambda **kw: 'refused')
        monkeypatch.setattr(kibo, 'is_in_fight', lambda: False)
        assert kibo.farm_wild_spot(spot) == 'refused'
        assert fight_called == []

        # 'refused' while actively under attack DOES invoke field_fight
        monkeypatch.setattr(kibo, 'is_in_fight', lambda: True)
        assert kibo.farm_wild_spot(spot) == 'refused'
        assert len(fight_called) == 1

    def test_fight_spots_prioritized_before_wild_and_colocated_merged(self):
        auto_spots = resolve_farm_spots('森彩灵蝶', include_family=True, method='auto')
        fight_spots = [s for s in auto_spots if s.kind == 'fight']
        wild_spots = [s for s in auto_spots if s.kind == 'wild']
        # Co-located multi-species butterfly camps (e.g. (-352.6, 58.4), (-652.7, -44.1)) are merged
        for i, a in enumerate(fight_spots):
            for b in fight_spots[i + 1:]:
                if a.plane == b.plane:
                    assert math.hypot(a.position[0] - b.position[0], a.position[1] - b.position[1]) > 12.0
        # Multi-spawn triple camp (-652.7, -44.1) has merged item_id >= 3
        triple = [s for s in fight_spots if abs(s.position[0] - (-652.7)) < 5 and abs(s.position[1] - (-44.1)) < 5]
        assert len(triple) == 1 and triple[0].target.item_id >= 3
        # Deterministic fight camp beats probabilistic wild habitat on the same plane
        picked, wait = select_next_farm_spot(
            wild_spots[:2] + fight_spots[:2], cooldowns={}, now=100.0, current_plane=100000
        )
        assert picked.kind == 'fight' and wait == 0.0

    def test_plateless_species_direct_catch_180_turn_and_tight_at_spot(self, monkeypatch):
        from tasks.kibo.farm import PLATELESS_SPECIES

        assert {500043, 500044, 500045} <= PLATELESS_SPECIES
        kibo = KiboCatch(
            config=Config('template', task='KiboCatch'),
            device=_FakeDev(),
        )
        turns = []
        catch_calls = []
        look_calls = []
        kibo.joystick = type('J', (), {'camera_turn': lambda self, deg: turns.append(deg)})()
        monkeypatch.setattr(kibo, 'kibo_follower_away', lambda: None)
        monkeypatch.setattr(kibo, 'kibo_look', lambda: look_calls.append(1) or None)
        results = ['none', 'caught']

        def _fake_catch(**kw):
            catch_calls.append(kw)
            return results.pop(0)

        monkeypatch.setattr(kibo, 'catch', _fake_catch)
        spot = FarmSpot(
            key='fight:500043:100000:-353,58',
            kind='fight',
            species=KiboSpecies.find(500043),
            plane=100000,
            position=(-352.6, 58.4),
            reborn_seconds=600,
            detail='Fight 小浮蝶/幻蝶 (2)',
        )
        # Tight 6m tolerance for wild/fight spots (14m is NOT at-spot, unlike 18m for boss)
        kibo.minimap.plane = 100000
        kibo.minimap.position = (-352.6, 72.4)  # 14.0m away
        assert kibo.farm_is_at_spot(spot) is False
        kibo.minimap.position = (-352.6, 62.0)  # 3.6m away
        assert kibo.farm_is_at_spot(spot) is True

        # Plateless butterfly skips kibo_look(), sweeps front 180 -> 'none', turns 180 -> 'caught'
        assert kibo.farm_wild_spot(spot) == 'caught'
        assert look_calls == []
        assert turns == [180]
        assert len(catch_calls) == 2
        assert all(c['use_plates'] is False for c in catch_calls)
