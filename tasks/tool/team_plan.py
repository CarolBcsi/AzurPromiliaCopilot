"""
编队推荐: squads built from the game's own data, so a new character added by a data update is placed
without any code change.

Every character is profiled from its CharacterKit (element, 定位, rarity) and the descriptions of its
星鸣技 / 星决技 / 星携技:
- the marks (印记) it makes ("获得1枚<img ...wind>") and the marks it spends ("消耗...<img ...wind>")
- whether it heals the team (治疗) and whether it raises the whole team (全队 ... 提高)

A squad is one damage dealer whose spent marks its two partners make, with a healer and a team buff when
the roster has them. Squads are scored on what the characters can become (rarity, synergy), not on their
current level; the level only decides which squad the automation fights with until the new ones are raised.
"""
from __future__ import annotations

import itertools
import re
from dataclasses import dataclass, field
from typing import Dict, Iterable, List, Optional, Sequence, Tuple

from tasks.combat.keywords import CharacterKit, CombatSkill

# 定位 (CharacterKit.position): 1 爆发, 2 破坏, 3 猛攻, 4 增幅, 5 赋予
DAMAGE_POSITIONS = (1, 3)
SUPPORT_POSITIONS = (2, 4, 5)
KIT_ROLES = ('skill', 'ultimate', 'exit', 'entry')
MARK_RE = re.compile(r'<img name="tex_icon_skilldesc_([a-z]+)"')
# Text right before a mark icon that says the character makes it or spends it
GAIN_WORDS = ('获得', '补充', '再次获得')
SPEND_WORDS = ('消耗',)
SQUAD_SIZE = 3


@dataclass
class Profile:
    name: str
    element: int
    position: int
    rarity: int
    makes: set = field(default_factory=set)
    spends: set = field(default_factory=set)
    heals: bool = False
    team_buff: bool = False
    level: int = 1

    @property
    def is_damage(self) -> bool:
        return self.position in DAMAGE_POSITIONS


def _descriptions(kit: CharacterKit) -> List[str]:
    texts = []
    for slot in kit.slots:
        if slot.role not in KIT_ROLES:
            continue
        skill = CombatSkill.find_or_none(slot.skill)
        if skill is not None and skill.descriptions:
            texts.append(skill.descriptions[0][1])
    return texts


def profile_of(kit: CharacterKit, level: int = 1) -> Profile:
    p = Profile(name=kit.cn, element=kit.element, position=kit.position, rarity=kit.rarity, level=level)
    for text in _descriptions(kit):
        for m in MARK_RE.finditer(text):
            # Back to the start of the clause: "消耗至多2枚<雷>与至多2枚<风>" spends both
            head = text[:m.start()]
            cut = max(head.rfind('。'), head.rfind('，'), head.rfind('；'))
            before = head[cut + 1:]
            if any(w in before for w in SPEND_WORDS):
                p.spends.add(m.group(1))
            elif any(w in before for w in GAIN_WORDS):
                p.makes.add(m.group(1))
        plain = re.sub(r'<[^>]+>', '', text)
        if '治疗' in plain:
            p.heals = True
        if re.search(r'(全队|友方全体)[^。]{0,12}(攻击力|伤害)[^。]{0,6}提高', plain):
            p.team_buff = True
    return p


def squad_score(squad: Sequence[Profile]) -> float:
    """
    What a squad can become: one damage dealer fed by its partners' marks, sustain and a team buff.
    """
    damage = [p for p in squad if p.is_damage]
    if not damage:
        return -100.0
    score = 0.0
    made = set().union(*(p.makes for p in squad))
    for dps in damage:
        fed = dps.spends & (made - dps.makes) if dps.spends else set()
        score += 4.0 * len(fed)
    # One damage dealer per squad: a second one only splits the marks and the team buffs
    score -= 8.0 * (len(damage) - 1)
    if any(p.heals for p in squad):
        score += 3.0
    # Team buffs stack: a dedicated 增幅 on top of a healer's buff still counts
    score += 2.0 * min(2, sum(1 for p in squad if p.team_buff))
    score += sum(p.rarity for p in squad) * 3.0
    return score


def best_squad(pool: Sequence[Profile]) -> Optional[Tuple[Profile, ...]]:
    best, best_score = None, None
    for combo in itertools.combinations(pool, SQUAD_SIZE):
        s = squad_score(combo)
        if best_score is None or s > best_score:
            best, best_score = combo, s
    return best


def plan_squads(roster: Dict[str, int], count: int = 2, exclude: Iterable[str] = ()) -> List[Tuple[str, ...]]:
    """
    Args:
        roster: owned character name -> level
        count: how many squads to build, each from the characters the earlier ones did not take
        exclude: names never placed (e.g. a character the player keeps out)

    Returns:
        Squads as name tuples, damage dealer first
    """
    excluded = set(exclude)
    pool = []
    for name, level in roster.items():
        if name in excluded:
            continue
        kit = CharacterKit.find_or_none(name)
        if kit is not None:
            pool.append(profile_of(kit, level))
    squads = []
    for _ in range(count):
        squad = best_squad(pool)
        if squad is None:
            break
        squad = sorted(squad, key=lambda p: (not p.is_damage, -p.rarity))
        squads.append(tuple(p.name for p in squad))
        pool = [p for p in pool if p.name not in squads[-1]]
    return squads


def strongest_squad(roster: Dict[str, int]) -> Tuple[str, ...]:
    """
    The three highest-level characters: what the automation fights with until the planned squads are raised.
    """
    ranked = sorted(roster.items(), key=lambda kv: -kv[1])
    return tuple(name for name, _ in ranked[:SQUAD_SIZE])


def combat_squad(roster: Dict[str, int], exclude: Iterable[str] = ()) -> Tuple[str, ...]:
    """
    The squad that fights the open-world challenges now: the three highest levels the roster has, the game's
    own reading of who is strong. Equal levels are settled by what the trio makes together (squad_score), a
    character the kit table does not know (the avatar) counts by its level alone.

    Returns:
        Names, damage dealers first, then by level
    """
    excluded = set(exclude)
    pool = [(name, level) for name, level in roster.items() if name not in excluded and level > 0]
    profiles = {}
    for name, level in pool:
        kit = CharacterKit.find_or_none(name)
        profiles[name] = profile_of(kit, level) if kit is not None else None

    def key(combo):
        known = [profiles[n] for n, _ in combo if profiles[n] is not None]
        return sum(level for _, level in combo), squad_score(known) if known else -100.0

    if len(pool) <= SQUAD_SIZE:
        best = tuple(pool)
    else:
        best = max(itertools.combinations(pool, SQUAD_SIZE), key=key)

    def order(item):
        p = profiles[item[0]]
        return p is None or not p.is_damage, -item[1], -(p.rarity if p is not None else 0), item[0]

    return tuple(name for name, _ in sorted(best, key=order))


def average_level(squad: Sequence[str], roster: Dict[str, int]) -> float:
    return sum(roster.get(n, 0) for n in squad) / max(len(squad), 1)
