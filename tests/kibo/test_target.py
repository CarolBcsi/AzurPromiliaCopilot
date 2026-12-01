from tasks.kibo.keywords import KiboSpecies
from tasks.kibo.target import SpotRecord, kibo_clusters, walk_order, wild_kibo
from tasks.map.keywords import Teleport


class TestWildKibo:
    def test_catchable_only(self):
        targets = wild_kibo(100000)
        assert targets
        assert all(t.species.catchable for t in targets)
        # 迅狼 has 36 static placements in 新芽山谷
        assert sum(t.species.cn == '迅狼' for t in targets) == 36

    def test_species_filter(self):
        wolf = KiboSpecies.find('迅狼')
        targets = wild_kibo(100000, species=[wolf])
        assert targets and all(t.species == wolf for t in targets)
        assert wild_kibo(100000, species=[wolf.id]) == targets

    def test_key(self):
        target = wild_kibo(100000)[0]
        assert target.key == f'100000:{target.object_id}'


class TestClusters:
    def test_best_cluster(self):
        clusters = kibo_clusters(planes=[100000])
        best = clusters[0]
        assert best.teleport == Teleport.find('狼嚎平原·星脉节点')
        # 加杜 16 m south-east of the landing point
        first = best.targets[0]
        assert first.species.cn == '加杜'
        assert 15 < first.distance(best.teleport.landing) < 18
        assert all(t.distance(best.teleport.landing) <= 60 for t in best.targets)

    def test_exclude_teleport(self):
        wolf = Teleport.find('狼嚎平原·星脉节点')
        clusters = kibo_clusters(planes=[100000], exclude=[wolf])
        assert all(c.teleport != wolf for c in clusters)

    def test_skip_spots(self):
        best = kibo_clusters(planes=[100000])[0]
        first = best.targets[0]
        again = kibo_clusters(planes=[100000], skip=[first.key])
        assert first not in again[0].targets

    def test_species_cluster(self):
        clusters = kibo_clusters(species=[KiboSpecies.find('菜鸡')])
        assert clusters
        assert all(t.species.cn == '菜鸡' for c in clusters for t in c.targets)

    def test_walk_order(self):
        targets = wild_kibo(100000)[:6]
        order = walk_order((0, 0), targets)
        assert sorted(order, key=lambda t: t.object_id) == sorted(targets, key=lambda t: t.object_id)
        assert order[0] == min(targets, key=lambda t: t.distance((0, 0)))


class TestSpotRecord:
    def test_round_trip(self):
        record = SpotRecord('')
        target = wild_kibo(100000)[0]
        record.add(target, hours=2, now=1000)
        record.add('100000:1', hours=1, now=1000)
        assert record.skipped(now=1000) == {target.key, '100000:1'}
        # 1 h later the second one is due again and drops out of the text
        text = record.dump(now=1000 + 3600)
        assert text == f'{target.key}={1000 + 7200}'
        assert SpotRecord(text).skipped(now=4700) == {target.key}

    def test_broken_text(self):
        assert SpotRecord('garbage,,100000:2=abc,100000:3=99').spots == {'100000:3': 99}
