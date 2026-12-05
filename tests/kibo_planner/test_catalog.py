from tasks.grow.keywords import GrowConstant, GrowLine
from tasks.kibo.keywords import KiboDna, KiboLabour, KiboPotential, KiboSpecies, KiboStarSoul, KiboTrainCost
from tasks.kibo_planner import catalog
from tasks.kibo_planner.model import slot_dna_i18n, slot_dna_options
from tasks.planner.model import FRUIT, UNI


class TestEvolutionAndStarSoulCatalog:
    def test_butterfly_family_and_evolution_items(self):
        # 168: 小浮蝶(500043) -> 浮蝶(500044) -> 幻蝶(500045) -> 森彩灵蝶(500185)
        chain = catalog.family_chain(500185)
        assert [s.id for s in chain] == [500043, 500044, 500045, 500185]
        assert catalog.root_species(500185).id == 500043
        assert catalog.final_species(500043).id == 500185

        # Root/幻蝶 -> 森彩灵蝶 requires 1x 499002 (蝶变映镜)
        assert catalog.evolution_cost(500185) == {('common_item', 499002): 1}
        assert catalog.evolution_cost(500185, from_species_id=500045) == {('common_item', 499002): 1}
        # Catching 森彩灵蝶 directly (Boss) needs zero evo mats
        assert catalog.evolution_cost(500185, from_species_id=500185) == {}

    def test_butterfly_starsoul_exact_cost(self):
        sp = KiboSpecies.instances[500185]
        assert sp.starsoul_id == 2100
        assert sp.starsoul_item == 2200008
        assert len(KiboStarSoul.instances[2100].nodes) == 21

        # Exact verified 2100 totals at max cap
        full = catalog.starsoul_cost(500185, level_cap=100)
        assert full[UNI] == 631000
        assert full[('common_item', 2200008)] == 21
        assert full[('common_item', 1720001)] == 100
        assert full[('common_item', 1720002)] == 80
        assert full[('common_item', 1720003)] == 60
        assert full[('common_item', 1720004)] == 50

        # Account level gate respects node.unlock_level <= 50
        gated = catalog.starsoul_cost(500185, level_cap=50)
        assert gated[('common_item', 2200008)] < 21
        assert gated[UNI] < 631000

    def test_train_supply_and_potential_costs(self):
        sp = KiboSpecies.instances[500185]
        assert sp.rarity == 6
        assert KiboTrainCost.instances[6].recommend_cost == (('common_item', 1760000, 640),)
        assert catalog.train_supply_cost(500185, attempts=2, recommend=True) == {
            ('common_item', 1760000): 1280
        }
        assert catalog.train_supply_cost(500185, attempts=2, recommend=False) == {
            ('common_item', 1760000): 640
        }
        # Rarity 0 / NPC guarded safely
        assert catalog.train_supply_cost(198003, attempts=3) == {}

        # Butterfly attr_recommend = (1 攻击, 229 超限强度) -> 1700001 & 1700006
        pot = catalog.potential_fruit_cost(500185, target_level=5, current_level=1)
        assert len(pot) == 2
        assert all(val == 4 for val in pot.values())
        pot_attrs = {p.attribute for p in KiboPotential.instances.values() if ('common_item', p.fruit_item) in pot}
        assert pot_attrs == {1, 229}

    def test_exp_and_grow_constant(self):
        exp = catalog.exp_cost(1, 0, 50)
        assert exp[FRUIT] == GrowLine.kibo().exp_to(1, 0, 50)
        fruits = catalog.fruit_equivalents(exp[FRUIT])
        assert sum(item.exp * cnt for item, cnt in fruits) >= exp[FRUIT]
        assert catalog.dna_mutation_limit() == GrowConstant.get('KIBO_DNA_MUTATION_TIMES_LIMIT', 100) == 100


class TestRoutesCardsAndLabourCatalog:
    def test_butterfly_boss_route_and_dna_filter(self):
        boss_routes = catalog.species_routes(500185, include_family=False, route_source='boss_only')
        assert len(boss_routes) == 1
        r = boss_routes[0]
        assert r['kind'] == 'boss'
        assert r['boss_id'] == 1001004
        assert r['reborn_seconds'] == 60
        assert catalog.card_tier_for(500185, 'boss') == 'boss'
        assert catalog.expected_cards_per_catch(500185, 'boss') >= 1

        terms, ids = catalog.resolve_dna_filter('全能|无孔不入|大力士|超凡|锐不可当')
        assert terms == ['全能', '无孔不入', '大力士', '超凡', '锐不可当']
        assert 533821 in ids  # 全能
        assert 533825 in ids  # 超凡
        assert len(ids) >= len(terms)
        assert KiboDna.instances[533821].cn == '全能'

    def test_dna_filter_order_and_options_backward_compat(self):
        # filter-order tuple of KiboDna_* names
        terms, ids = catalog.resolve_dna_filter(
            ('KiboDna_533821', 'KiboDna_533815', 'KiboDna_533818', 'KiboDna_533825', 'KiboDna_536026')
        )
        assert terms == ['全能', '无孔不入', '大力士', '超凡', '锐不可当']
        assert ids == (533821, 533815, 533818, 533825, 536026)

        # filter-order '>' string syntax and numeric IDs
        terms_str, ids_str = catalog.resolve_dna_filter('KiboDna_533821 > KiboDna_533815 > 536026')
        assert terms_str == ['全能', '无孔不入', '锐不可当']
        assert ids_str == (533821, 533815, 536026)

        # Empty forms
        assert catalog.resolve_dna_filter(()) == ([], ())
        assert catalog.resolve_dna_filter([]) == ([], ())
        assert catalog.resolve_dna_filter('') == ([], ())
        assert catalog.resolve_dna_filter(None) == ([], ())

        # Options sorted by grade_score descending with unique i18n labels
        opts = slot_dna_options()
        assert len(opts) == len(KiboDna.instances)
        scores = [KiboDna.find(name).grade_score for name in opts]
        assert scores == sorted(scores, reverse=True)
        for top_dna in ('KiboDna_533821', 'KiboDna_533815', 'KiboDna_533818', 'KiboDna_533825'):
            assert opts.index(top_dna) < 25
        labels = slot_dna_i18n('zh-CN')
        assert labels['KiboDna_533821'] == '全能 (+639)'
        assert labels['KiboDna_536026'] == '锐不可当 (+512)'
        assert len(set(labels.values())) == len(labels)

    def test_labour_ranking_prefers_small_obtainable_species(self):
        for lid in sorted(KiboLabour.instances):
            cands = catalog.best_labour_candidates(lid, limit=3)
            assert cands, f'Expected obtainable candidate for KiboLabour {lid}'
            best_sp, lo, _score = cands[0]
            assert best_sp.catchable and best_sp.rarity > 0
            assert best_sp.size == 1 or lo >= 40
            assert catalog.has_obtainable_route(best_sp.id)
