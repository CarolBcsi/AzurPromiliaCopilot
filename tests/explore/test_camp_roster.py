"""CN 守卫金质宝箱: which camps are guarded by monsters that fight and which by wild kibo."""
from collections import Counter
from dataclasses import replace

import pytest

from tasks.explore.minigames import camp_roster as roster
from tasks.explore.minigames import camps
from tasks.explore.minigames.camp_roster import GUARDS, KIBO, KIBO_CHASER, WANDERERS, camp_roster
from tasks.explore.minigames.data import MinigameObject, minigame_spec, minigame_specs
from tasks.kibo.keywords import source
from tasks.kibo.keywords.classes import KiboSource

SPECIES = {kibo.id: kibo for kibo in vars(source).values() if isinstance(kibo, KiboSource)}
CAMPS = minigame_specs(types=[12])
# Representative groups with and without chase behaviour.
EXAMPLES = (10168, 10311, 20281, 20283, 20286, 20288, 20289, 20290, 20291, 20297, 20298, 20307, 20313, 20315, 20316)


@pytest.fixture(autouse=True)
def cn(monkeypatch):
    monkeypatch.setattr(roster, 'game_lang', lambda: 'cn')


def test_every_shipped_camp_has_a_roster_bound_to_its_layout():
    found = [camp_roster(spec) for spec in CAMPS]
    assert len(CAMPS) == 58 and all(found)
    assert Counter(camp.kind for camp in found) == {GUARDS: 26, WANDERERS: 8, KIBO: 23, KIBO_CHASER: 1}
    for spec, camp in zip(CAMPS, found):
        guard, = spec.objects_by_spawner(99010, 99016)
        assert (camp.id, camp.group) == (spec.id, guard.expand_id)
        assert camp.catchable == bool(camp.species) and camp.fights == (camp.kind != KIBO)


def test_kibo_camps_name_catchable_species_of_the_shipped_keywords_and_monster_camps_none():
    for spec in CAMPS:
        camp = camp_roster(spec)
        listed = {kibo.id for kibo in SPECIES.values() if any(fight[4] == camp.group for fight in kibo.fights)}
        if camp.catchable:
            assert camp.species and all(SPECIES[kibo].catchable for kibo in camp.species)
            # The keywords list a group's species only where the group is also a world enemy object.
            assert listed <= set(camp.species)
            assert set(camp.plateless) <= set(camp.species)
        else:
            assert not camp.species and not camp.plateless and not listed


def test_only_the_bat_group_has_a_chasing_member_among_the_field_examples():
    kinds = {camp: camp_roster(minigame_spec(camp)).kind for camp in EXAMPLES}
    assert kinds.pop(20286) == KIBO_CHASER
    assert set(kinds.values()) == {KIBO} and len(kinds) == 14
    # No special kibo spawns in the two wander-only groups of 新芽山谷. It can in the other thirteen.
    assert [camp for camp in EXAMPLES if not camp_roster(minigame_spec(camp)).special] == [10168, 10311]
    assert '炎灼角羊' in {SPECIES[kibo].cn for kibo in camp_roster(minigame_spec(10311)).species}
    assert '柔风鹰' in {SPECIES[kibo].cn for kibo in camp_roster(minigame_spec(10168)).species}
    assert {SPECIES[kibo].cn for kibo in camp_roster(minigame_spec(20307)).species} == {'棕木鹿'}


@pytest.mark.parametrize('change', ['plane', 'group', 'spawner', 'second_guard', 'no_chest', 'type', 'scored', 'jp'])
def test_any_other_layout_or_client_has_no_roster(monkeypatch, change):
    spec = minigame_spec(10311)
    guard, = spec.objects_by_spawner(99010, 99016)
    others = tuple(obj for obj in spec.objects if obj is not guard)
    if change == 'plane':
        spec = replace(spec, plane=101000)
    elif change == 'group':
        spec = replace(spec, objects=others + (replace(guard, expand_id=1772),))
    elif change == 'spawner':
        spec = replace(spec, objects=others + (replace(guard, spawner=99016),))
    elif change == 'second_guard':
        spec = replace(spec, objects=spec.objects + (MinigameObject(9, 99010, 4., 4., 0., 9507),))
    elif change == 'no_chest':
        spec = replace(spec, objects=(guard,))
    elif change == 'type':
        spec = replace(spec, type=3)
    elif change == 'scored':
        spec = replace(spec, scores=(1, 2, 3))
    else:
        monkeypatch.setattr(roster, 'game_lang', lambda: 'jp')
    assert camp_roster(spec) is None
    assert camp_roster(replace(minigame_spec(10311), id=99999)) is None and camp_roster(None) is None


@pytest.mark.parametrize('pl', [10168, 10311, 20281, 20290, 20307, 20316])
def test_unrelated_battle_is_not_a_camp_encounter(monkeypatch, pl):
    from unittest.mock import Mock

    monkeypatch.setattr(camps, 'game_lang', lambda: 'cn')
    spec = minigame_spec(pl)
    ui = Mock()
    assert camps._camp_fight(ui, spec, camps._guards(spec)[0], 24.) == 'avoid'
    ui.field_fight.assert_not_called()


def test_extra_or_displaced_chest_does_not_authorise_a_fight(monkeypatch):
    from unittest.mock import Mock

    monkeypatch.setattr(camps, 'game_lang', lambda: 'cn')
    spec = minigame_spec(20300)
    chest, = spec.objects_by_spawner(50030)
    for extra in (chest, replace(chest, dx=chest.dx+1)):
        changed = replace(spec, objects=spec.objects + (extra,) if extra == chest else
                          tuple(o if o != chest else extra for o in spec.objects))
        assert camp_roster(changed) is None
        ui = Mock()
        assert camps._camp_fight(ui, changed, camps._guards(changed)[0], 20.) == 'avoid'
        ui.field_fight.assert_not_called()
