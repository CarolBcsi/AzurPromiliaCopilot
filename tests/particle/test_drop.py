"""What fell to her without a fight that was won: the lines with what was got, and what they count for"""
import math
from dataclasses import replace
from types import SimpleNamespace

import pytest

from tasks.item.keywords import Item
from tasks.map.route.target import select_targets
from tasks.map.world.world import DONE, SKIP
from tasks.particle import drop, farm
from tasks.particle.drop import drop_product, item_names, product_names
from tasks.particle.farm import ParticleFarm
from tasks.particle.keywords import ParticleCamp
from tasks.particle.plan import ParticleGain, target_camp
from tests.particle.test_farm import stops_of, stub  # noqa: F401
from tests.particle.test_gate import CAMP
from tests.particle.test_lock import BESIDE, OTHER, OVER, OWN, UNREAD, Camp

OF_CAMP = target_camp(CAMP)
PRODUCT = OF_CAMP.products[0]


class TestNames:
    @pytest.mark.parametrize('text, item', [
        # Live 2026-12-28 09:34, 09:25
        ('遗落旧蜕x3', 302022), ('空脉叶片x2', 302027), ('苔覆土壤x2', 302016), ('空脈の葉×2', 302027),
        ('遗落旧锐x3', 302022),
        # Money comes from chests too, the others from plants, ore and shops
        ('尤尼x10', 0), ('纤维x1', 0), ('汁石x2', 0), ('斑斓羽冠x1', 0), ('', 0), ('x3', 0), ('叶片x2', 0),
    ])
    def test_a_line(self, text, item):
        assert drop_product(text) == item

    def test_every_product_of_the_camps_is_known(self):
        assert {p for camp in ParticleCamp.instances.values() for p in camp.products} == set(product_names().values())
        assert all(camp.products for camp in ParticleCamp.instances.values())
        assert set(product_names().values()) == set(range(302011, 302029)) <= set(Item.instances)
        assert len(item_names()) > 500


@pytest.fixture
def camp(monkeypatch):
    camp = Camp(monkeypatch)
    # The lines on every look, one after the other, the last one stays
    camp.lines_shown, camp.reads = [frozenset()], []

    def read(image):
        camp.reads.append(list(camp.done))
        return camp.lines_shown.pop(0) if len(camp.lines_shown) > 1 else camp.lines_shown[0]

    monkeypatch.setattr(farm, 'drop_products', read)
    return camp


class TestFell:
    def test_a_new_line_after_the_strike(self, camp):
        camp.lines_shown = [frozenset(), frozenset({PRODUCT})]
        done = camp.visit({OVER: OWN}, {OVER: OWN}, {}, {})
        assert 'attack' in done
        assert [fallen.id for fallen in camp.ui._particle_fell] == [OF_CAMP.id]
        # Nothing is read before the strike, it waits for nothing
        assert 'attack' in camp.reads[0]

    def test_a_line_from_before_is_none(self, camp):
        camp.lines_shown = [frozenset({PRODUCT})]
        assert 'attack' in camp.visit({OVER: OWN}, {OVER: OWN}, {}, {})
        assert camp.reads and not camp.ui._particle_fell

    def test_a_line_from_before_misread_on_one_look_is_none(self, camp):
        camp.lines_shown = [frozenset({PRODUCT}), frozenset(), frozenset({PRODUCT})]
        assert 'attack' in camp.visit({OVER: OWN}, {OVER: OWN}, {}, {}, {}, {})
        assert len(camp.reads) > 2 and not camp.ui._particle_fell

    def test_a_product_of_another_kibo_is_none(self, camp):
        other = next(p for p in product_names().values() if p not in OF_CAMP.products)
        camp.lines_shown = [frozenset(), frozenset({other})]
        assert 'attack' in camp.visit({OVER: OWN}, {OVER: OWN}, {}, {})
        assert not camp.ui._particle_fell

    @pytest.mark.parametrize('look', [{OVER: OTHER}, {OVER: UNREAD}, {OVER: OWN, BESIDE: UNREAD}])
    def test_nothing_is_read_without_a_strike(self, camp, look):
        camp.lines_shown = [frozenset(), frozenset({PRODUCT})]
        assert 'attack' not in camp.visit(look, look, look)
        assert not camp.reads and not camp.ui._particle_fell

    def test_no_reading_between_the_look_and_a_strike(self, camp):
        done = camp.visit(*[{OVER: OWN}] * 6)
        assert done.count('attack') > 1
        # Each reading comes with one more strike done than the one before it, none in between
        assert [reads.count('attack') for reads in camp.reads] == sorted({r.count('attack') for r in camp.reads})
        assert all(next(step for step in reversed(reads) if step != 'walk') == 'attack' for reads in camp.reads)

    def test_the_only_kibo_of_the_camp_ends_the_looks(self, camp, monkeypatch):
        monkeypatch.setattr(ParticleFarm, 'is_particle_camp_fallen', lambda ui, camp: bool(ui._particle_fell))
        camp.lines_shown = [frozenset(), frozenset({PRODUCT})]
        done = camp.visit({OVER: OWN}, {OVER: OWN}, *[{}] * 5)
        # What a second strike hides is read after it, there is no third
        assert done.count('attack') == 2 and 'turn' not in done

    def test_in_the_fight_once_a_second(self, camp, monkeypatch):
        camp.lines_shown = [frozenset(), frozenset(), frozenset({PRODUCT})]
        monkeypatch.setattr(farm, 'enemy_bars', lambda image: [])
        ui = camp.ui
        with ui.particle_gate(CAMP):
            ui._particle_struck, ui._field_starting = frozenset(OF_CAMP.species), False
            for step in range(12):
                camp.seen, camp.now = {}, camp.now + .3
                ui.field_kibo_plates()
            assert len(camp.reads) == 3 and ui._particle_fell

    def test_not_while_one_fights(self, camp, monkeypatch):
        monkeypatch.setattr(farm, 'enemy_bars', lambda image: ['bar'])
        with camp.ui.particle_gate(CAMP):
            camp.ui._particle_struck, camp.ui._field_starting = frozenset(OF_CAMP.species), False
            for step in range(5):
                camp.seen, camp.now = {}, camp.now + 1.
                camp.ui.field_kibo_plates()
        assert not camp.reads


class TestCount:
    @pytest.fixture
    def visit(self, stub, tmp_path, monkeypatch):  # noqa: F811
        stop = stops_of(stub, tmp_path)[0]
        stub.particle_gain = ParticleGain()
        stub.field_go_away = lambda toward=None, camp=None: True
        stub.particle_capture = lambda name: None
        stub.looked = []
        stub.particle_neighbours = stub.looked.append
        own = target_camp(stop.target)

        def run(result, members=1, kind='enemy_fixed', beside=False):
            stub.results = [result]
            camp = SimpleNamespace(id=own.id, cn=own.cn, species=own.species, members=members, kind=kind,
                                   yield_of=own.yield_of)
            monkeypatch.setattr(farm, 'target_camp', lambda target: camp)
            fell = SimpleNamespace(id=1, cn='', members=2, kind=kind, yield_of=own.yield_of) if beside else camp
            fight = ParticleFarm.particle_camp_fight

            def fought(target, provoke):
                out = fight(stub, target, provoke)
                stub._particle_fell = (fell,)
                return out

            stub.particle_camp_fight = fought
            return stub.particle_stop(stop)

        stub.run, stub.own = run, own
        return stub

    @pytest.mark.parametrize('result, looked', [('none', 1), ('left', 0)])
    def test_the_only_kibo_is_the_camp(self, visit, result, looked):
        assert visit.run(result) == DONE
        assert (visit.particle_gain.cleared, visit.particle_gain.kibo) == (1, 0)
        # After a teleport away nothing beside it is looked at
        assert len(visit.looked) == looked

    @pytest.mark.parametrize('result', ['none', 'left'])
    @pytest.mark.parametrize('case', [dict(members=3), dict(kind='enemy_random'), dict(beside=True)])
    def test_one_of_several_is_one_kibo(self, visit, result, case):
        assert visit.run(result, **case) == SKIP
        gain = visit.particle_gain
        assert (gain.cleared, gain.kibo) == (0, 1) and not visit.looked
        members = 2 if case.get('beside') else case.get('members', 1)
        assert gain.particles == {c: v / members for c, v in visit.own.yield_of(farm_step()).items()}

    def test_a_retreat_counts_nothing(self, visit):
        with pytest.raises(farm.ParticleFarmOver):
            visit.run('retreat')
        assert visit.particle_gain.kibo == 0


class TestTheOnlyKibo:
    """Live 2026-12-28 11:03: the only 雾粘蛙 of a camp fell and was one of two, the camp was its own neighbour"""

    # 雾粘蛙 5074 of 新芽山谷
    TARGET = next(target for target in select_targets(100000, categories=('enemy_fixed',))
                  if target.ref == 5074 and math.dist(target.position, (-417.4, 41.7)) < 1)

    @pytest.mark.parametrize('second', [False, True])
    def test_by_a_real_visit(self, camp, monkeypatch, second):
        own = target_camp(self.TARGET)
        assert own.members == 1
        if second:
            x, z = self.TARGET.position
            beside = replace(self.TARGET, position=(x + 20., z), object_id=1)
            monkeypatch.setattr(farm, 'select_targets', lambda *args, **kwargs: [self.TARGET, beside])
        camp.lines_shown = [frozenset(), frozenset({own.products[0]})]
        look = {OVER: (own.species[0], own.cn, '')}
        assert 'attack' in camp.visit(look, look, {}, {}, target=self.TARGET)
        # With a second place of the camp beside it the line does not say which one fell
        assert camp.ui._particle_fell and camp.ui.is_particle_camp_fallen(own) is not second

    @pytest.mark.parametrize('plane', [100000, 101000])
    def test_no_camp_is_its_own_neighbour(self, plane):
        targets = [target for target in select_targets(plane, categories=('enemy_fixed', 'enemy_random'))
                   if target_camp(target) is not None]
        alone = 0
        for target in targets:
            own = target_camp(target)
            places = sum(0 < math.dist(other.position, target.position) <= farm.CAMPS_AROUND
                         for other in targets if target_camp(other) is own)
            assert ParticleFarm.particle_camps_around(target).count(own) == places
            alone += not places
        assert alone > 20


def farm_step():
    from tasks.particle.plan import YIELD_STEP
    return YIELD_STEP


def test_both_lines_are_read(monkeypatch):
    texts = iter(['遗落旧蜕x3', '尤尼x10'])
    monkeypatch.setattr(drop.Ocr, 'ocr_single_line', lambda self, image: next(texts))
    assert drop.drop_products(None) == {302022}
