"""The difficulties a team lost (tasks/combat/tiers.py)"""
from datetime import datetime
from types import SimpleNamespace

import pytest

from tasks.combat import tiers
from tasks.combat.tiers import TierMemory, game_day


@pytest.fixture
def world(monkeypatch, tmp_path):
    state = SimpleNamespace(day='2026-12-22', strength=(500, 'plan a'))
    monkeypatch.setattr(tiers, 'game_day', lambda now=None: state.day)
    monkeypatch.setattr(tiers, 'team_strength', lambda config: state.strength)
    config = SimpleNamespace(config_name='test', is_template_config=False)
    state.open = lambda: TierMemory(config, folder=str(tmp_path))
    return state


def test_game_day():
    assert game_day(datetime(2026, 12, 22, 3, 59)) == '2026-12-21'
    assert game_day(datetime(2026, 12, 22, 4, 0)) == '2026-12-22'


class TestMemory:
    def test_lost(self, world):
        assert world.open().cap('crisis') is None
        world.open().lost('crisis', 6)
        # Another start of APC knows it, only for this fight
        memory = world.open()
        assert memory.cap('crisis') == 5
        assert memory.cap('weekly:1') is None
        # Lower and lower until none is left
        memory.lost('crisis', 1)
        assert memory.cap('crisis') == 0

    def test_until_stronger(self, world):
        world.open().lost('crisis', 6)
        world.day = '2026-12-23'
        assert world.open().cap('crisis') == 5
        # One the player chose is tried again every day
        assert world.open().cap('crisis', today=True) is None
        world.strength = (509, 'plan a')
        assert world.open().cap('crisis') == 5
        world.strength = (510, 'plan a')
        assert world.open().cap('crisis') is None
        # Another team is not compared
        world.strength = (400, 'plan b')
        assert world.open().cap('crisis') is None

    def test_retry(self, world):
        world.open().lost('crisis', 6)
        world.day = '2027-01-04'
        assert world.open().cap('crisis') == 5
        world.day = '2027-01-05'
        assert world.open().cap('crisis') is None

    def test_stronger_on_the_same_day(self, world):
        # The rest of the day stays lower
        world.open().lost('crisis', 6)
        world.strength = (900, 'plan a')
        assert world.open().cap('crisis') == 5

    def test_stalled(self, world):
        memory = world.open()
        memory.lost('crisis', 6, 'stalled')
        assert memory.cap('crisis') == 5
        world.day = '2026-12-23'
        assert memory.cap('crisis') is None

    def test_stall_after_loss(self, world):
        memory = world.open()
        memory.lost('crisis', 6)
        memory.lost('crisis', 6, 'stalled')
        world.day = '2026-12-23'
        assert memory.cap('crisis') == 5

    def test_losses(self, world):
        memory = world.open()
        memory.lost('dungeon:101', 4)
        assert memory.cap('dungeon:101', losses=2) is None
        memory.lost('dungeon:101', 4)
        assert memory.cap('dungeon:101', losses=2) == 3

    def test_won(self, world):
        memory = world.open()
        memory.lost('crisis', 6)
        memory.won('crisis', 5)
        assert memory.cap('crisis') == 5
        memory.won('crisis', 6)
        assert world.open().cap('crisis') is None
