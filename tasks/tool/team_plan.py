"""
编队推荐: squads built from the game's own data, so a new character added by a data update is placed
without any code change.

Every character is profiled from its CharacterKit (element, 定位, rarity) and the descriptions of its
星鸣技 / 星决技 / 星携技:
- the marks (印记) it makes ("获得1枚<img ...wind>") and the marks it spends ("消耗...<img ...wind>")
- the marks it only wants to have ("拥有2枚{water}水印记 ... 提高") and whether it repeats the last mark of the team
  (the avatar), which feeds any damage dealer
- whether it heals the team (治疗), and what it raises for the whole team: attack, damage of all or of some
  elements, crit, 超限强度, or the damage a broken enemy takes (趁胜追击 of a 破坏 character)

A squad is one damage dealer whose spent marks its two partners make, with a healer and the buffs it can use:
超限强度 is nothing to a dealer without 超限 hits, those do not crit, and 趁胜追击 does not raise them. The weights
were set on 19 teams of two guides (tests/tool/test_team_plan.py).

Two plans come out of it (plan_squads): the squads that are strong now, where everything a character gives counts by
its level against the highest one of the roster, and the squads for later, scored on what the characters can become
(rarity, synergy; of the levels only the damage dealer's). The first is what 编队 gets, the second names who to raise.
"""
from __future__ import annotations

import itertools
import re
from dataclasses import dataclass, field
from functools import lru_cache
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
COPY_TEXT = '再次获得1枚全队上次获得的印记'
ELEMENTS = '火风地木冰水雷光暗'
SQUAD_SIZE = 3
# A character from this share of the highest level of the roster on needs no raising before it joins a squad
RAISED = 0.8

# The score of a squad: a mark the dealer spends, by how many of it a partner makes with one round of its skills
FEED = 4.0
FEED_FULL = 3
# A mark it only wants to have, and a partner that repeats the last mark
HOLD = 2.0
COPY = 4.0
# A team buff of a usual size, and the 趁胜追击 of a 破坏 partner for a direct dealer / for one with 超限 hits
BUFF = 2.0
USUAL_BUFF = 15.0
FINISH_DIRECT, FINISH_OVERLOAD = 3.0, 1.0
HEAL = 2.5
RARITY = 1.0
# Which dealer: its rarity again, and the levels the player gave it (this much at Lv.100). What its partners do for it
# is measured against the best partners the game has for it, marks and buffs of two dealers cannot be compared
DEALER_RARITY = 3.0
DEALER_LEVEL = 6.0
# The plan for now: what a dealer at level 0 would lose against one at the highest level of the roster
DEALER_READY = 20.0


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
    # Share of what it can do that it does now: 1 in the plan for later, its level against the highest one now
    ready: float = 1.0
    # Mark -> how many of it one round of its skills makes
    gains: Dict[str, int] = field(default_factory=dict)
    # Marks it wants to have without spending them
    holds: set = field(default_factory=set)
    copies: bool = False
    # Its damage has 超限 hits
    overload: bool = False
    # (atk dmg crit pen overload finish, elements it is limited to) -> size against a usual one
    buffs: Dict[tuple, float] = field(default_factory=dict)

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


def _top_texts(kit: CharacterKit) -> List[str]:
    """The skills at their highest level, plain, each mark as {name} and the values filled in"""
    texts = []
    for slot in kit.slots:
        if slot.role not in KIT_ROLES + ('attack',):
            continue
        skill = CombatSkill.find_or_none(slot.skill)
        if skill is None or not skill.descriptions:
            continue
        level, text = skill.descriptions[-1]
        text = re.sub(r'<[^>]+>', '', re.sub(r'<img name="tex_icon_skilldesc_([a-z]+)"[^>]*>', r'{\1}', text))
        values = next((lv.value for lv in reversed(skill.levels) if lv.value and lv.level >= level), '')
        for i, value in enumerate(values.split('|')):
            text = text.replace('{' + str(i) + '}', value)
        texts.append(text)
    return texts


def _team_buffs(text: str) -> Dict[tuple, float]:
    """
    What a skill text raises for the whole team or on the enemy.

    >>> _team_buffs('施放星决技后，全队伤害提高30%，持续24秒。')
    {('dmg', ()): 2.0}
    """
    out: Dict[tuple, float] = {}
    team = False
    for clause in re.split(r'[。；\n，：]', text):
        if re.search('全队|友方全体|主控角色', clause):
            team = True
        elif '自身' in clause or not clause.strip():
            team = False
        if '提高' not in clause or '额外' in clause or '重击伤害' in clause:
            continue
        elements = ()
        if '非超限伤害' in clause:
            stat = 'finish'
        elif re.search('敌方受到的?伤害', clause):
            stat = 'dmg'
        elif not team:
            continue
        elif '超限强度' in clause:
            stat = 'overload'
        elif '暴击率' in clause:
            stat = 'crit'
        elif '攻击力' in clause:
            stat = 'atk'
        elif '防御穿透' in clause:
            stat = 'pen'
        elif '伤害' in clause:
            stat = 'dmg'
            elements = tuple(sorted(ELEMENTS.index(c) + 1 for c in re.findall(f'([{ELEMENTS}])属性伤害', clause)))
        else:
            continue
        number = re.search(r'提高(\d+(?:\.\d+)?)%', clause)
        size = min(max(float(number.group(1)) / USUAL_BUFF, 0.4), 2.0) if number else 1.0
        out[stat, elements] = max(out.get((stat, elements), 0.0), size)
    return out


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
    for text in _top_texts(kit):
        for count, mark in re.findall(r'获得(\d+)枚\{([a-z]+)\}', text):
            p.gains[mark] = p.gains.get(mark, 0) + int(count)
        for clause in re.findall(r'拥有[^，。]*', text):
            p.holds.update(re.findall(r'\d枚(?:及以上)?\{([a-z]+)\}', clause))
        for key, size in _team_buffs(text).items():
            p.buffs[key] = max(p.buffs.get(key, 0.0), size)
        p.copies |= COPY_TEXT in text
        p.overload |= '超限伤害' in text
    p.holds -= p.spends
    return p


def _readiest(partners: Iterable[Profile]) -> float:
    """What counts once in a squad comes from the partner that is raised most, 0 for none"""
    return max((p.ready for p in partners), default=0.0)


def buff_score(partners: Sequence[Profile], dps: Profile) -> float:
    """What the team buffs of the partners are worth to a damage dealer"""
    score = 0.0
    for partner in partners:
        for (stat, elements), size in partner.buffs.items():
            if stat == ('crit' if dps.overload else 'overload') or stat == 'finish':
                continue
            if not elements or dps.element in elements:
                score += BUFF * size * partner.ready
    # The enemy is broken once, a second 破坏 partner adds nothing here
    finish = _readiest(p for p in partners if any(stat == 'finish' for stat, _ in p.buffs))
    return score + finish * (FINISH_OVERLOAD if dps.overload else FINISH_DIRECT)


def partner_score(dps: Profile, partners: Sequence[Profile]) -> float:
    """What the partners do for a damage dealer, and for the squad: marks, buffs, healing, rarity"""
    score = 0.0
    for mark in dps.spends:
        # gains leaves out what a text does not count ("获得{wind}"): still one
        made = sum((p.gains.get(mark, 0) or mark in p.makes) * p.ready for p in partners)
        score += FEED * min(made / FEED_FULL, 1.5)
    score += HOLD * sum(_readiest(p for p in partners if mark in p.makes) for mark in dps.holds)
    if dps.spends or dps.makes:
        score += COPY * _readiest(p for p in partners if p.copies)
    score += HEAL * _readiest(p for p in partners if p.heals)
    return score + buff_score(partners, dps) + sum(p.rarity * p.ready for p in partners) * RARITY


@lru_cache(maxsize=None)
def _best_partner_score(name: str) -> float:
    """partner_score() of the best two partners of all characters"""
    dps = profile_of(CharacterKit.find(name))
    pool = [profile_of(kit) for kit in CharacterKit.instances.values()]
    pool = [p for p in pool if not p.is_damage]
    return max(partner_score(dps, pair) for pair in itertools.combinations(pool, SQUAD_SIZE - 1)
               if pair[0].name != pair[1].name)


def squad_score(squad: Sequence[Profile]) -> float:
    """
    What a squad can become: one damage dealer with the partners that feed and buff it.
    """
    damage = [p for p in squad if p.is_damage]
    if not damage:
        return -100.0
    score = max(partner_score(dps, [p for p in squad if p is not dps]) - _best_partner_score(dps.name)
                + DEALER_RARITY * dps.rarity + DEALER_LEVEL * dps.level / 100 - DEALER_READY * (1 - dps.ready)
                for dps in damage)
    # One damage dealer per squad: a second one only splits the marks and the team buffs
    return score - 8.0 * (len(damage) - 1)


def best_squad(pool: Sequence[Profile]) -> Optional[Tuple[Profile, ...]]:
    best, best_score = None, None
    for combo in itertools.combinations(pool, SQUAD_SIZE):
        s = squad_score(combo)
        if best_score is None or s > best_score:
            best, best_score = combo, s
    return best


def plan_squads(roster: Dict[str, int], count: int = 2, exclude: Iterable[str] = (),
                now: bool = True) -> List[Tuple[str, ...]]:
    """
    Args:
        roster: owned character name -> level
        count: how many squads to build, each from the characters the earlier ones did not take
        exclude: names never placed (e.g. a character the player keeps out)
        now: strong at the present levels; False for the squads worth raising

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
    if now and pool:
        top = max(p.level for p in pool)
        for p in pool:
            p.ready = p.level / top if top > 0 else 1.0
    squads = []
    for _ in range(count):
        squad = best_squad(pool)
        if squad is None:
            break
        squad = sorted(squad, key=lambda p: (not p.is_damage, -p.rarity))
        squads.append(tuple(p.name for p in squad))
        pool = [p for p in pool if p.name not in squads[-1]]
    return squads


def later_squads(roster: Dict[str, int], planned: Sequence[Sequence[str]], count: int = 2,
                 exclude: Iterable[str] = ()) -> List[Tuple[Tuple[str, ...], Tuple[str, ...]]]:
    """
    Squads that would be better than the planned ones once their members are raised.

    Returns:
        (squad, its members below RAISED of the highest level) of each squad that is not planned already and has such
        members
    """
    top = max(roster.values(), default=0)
    known = {frozenset(squad) for squad in planned}
    found = []
    for squad in plan_squads(roster, count, exclude=exclude, now=False):
        low = tuple(n for n in squad if roster.get(n, 0) < RAISED * top)
        if low and frozenset(squad) not in known:
            found.append((squad, low))
    return found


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
