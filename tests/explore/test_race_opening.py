"""PL10039: the short last straight and a late final count."""
from types import SimpleNamespace

import pytest

from tasks.explore.minigames import race
from tasks.explore.minigames.data import minigame_spec
from tests.explore.test_minigame_race import MountReplay


@pytest.mark.parametrize('bad', [None, 'count', 'outside', 'wrong_course', 'jp', 'weak', 'global', 'plane'])
def test_last_short_straight_rechecks_only_the_original_course(monkeypatch, bad):
    course = race.Course.from_spec(minigame_spec(10039 if bad != 'wrong_course' else 20040))
    here = (-364.62, -356.13) if bad != 'outside' else (-365., -368.)
    fix = SimpleNamespace(plane=101000 if bad == 'plane' else 100000, local=bad != 'global',
                          similarity=.96, inlier=.3 if bad == 'weak' else .71)
    monkeypatch.setattr(race, 'game_lang', lambda: 'jp' if bad == 'jp' else 'cn')
    assert race._late_finish(course, here, 13 if bad == 'count' else 14, fix) is (bad is None)


@pytest.mark.parametrize('delay', [2.4, None])
def test_10039_wait_for_late_final_count_without_another_turn(monkeypatch, clock, delay):
    replay = MountReplay(clock, 10039, frame=.4, reject=15, always_miss=True)
    last = []

    def locate(*args, **kwargs):
        if replay.misses >= 2:
            if not last:
                last.append(clock.now)
            if delay is not None and clock.now - last[0] >= delay:
                replay.count = 15
        return SimpleNamespace(position=replay.pos, plane=100000, camera=3., local=True, similarity=.93, inlier=.8)

    replay.ui.minimap.update.side_effect = locate
    assert replay.run(monkeypatch) == (delay is not None)
    if delay:
        assert replay.misses == 2 and replay.count == 15
        assert 2.4 <= clock.now - last[0] <= 4.5
    else:
        # No late count: return for the final seed while retries remain, then stop
        assert replay.misses == 1 + race.SEED_RETRIES and replay.count == 14
    replay.ui._mg_claim_all_rewards.assert_not_called()
