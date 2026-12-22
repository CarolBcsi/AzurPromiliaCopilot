"""强敌 of 融冬湖: what counts as beaten, which ones wait for the main story"""
import time
from types import SimpleNamespace

import pytest

from module.config.config_file import ConfigFile
from tasks.explore import region_plan
from tasks.explore.collectibles import WorldCollectibles
from tasks.explore.panel import RegionExploreStats, reconcile_route_record
from tasks.map.route.extra import boss_chest_targets, boss_targets
from tasks.map.route.record import RouteRecord

LAKE = 101002
WAITS, PHANTOM = 1011001, 1011003
BEATEN = (1011008, 1011009, 1011011)


@pytest.fixture
def lake(tmp_path):
    """As the account stood on 12-22: three chests opened, a fight taken for a win, one boss waits for the story"""
    record = RouteRecord(ConfigFile('boss', 'route', folder=str(tmp_path)))
    bosses = {t.ref: t for t in boss_targets(101000) if t.region == LAKE}
    chests = {t.ref: t for t in boss_chest_targets(101000)}
    old = time.time() - 9 * 86400
    for ref in BEATEN:
        record.done(chests[ref], now=old)
    record.done(bosses[PHANTOM], now=old)
    return record, bosses, chests


def panel(done):
    return [RegionExploreStats(plane=101000, region_id=LAKE, region_cn='融冬湖', percent=60, bosses=(done, 5))]


def open_bosses(record, bosses):
    return {ref for ref, t in bosses.items() if record.available(t)}


def test_the_boss_without_a_chest_is_open_again(lake):
    record, bosses, _ = lake
    assert reconcile_route_record(record, panel(3), reopen_done_min_age=4 * 3600.) == {'boss': 1}
    assert open_bosses(record, bosses) == {WAITS, PHANTOM}
    assert reconcile_route_record(record, panel(3), reopen_done_min_age=4 * 3600.) == {}


def test_a_boss_the_panel_counts_stays_done(lake):
    record, bosses, _ = lake
    assert reconcile_route_record(record, panel(4)) == {}
    assert open_bosses(record, bosses) == {WAITS}


def test_a_win_after_the_panel_was_read_stays_done(lake):
    record, bosses, _ = lake
    record.done(bosses[PHANTOM])
    snapshot = {101000: time.time() - 3600}
    assert reconcile_route_record(record, panel(3), panel_updated_at=snapshot) == {}
    assert PHANTOM not in open_bosses(record, bosses)


def test_a_lost_boss_is_open_again_after_its_age(lake):
    record, bosses, chests = lake
    record.entries.pop(bosses[PHANTOM].key)
    record.failed(bosses[PHANTOM], reached=True)
    assert reconcile_route_record(record, panel(3), reopen_failed_min_age=900.) == {}
    assert PHANTOM not in open_bosses(record, bosses)
    assert reconcile_route_record(record, panel(3)) == {'boss': 1}
    assert PHANTOM in open_bosses(record, bosses)


@pytest.mark.parametrize(('answer', 'text'), [(False, True), (True, False), (None, False)])
def test_the_card_names_the_quest_a_boss_waits_for(lake, answer, text):
    record, _, _ = lake
    summaries = region_plan.compute_all_region_summaries(record, story=lambda condition: answer)
    card = next(s for s in summaries if s.region_id == LAKE)
    assert ('1个强敌要等主线「风起前夕」' in card.eta_text) == text


@pytest.mark.parametrize(('categories', 'answer', 'reads'), [
    (('boss',), False, 1), (('boss',), None, 1), (('boss',), True, 0), (('wumi',), False, 0),
])
def test_the_story_is_read_only_for_a_boss_that_waits(lake, monkeypatch, categories, answer, reads):
    from tasks.story import story
    record, _, _ = lake
    calls = []

    class Quest:
        def __init__(self, config, device):
            pass

        def story_state(self):
            calls.append(1)

    monkeypatch.setattr(story, 'StoryQuest', Quest)
    main = WorldCollectibles.__new__(WorldCollectibles)
    main.config, main.device = SimpleNamespace(config_name='boss'), object()
    main.nav_condition = lambda condition: answer
    main.story_refresh([101000], categories, record)
    assert len(calls) == reads
