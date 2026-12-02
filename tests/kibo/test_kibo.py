import numpy as np
from alasio.testing.screenshot_device import ScreenshotDevice

from module.config.config import Config
from tasks.kibo.kibo import KiboCatch
from tasks.map.keywords import Teleport
from tasks.map.route.record import RouteRecord


class StubKibo(KiboCatch):
    """KiboCatch without the device: teleports arrive, walks give `walks`, catches give `results`"""

    def __init__(self, results=(), walks=()):
        super().__init__(config=Config('template', task='KiboCatch'),
                         device=ScreenshotDevice(np.zeros((720, 1280, 3), dtype=np.uint8)))
        self.results = list(results)
        self.walks = list(walks)
        self.teleported = []
        self.walked = []

    def teleport(self, teleport):
        self.teleported.append(teleport)
        return True

    def map_init(self, plane, position=None, radius=None):
        pass

    def goto(self, *waypoints):
        self.walked.append(waypoints)
        if self.walks:
            return self.walks.pop(0)
        return ['arrive'] * len(waypoints)

    def kibo_stop(self, stop):
        return self.results.pop(0)


def wolf_leg(main, record):
    legs = [leg for leg in main.kibo_legs(record, need=1) if leg.teleport == Teleport.find('狼嚎平原·星脉节点')]
    assert legs
    return legs[0]


class TestKiboNeed:
    def test_default_targets(self, monkeypatch):
        main = StubKibo()
        # The expiry check of a record needs the server time of a real config
        for group in (main.config.KiboCaughtToday, main.config.KiboCaughtWeek):
            monkeypatch.setattr(type(group), 'update', lambda self: None)
        # Nothing caught yet: the weekly 10 is what is missing
        assert main.kibo_need() == 10
        main.config.KiboCaughtWeek.set(9)
        main.config.KiboCaughtToday.set(1)
        assert main.kibo_need() == 1
        main.config.KiboCaughtWeek.set(10)
        assert main.kibo_need() == 0

    def test_species(self):
        main = StubKibo()
        assert main.kibo_species() is None
        main.config.KiboCatch.Species = 'KiboSpecies_500024'
        assert [s.cn for s in main.kibo_species()] == ['菜鸡']


class TestKiboLeg:
    def test_catch_until_need(self, tmp_path):
        main = StubKibo(results=['missed', 'caught', 'caught', 'caught'])
        record = RouteRecord(str(tmp_path / 'route.json'))
        leg = wolf_leg(main, record)
        caught, no_card = main.kibo_leg(leg, record, need=2)
        assert (caught, no_card) == (2, False)
        assert main.teleported == [leg.teleport]
        assert main.results == ['caught']
        assert main.config.KiboCaughtToday.Value == 2
        assert main.config.KiboCaughtWeek.Value == 2
        # The missed kibo is tried again later, the caught ones come back at the daily reset
        statuses = sorted(entry['status'] for entry in record.entries.values())
        assert statuses == ['done', 'done', 'failed']
        assert len(record.filter(leg.targets)) == len(leg.targets) - 3

    def test_no_card(self, tmp_path):
        main = StubKibo(results=['no_card', 'caught'])
        record = RouteRecord(str(tmp_path / 'route.json'))
        caught, no_card = main.kibo_leg(wolf_leg(main, record), record, need=1)
        assert (caught, no_card) == (0, True)
        assert main.results == ['caught']

    def test_unreachable(self, tmp_path):
        main = StubKibo(results=['caught'], walks=[['stuck']])
        record = RouteRecord(str(tmp_path / 'route.json'))
        leg = wolf_leg(main, record)
        caught, _ = main.kibo_leg(leg, record, need=1)
        assert caught == 1
        first = leg.targets[0]
        assert record.entries[first.key]['status'] == 'failed'

    def test_walk_ends_near_the_kibo(self, tmp_path):
        main = StubKibo(results=['caught'])
        record = RouteRecord(str(tmp_path / 'route.json'))
        main.kibo_leg(wolf_leg(main, record), record, need=1)
        end = main.walked[0][-1]
        assert end.threshold == 14 and end.blocked_threshold == 20

    def test_hunt(self, tmp_path):
        file = str(tmp_path / 'route.json')
        main = StubKibo(results=['caught'] * 3)
        assert main.kibo_hunt(need=1, record=RouteRecord(file)) == (1, False)
        assert main.results == ['caught'] * 2
        # The rerun reads the saved record and leaves the kibo caught out of the plan
        caught = next(key for key, entry in RouteRecord(file).entries.items() if entry['status'] == 'done')
        legs = main.kibo_legs(RouteRecord(file), need=1)
        assert caught not in {t.key for leg in legs for t in leg.targets}
