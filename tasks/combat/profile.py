"""
The kit of a character as the fight by hand uses it, built from the game data of any playable character
(tasks/combat/keywords: CharacterKit, CombatSkill), never written for one team.

What the tables give:
- the skill: its cooldown and its charges (skillsub_logic), a follow-up by attack during it (星鸣技 text
  「施放过程中，再次按攻击键可派生追击」)
- the swap skill: entry or exit, its cooldown, a follow-up by attack after an entry (「施放星携技后普攻，可派生追击」)
- buffs for the team: a skill or an exit that gives the whole team something for N seconds (「全队获得…持续24秒」,
  「友方全体攻击力提高…持续24秒」): a support, fielded for a visit when its buff runs out
- the ultimate: its energy

A character whose kit is not in the data, or whose texts tell nothing, gets the generic rotation (supported 'generic').

    profile = character_profile(109001)
    profile.skill_followup      # True: attack during her skill
"""
import re
from dataclasses import dataclass
from functools import lru_cache

from alasio.logger import logger

from tasks.combat.keywords import CharacterKit

# 施放过程中，再次按攻击键可派生追击
SKILL_FOLLOWUP = re.compile(r'施放过程中[^。]{0,8}按攻击键[^。]{0,6}派生')
# 施放星携技后普攻，可派生追击
SWAP_FOLLOWUP = re.compile(r'星携技后[^。]{0,4}普攻[^。]{0,6}派生')
# 全队获得「辉映」效果：防御穿透提高10%，持续24秒 / 友方全体攻击力提高{0}，持续24秒
TEAM_BUFF = re.compile(r'(?:全队|友方全体)[^。]{0,40}?持续(\d+)秒')
# 星鸣技可充能2次
CHARGES = re.compile(r'可充能(\d+)次')
# 第四/五段普攻后长按攻击键，可派生重击
HOLD_HEAVY = re.compile(r'长按攻击键')


@dataclass(frozen=True)
class CharacterProfile:
    hero_id: int
    name: str
    # 'kit' from the data, 'generic' when the data tells nothing usable
    supported: str
    skill: int = 0
    skill_cd: float = 0.
    skill_charges: int = 1
    # Attack during the skill derives a follow-up
    skill_followup: bool = False
    ultimate: int = 0
    ultimate_sp: int = 0
    # 'entry' or 'exit', the swap skill triggers when the character comes in or goes out
    swap: str = ''
    swap_cd: float = 0.
    # Attack right after the entry skill derives a follow-up
    swap_followup: bool = False
    # Seconds of a buff for the whole team from the skill and from the swap skill, 0 if none
    skill_team_buff: float = 0.
    swap_team_buff: float = 0.
    # Holding attack derives heavy attacks
    hold_heavy: bool = False

    @property
    def is_support(self):
        """A character fielded for a visit: its skill or its exit gives the team a buff"""
        return self.skill_team_buff > 0 or (self.swap == 'exit' and self.swap_team_buff > 0)


def _text(skill):
    """
    Args:
        skill (CombatSkill | None):

    Returns:
        str: The description of the skill at level 1, or the nearest level that has one; '' if none
    """
    if skill is None:
        return ''
    return skill.description(1) or ''


def _buff_seconds(text):
    match = TEAM_BUFF.search(text)
    return float(match.group(1)) if match else 0.


@lru_cache(maxsize=None)
def character_profile(hero_id):
    """
    Args:
        hero_id (int): Id of the hero (CharacterKit)

    Returns:
        CharacterProfile:
    """
    try:
        kit = CharacterKit.find(hero_id)
    except Exception:
        logger.warning(f'No kit in the data for hero {hero_id}, generic rotation')
        return CharacterProfile(hero_id=hero_id, name=str(hero_id), supported='generic')
    skill = kit.skill('skill')
    ultimate = kit.skill('ultimate')
    swap = kit.swap_skill
    skill_text = _text(skill)
    swap_text = _text(swap)
    attack_text = _text(kit.skill('attack'))
    if skill is None and ultimate is None:
        logger.warning(f'{kit.cn}: no skill nor ultimate in the data, generic rotation')
        return CharacterProfile(hero_id=hero_id, name=kit.cn, supported='generic')
    charges = 1
    if skill is not None and skill.cool_down_count and skill.cool_down_count > 1:
        charges = skill.cool_down_count
    else:
        match = CHARGES.search(skill_text)
        if match:
            charges = int(match.group(1))
    profile = CharacterProfile(
        hero_id=hero_id,
        name=kit.cn,
        supported='kit',
        skill=skill.id if skill else 0,
        skill_cd=(skill.cool_down / 1000.) if skill else 0.,
        skill_charges=charges,
        skill_followup=bool(SKILL_FOLLOWUP.search(skill_text)),
        ultimate=ultimate.id if ultimate else 0,
        ultimate_sp=ultimate.sp_cost if ultimate else 0,
        swap=kit.swap,
        swap_cd=(swap.cool_down / 1000.) if swap else 0.,
        swap_followup=kit.swap == 'entry' and bool(SWAP_FOLLOWUP.search(swap_text)),
        skill_team_buff=_buff_seconds(skill_text),
        swap_team_buff=_buff_seconds(swap_text),
        hold_heavy=bool(HOLD_HEAVY.search(attack_text)),
    )
    return profile
