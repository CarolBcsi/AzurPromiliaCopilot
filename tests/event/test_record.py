from types import SimpleNamespace

import pytest

import tasks.event.record as record
from tasks.event.keywords import EventClears, EventDelivery, EventStage, GameEvent
from tasks.item.keywords import resolve_item


@pytest.fixture
def config(tmp_path, monkeypatch):
    real = record.ConfigFile
    monkeypatch.setattr(record, 'ConfigFile', lambda config, name: real(config, name, folder=str(tmp_path)))
    return SimpleNamespace(config_name='apc', is_template_config=False)


def test_keywords():
    stages = sorted(EventStage.instances.values(), key=lambda s: s.index)
    assert [s.index for s in stages] == list(range(1, 13))
    assert (stages[0].cn, stages[0].jp, stages[-1].cn, stages[-1].level) == ('灵奏之章', '霊奏の章', '告灵之章', 80)
    assert all(s.stamina == 30 and s.bonus == 60 and s.bonus_claims == 6 for s in stages)
    assert [s.points for s in stages] == sorted(s.points for s in stages)
    assert sorted(c.clears for c in EventClears.instances.values()) == [10, 20, 30, 40, 50, 60]
    assert GameEvent.find(10001).points == 10011
    for delivery in EventDelivery.instances.values():
        for ref in delivery.items + delivery.reward:
            assert resolve_item(ref) is not None


def test_keep(config):
    day = record.server_time
    # Two weeks ahead nothing is held back, two days ahead every item is
    assert record.event_keep(config, day('2026-12-10 12:00')) == {}
    keep = record.event_keep(config, day('2026-12-22 12:00'))
    assert len(keep) == 14 and set(keep.values()) == {5}
    # A delivery made frees its items
    record.event_record_set(config, 30001, delivered=[101])
    assert ('common_item', 301000) not in record.event_keep(config, day('2026-12-26 12:00'))
    assert len(record.event_keep(config, day('2026-12-26 12:00'))) == 12
    assert record.event_keep(config, day('2027-01-05 04:00')) == {}


def test_the_page_decides_the_end(config):
    day = record.server_time
    record.event_record_set(config, 30001, end=int(day('2026-12-30 03:59').timestamp()))
    assert record.event_window(config, 30001)[1] == day('2026-12-30 03:59')
    assert record.event_keep(config, day('2026-12-31 12:00')) == {}
    # The rest of the record stays
    record.event_record_set(config, 30001, delivered=[107])
    assert record.event_window(config, 30001)[1] == day('2026-12-30 03:59')
