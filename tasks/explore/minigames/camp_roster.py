"""T12 groups by species and pursuit behaviour in the shipped challenge tables, the same on CN and JP."""
from dataclasses import dataclass

from tasks.explore.minigames.data import minigame_spec

# Monsters that chase the player: the fight starts by itself.
GUARDS = 'guards'
# Monsters with the wander-only tree. These monster encounters have also begun on approach.
WANDERERS = 'wanderers'
# Catchable kibo of which none chases. A nearby battle cannot be attributed to this group.
KIBO = 'kibo'
# Catchable kibo with a chasing member: PL20286, the only camp of kibo that entered a fight.
KIBO_CHASER = 'kibo_chaser'

# (challenge id, plane, spawner of the guard object, world_enemy_group id), all 58 T12 camps of
# assets/map/minigames.json as shipped with client 1.0.1.
_CAMPS = (
    (10142, 100000, 99010, 9501), (10168, 100000, 99010, 9509), (10184, 100000, 99010, 1772),
    (10185, 100000, 99010, 9503), (10195, 100000, 99010, 9500), (10196, 100000, 99010, 1772),
    (10230, 100000, 99010, 1760), (10231, 100000, 99010, 9506), (10232, 100000, 99010, 9505),
    (10233, 100000, 99010, 1760), (10234, 100000, 99010, 1772), (10235, 100000, 99010, 1772),
    (10236, 100000, 99010, 1760), (10254, 100000, 99010, 3282), (10255, 100000, 99010, 3282),
    (10257, 100000, 99010, 3281), (10259, 100000, 99010, 3282), (10261, 100000, 99010, 3331),
    (10266, 100000, 99010, 3321), (10307, 100000, 99010, 5225), (10308, 100000, 99010, 1760),
    (10309, 100000, 99010, 9502), (10310, 100000, 99010, 1772), (10311, 100000, 99010, 9507),
    (10313, 100000, 99010, 3341), (10314, 100000, 99010, 3331), (20058, 101000, 99010, 1772),
    (20060, 101000, 99010, 3321), (20062, 101000, 99010, 3331), (20063, 101000, 99010, 3331),
    (20066, 101000, 99010, 1760), (20281, 101000, 99010, 6101), (20282, 101000, 99010, 3281),
    (20283, 101000, 99010, 6317), (20284, 101000, 99010, 3282), (20285, 101000, 99010, 9510),
    (20286, 101000, 99010, 6418), (20287, 101000, 99010, 1772), (20288, 101000, 99010, 6254),
    (20289, 101000, 99010, 6107), (20290, 101000, 99010, 5240), (20291, 101000, 99010, 6122),
    (20293, 101000, 99010, 9510), (20294, 101000, 99010, 3281), (20297, 101000, 99010, 6103),
    (20298, 101000, 99016, 6103), (20300, 101000, 99010, 9511), (20301, 101000, 99010, 9510),
    (20302, 101000, 99016, 6405), (20303, 101000, 99010, 3331), (20307, 101000, 99010, 5321),
    (20310, 101000, 99010, 9511), (20312, 101000, 99010, 9511), (20313, 101000, 99010, 6103),
    (20314, 101000, 99010, 9511), (20315, 101000, 99010, 3643), (20316, 101000, 99010, 6341),
    (20323, 101000, 99010, 6405),
)
# world_enemy_group id: (kibo species of its members, a member chases, all members only wander, a
# special kibo can spawn in it). Taken once from the CN tables of the same client: enemy.petId,
# the chase subtree 102#10001 in world_ai, the wander-only tree, and groupType, where 1 means
# that no special kibo spawns. A group is either all monsters or all kibo. The JP tables (1.0.0,
# resources 3538220) have the same rows (12-26): the 30 groups, their enemies, world_ai and
# world_obj_property, and every row of world_spawner and common_challenge.
_GROUPS = {
    1760: ((), True, False, True),
    1772: ((), True, False, True),
    3281: ((), True, False, True),
    3282: ((), True, False, True),
    3321: ((), False, True, True),
    3331: ((), False, True, True),
    3341: ((), False, True, True),
    3643: ((500399, 500600), False, False, True),
    5225: ((500084,), False, False, True),
    5240: ((500365, 500366), False, False, True),
    5321: ((500207,), False, False, True),
    6101: ((500357,), False, False, True),
    6103: ((500357, 500358), False, False, True),
    6107: ((500467, 500468), False, False, True),
    6122: ((500605,), False, False, True),
    6254: ((500186, 500187), False, False, True),
    6317: ((500516, 500517), False, False, True),
    6341: ((500129, 500130), False, False, True),
    6405: ((500117,), False, False, True),
    6418: ((500180, 500181), True, False, True),
    9500: ((500133, 500134), False, True, False),
    9501: ((500023, 500024), False, True, False),
    9502: ((500115, 500116), False, True, False),
    9503: ((500120,), False, True, False),
    9505: ((500369, 500370), False, True, False),
    9506: ((500067, 500068), False, True, False),
    9507: ((500038, 500039), False, True, False),
    9509: ((500064, 500065), False, True, False),
    9510: ((), True, False, False),
    9511: ((), True, False, False),
}
# world_enemy_group id: members, where not 3 (enemyList of the same tables).
_MEMBERS = {3282: 1, 5225: 2, 6122: 2}
_BY_ID = {row[0]: row for row in _CAMPS}


@dataclass(frozen=True)
class CampRoster:
    id: int
    group: int
    # GUARDS, WANDERERS, KIBO or KIBO_CHASER
    kind: str
    # Species ids of the guards, as in tasks/kibo/keywords/source.py. Empty for monsters.
    species: tuple
    # A special kibo (异色, 星彩, 珍迹) can spawn among these guards.
    special: bool
    # Species whose name plate carries no card icon, which the plate check cannot see.
    plateless: tuple
    # Guards the group puts out at once
    members: int = 3

    @property
    def fights(self):
        """Whether a confirmed encounter could be from this camp. Does not select a target."""
        return self.kind in (GUARDS, WANDERERS, KIBO_CHASER)

    @property
    def catchable(self):
        """The guards are wild kibo. Whether catching them unseals the chest has not been seen."""
        return self.kind in (KIBO, KIBO_CHASER)

    @property
    def passive(self):
        """
        Wild kibo that never start a fight: world_obj_property 2019 / 2020 of every member (IsAggressive 0,
        alertStateType 0, no alert gain) and no chase subtree. The camp stays sealed until they are taken out of it.
        """
        return self.kind == KIBO


def camp_roster(spec):
    """
    Args:
        spec (MinigameSpec): A T12 challenge

    Returns:
        CampRoster | None: None for another challenge type, or wherever the shipped layout is not the one this table
            was made for: one chest, one guard object, the same plane, spawner and group
    """
    row = _BY_ID.get(getattr(spec, 'id', None))
    if row is None or spec.type != 12 or spec.is_three_star:
        return None
    if spec != minigame_spec(spec.id):
        return None
    _, plane, spawner, group = row
    guards = spec.objects_by_spawner(99010, 99016)
    if (spec.plane != plane or len(guards) != 1 or len(spec.objects_by_spawner(50030)) != 1
            or guards[0].spawner != spawner or guards[0].expand_id != group):
        return None
    species, chaser, wander, special = _GROUPS[group]
    if species:
        kind = KIBO_CHASER if chaser else KIBO
    elif chaser:
        kind = GUARDS
    elif wander:
        kind = WANDERERS
    else:
        return None
    from tasks.kibo.farm import PLATELESS_SPECIES

    return CampRoster(spec.id, group, kind, species, special,
                      tuple(kibo for kibo in species if kibo in PLATELESS_SPECIES), _MEMBERS.get(group, 3))
