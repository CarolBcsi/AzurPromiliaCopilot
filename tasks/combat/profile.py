"""
The kit of a character as the fight by hand uses it, built from the game data of any playable character
(tasks/combat/keywords: CharacterKit, CombatSkill), never written for one team.

What the tables give:
- the skill: its cooldown and its charges (skillsub_logic), a follow-up by attack during it (星鸣技 text
  「施放过程中，再次按攻击键可派生追击」)
- the swap skill: entry or exit, its cooldown, a follow-up by attack after an entry (「施放星携技后普攻，可派生追击」)
- buffs for the team: a skill or an exit that gives the whole team something for N seconds (「全队获得…持续24秒」,
  「友方全体攻击力提高…持续24秒」): a support, fielded for a visit when its buff runs out
- the ultimate: its energy, and a state it gives the character (「与君结缘」 10 s), during which holding attack makes
  empowered attacks by itself (涂山小玉: 「保持长按攻击键可自动连续施放重击」, 「该效果下，重击变为强化重击」), or which
  stays with the team after a switch (「切换主控角色时，可以继承「意志」效果」)
- a hold of attack after the skill that derives a heavy attack (「星鸣技后长按攻击键，可派生特殊重击」)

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
# 施放星携技后普攻，可派生追击 (末音 before 12-17) / 施放星携技后按攻击键，可派生星鸣技追击 (since)
SWAP_FOLLOWUP = re.compile(r'星携技后[^。]{0,4}(?:普攻|按攻击键)[^。]{0,8}派生')
# 全队获得「辉映」效果：防御穿透提高10%，持续24秒 / 友方全体攻击力提高{0}，持续24秒
TEAM_BUFF = re.compile(r'(?:全队|友方全体)[^。]{0,40}?持续(\d+)秒')
# 星鸣技可充能2次
CHARGES = re.compile(r'可充能(\d+)次')
# 第四/五段普攻后长按攻击键，可派生重击
HOLD_HEAVY = re.compile(r'长按攻击键')
# 施放星决技后，自身立刻获得「与君结缘」效果
ULTIMATE_STATE = re.compile(r'施放星决技后[^。]{0,8}?获得「([^」]+)」')
# 保持长按攻击键可自动连续施放重击
HOLD_CONTINUOUS = re.compile(r'长按攻击键[^。]{0,4}自动连续')
# 在普攻最后一段、星鸣技后长按攻击键，可派生特殊重击
SKILL_HOLD = re.compile(r'星鸣技后长按攻击键[^。]{0,8}派生')
# CharacterKit.position of the characters that deal the damage: 爆发, 猛攻
DAMAGE_POSITIONS = (1, 3)


@dataclass(frozen=True)
class CharacterProfile:
    hero_id: int
    name: str
    # 'kit' from the data, 'generic' when the data tells nothing usable
    supported: str
    # Element ids of the character (Element: 1 火 2 风 3 地 4 木 5 冰 6 水 7 雷 8 光 9 暗, 0 无属性)
    element: int = 0
    sub_element: int = 0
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
    # A state the ultimate gives the character and its seconds, '' / 0 if none; if it stays with the team after a
    # switch; if holding attack makes its empowered attacks by itself during it
    ultimate_state: str = ''
    state_seconds: float = 0.
    state_inherited: bool = False
    state_hold: bool = False
    # Holding attack right after the skill derives a heavy attack
    skill_hold: bool = False

    # Seconds the ultimate raises the whole team (兰香子 全队伤害提高 24, 璐璐卡 24, 姬瑟贝露 15), 0 if it does not
    ultimate_team_buff: float = 0.
    # Position of the character (CharacterKit.position): 1 爆发, 2 破坏, 3 猛攻, 4 增幅, 5 赋予; 0 not known
    position: int = 0
    # Percent of the attack its whole normal chain deals at level 1, what it is worth on the field
    chain: float = 0.

    @property
    def is_support(self):
        """
        A character fielded for a visit: its skill or its exit gives the team a buff, or its ultimate does and its
        position is not a damage dealer's. Until 12-22 a buff of the ultimate did not count: 兰香子 held the field
        with a chain of 209 % while 源千代 (591 %) waited beside it
        """
        return (self.skill_team_buff > 0 or (self.swap == 'exit' and self.swap_team_buff > 0)
                or (self.ultimate_team_buff > 0 and self.position not in DAMAGE_POSITIONS))

    @property
    def team_buff(self):
        """Seconds the team keeps the buffs of its last visit"""
        return max(self.skill_team_buff, self.swap_team_buff, self.ultimate_team_buff)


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
    match = TEAM_BUFF.search(text)  # cn-only: the CN text of the data, not the screen
    return float(match.group(1)) if match else 0.


def _chain_percent(skill):
    """
    Returns:
        float: The first number of the normal attack at level 1, the damage of its whole chain in percent of the attack
    """
    if skill is None or not skill.levels:
        return 0.
    match = re.match(r'[\d.]+', str(skill.levels[0].value))
    return float(match.group()) if match else 0.


def _state(ultimate_text, texts):
    """
    Args:
        ultimate_text (str):
        texts (list[str]): Every text of the kit

    Returns:
        tuple[str, float, bool, bool]: The state the ultimate gives, its seconds, if a switch keeps it, if holding
            attack makes its empowered attacks by itself. ('', 0., False, False) if none
    """
    match = ULTIMATE_STATE.search(ultimate_text)
    if not match:
        return '', 0., False, False
    name = match.group(1)
    quoted = re.escape(f'「{name}」')
    seconds, inherited, hold = 0., False, False
    for text in texts:
        found = re.search(quoted + r'[^。]{0,20}?持续(\d+)秒', text)  # cn-only: data
        if found and not seconds:
            seconds = float(found.group(1))
        if re.search(r'继承' + quoted, text):  # cn-only: data
            inherited = True
        # 「与君结缘」... 该效果下，重击变为强化重击 ... 保持长按攻击键可自动连续施放重击
        if re.search(quoted, text) and '强化重击' in text and HOLD_CONTINUOUS.search(text):  # cn-only: data
            hold = True
    return name, seconds, inherited, hold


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
    ultimate_text = _text(ultimate)
    state, state_seconds, state_inherited, state_hold = _state(
        ultimate_text, [attack_text, skill_text, ultimate_text, swap_text])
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
        element=kit.element,
        sub_element=kit.sub_element,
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
        ultimate_team_buff=_buff_seconds(ultimate_text),
        position=kit.position,
        chain=_chain_percent(kit.skill('attack')),
        hold_heavy=bool(HOLD_HEAVY.search(attack_text)),
        ultimate_state=state,
        state_seconds=state_seconds,
        state_inherited=state_inherited,
        state_hold=state_hold,
        skill_hold=bool(SKILL_HOLD.search(attack_text) or SKILL_HOLD.search(skill_text)),
    )
    return profile
