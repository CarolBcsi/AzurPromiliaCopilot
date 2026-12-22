"""
Which gear a character is to wear: a whole set and a weapon of its own element.

The basis is the game's own table (accessory_recommend, GearAdvice): five pieces per character from 星识等级 15, 30
and 45 on. One correction the community guides agree on (hohzuki, GameKee, read 2026-12-22): the two sets that buff
the team belong to a kind of damage. 行旅磨锋 raises the elemental damage of the team, 陷阵勇志 its 超限 damage, so a
supporter the table gives one of the two wears the one its squad's damage dealer profits from.
Whether the effect of two such sets in one squad adds up is not said in their texts, and not tested: the table itself
gives both supporters of a squad the same set.
"""
from dataclasses import dataclass, field

from tasks.combat.keywords import CharacterKit
from tasks.grow.keywords import Gear, GearAdvice, GearSet

WEAPON = 1
# 行旅磨锋: a damage dealer that hits directly; 陷阵勇志: one that lives on 超限
SET_DIRECT = 11
SET_OVERLOAD = 12


@dataclass
class GearPlan:
    """The pieces a character is to wear"""
    # Slot 1 .. 5 -> Gear
    pieces: dict = field(default_factory=dict)
    # GearSet id of the slots 2 .. 5, 0 if they are of none
    set: int = 0
    # 'game' the table as it is, 'carry' its set changed for the damage dealer of the squad
    source: str = 'game'

    def missing(self, gear):
        """
        Args:
            gear (iterable[GearState]): What the character wears

        Returns:
            list[Gear]: Pieces of the plan it does not wear, by slot
        """
        worn = {piece.slot: piece.gear for piece in gear}
        return [piece for slot, piece in sorted(self.pieces.items()) if worn.get(slot) != piece.id]

    def text(self):
        gear_set = GearSet.instances.get(self.set)
        weapon = self.pieces.get(WEAPON)
        return ' + '.join(k.cn for k in (weapon, gear_set) if k is not None)


def advised_set(pieces):
    """
    Returns:
        int: GearSet id all the pieces beside the weapon share, 0 if they are of several or of none
    """
    sets = {piece.set for slot, piece in pieces.items() if slot != WEAPON}
    return sets.pop() if len(sets) == 1 else 0


def set_pieces(gear_set, element, player_level):
    """
    The pieces the game picks when it recommends a set: their main stats come in one version per element, so a
    character of the same element is looked for first, then one without an element (the avatar).

    Returns:
        dict[int, Gear]: Slot 2 .. 5 -> piece, {} if the set is recommended to nobody at this 星识等级
    """
    found = {}
    for kit in sorted(CharacterKit.instances.values(), key=lambda k: k.id):
        advice = GearAdvice.of(kit.id, player_level)
        if advice is None:
            continue
        pieces = {slot: Gear.find(ident) for slot, ident in enumerate(advice.gear, start=1)}
        if advised_set(pieces) == gear_set:
            found.setdefault(int(kit.element or 0), pieces)
    pieces = found.get(element) or found.get(0) or next(iter(found.values()), {})
    return {slot: piece for slot, piece in pieces.items() if slot != WEAPON}


def gear_plan(name, squad, player_level):
    """
    Args:
        name (str): CharacterKit cn, AVATAR for the avatar
        squad (iterable[str]): Names of its squad, itself included
        player_level (int): 星识等级

    Returns:
        GearPlan | None: None if the game recommends nothing yet
    """
    from tasks.tool.team_guide import make_squad
    kit = CharacterKit.find_or_none(name)
    advice = GearAdvice.of(kit.id, player_level) if kit is not None else None
    if advice is None:
        return None
    plan = GearPlan(pieces={slot: Gear.find(ident) for slot, ident in enumerate(advice.gear, start=1)})
    plan.set = advised_set(plan.pieces)
    carry = make_squad(squad).main
    if carry is None or carry.name == kit.cn or plan.set not in (SET_DIRECT, SET_OVERLOAD):
        return plan
    wanted = SET_OVERLOAD if carry.overload else SET_DIRECT
    if wanted == plan.set:
        return plan
    pieces = set_pieces(wanted, int(kit.element or 0), player_level)
    if pieces:
        plan.pieces.update(pieces)
        plan.set = wanted
        plan.source = 'carry'
    return plan


def gear_stage(missing, sources):
    """
    The stage of 武备获取 to run: the one whose pool holds the most of the missing pieces, counted once per character
    that misses it.

    Args:
        missing (list[Gear]): Pieces missing, all planned characters together
        sources (list[Source]): Stages at the difficulty they are fought

    Returns:
        Source | None: None if no stage gives any of them
    """
    wanted = [(sum(piece.id in source.gear for piece in missing), source) for source in sources if source.gear]
    count, source = max(wanted, key=lambda w: w[0], default=(0, None))
    return source if count else None
