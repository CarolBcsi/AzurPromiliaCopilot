"""Squad recommendation from the game's own data."""
import itertools
from types import SimpleNamespace

from module.config.config_file import ConfigFile
from tasks.combat.keywords import CharacterKit
from tasks.tool import team
from tasks.tool.team import custom_squads
from tasks.tool.team_plan import (
    SQUAD_SIZE,
    _team_buffs,
    average_level,
    later_squads,
    plan_squads,
    profile_of,
    squad_score,
    strongest_squad,
)

ROSTER = {
    '涂山小玉': 67, '末音': 70, '星临者': 67, '枫糖': 30, '忒拉拉': 30, '莉莉': 12, '兰香子': 8,
    '佩佩': 1, '米砂': 1, '夏儿': 1, '艾妮丝': 1, '西芙莉雅': 1, '米蒂': 1, '卡塔露': 1, '诺诺': 1,
}

# Teams two guides recommend, damage dealer first (read 2026-12-22): appmedia.jp/azurpromilia/80600566,
# sosyage-meister.com/azurpromilia-genchiyo-party
GUIDE_TEAMS = (
    ('涂山小玉', '星临者', '枫糖'), ('涂山小玉', '星临者', '米砂'), ('涂山小玉', '枫糖', '米砂'),
    ('红宝石', '星临者', '姬瑟贝露'), ('红宝石', '星临者', '法兰塔'), ('红宝石', '星临者', '米蒂'),
    ('末音', '米蒂', '姬瑟贝露'), ('末音', '米蒂', '米砂'), ('夏儿', '阿比', '璐璐卡'),
    ('忒拉拉', '寒悠悠', '米砂'), ('忒拉拉', '星临者', '米砂'),
    ('西芙莉雅', '星临者', '米砂'), ('西芙莉雅', '莉莉', '米砂'),
    ('源千代', '兰香子', '姬瑟贝露'), ('源千代', '璐璐卡', '阿比'), ('源千代', '诺诺', '兰香子'),
    ('源千代', '兰香子', '璐璐卡'), ('源千代', '星临者', '姬瑟贝露'), ('源千代', '星临者', '艾妮丝'),
)


def _profile(name):
    return profile_of(CharacterKit.find_or_none(name))


def test_profile_reads_marks_and_roles_from_the_skill_text():
    mi_sha = _profile('米砂')
    assert {'wind', 'wood'} <= mi_sha.makes
    assert mi_sha.heals and mi_sha.team_buff
    # A damage dealer spends marks of its partners, and every damage dealer here spends at least one
    mo_yin = _profile('末音')
    assert {'thunder', 'wind'} <= mo_yin.spends
    assert 'light' in _profile('涂山小玉').spends and 'wind' in _profile('涂山小玉').spends
    assert _profile('兰香子').team_buff


def test_plan_gives_each_squad_one_damage_dealer_with_a_partner_that_feeds_it():
    # The plan for later; the one for now may prefer a raised partner over a Lv.1 one that makes the marks
    squads = plan_squads(ROSTER, 2, now=False)
    assert len(squads) == 2 and all(len(s) == SQUAD_SIZE for s in squads)
    assert not set(squads[0]) & set(squads[1])
    for squad in squads:
        profiles = [_profile(n) for n in squad]
        damage = [p for p in profiles if p.is_damage]
        assert len(damage) == 1
        made = set().union(*(p.makes for p in profiles if p is not damage[0]))
        assert damage[0].spends & made, f'{squad}: nothing feeds {damage[0].name}'
    # The two main damage dealers are split across the squads
    assert {squads[0][0], squads[1][0]} == {'涂山小玉', '末音'}


def test_plan_skips_characters_that_are_not_owned_or_excluded():
    squads = plan_squads({'涂山小玉': 60, '米砂': 5, '枫糖': 30}, 2, exclude=['枫糖'])
    assert squads == [('涂山小玉', '米砂')] or all('枫糖' not in s for s in squads)
    assert plan_squads({}, 2) == []


def test_new_characters_from_a_data_update_need_no_code_change():
    # Only names the kit table knows are placed: an unknown name in the roster is ignored, not an error
    squads = plan_squads({**ROSTER, '未实装角色': 99}, 2)
    assert all('未实装角色' not in s for s in squads)


def test_strongest_squad_is_the_highest_levels_and_average_level_reads_the_roster():
    top = strongest_squad(ROSTER)
    assert top == ('末音', '涂山小玉', '星临者')
    assert average_level(top, ROSTER) > average_level(plan_squads(ROSTER, 2)[1], ROSTER)


def test_custom_lineups_and_the_plan_share_no_character():
    line = ('涂山小玉', '米砂', '枫糖')
    squads = custom_squads([[], line, []], ROSTER, 3)
    assert squads[1] == line and len(squads) == 3
    names = [n for squad in squads for n in squad]
    assert len(names) == len(set(names)) == 3 * SQUAD_SIZE


def test_a_lineup_that_cannot_be_used_is_planned_and_said_so(monkeypatch):
    said = []
    monkeypatch.setattr(team, 'logger', SimpleNamespace(warning=said.append))
    for line in (['涂山小玉', '米砂', '没有的人'], ['涂山小玉', '米砂'], ['米砂', '米砂', '枫糖']):
        assert custom_squads([line], ROSTER, 1) == plan_squads(ROSTER, 1)
    assert len(said) == 3 and '没有的人' in said[0]


def test_a_lineup_in_japanese():
    assert custom_squads([['塗山小玉', '末音', 'メイプル']], ROSTER, 1) == [('涂山小玉', '末音', '枫糖')]


def test_guide_teams_rank_high_among_all_partners_of_their_dealer():
    # The weights were chosen on these teams: this holds the level reached (10.7 of 105), it proves nothing new
    supports = [p for p in {k.cn: profile_of(k) for k in CharacterKit.instances.values()}.values() if not p.is_damage]
    pairs = list(itertools.combinations(supports, 2))
    ranks = []
    for team_names in GUIDE_TEAMS:
        dealer, *partners = [_profile(n) for n in team_names]
        own = squad_score((dealer, *partners))
        ranks.append(1 + sum(squad_score((dealer, *pair)) > own + 1e-9 for pair in pairs))
    assert sum(ranks) / len(ranks) < 13
    assert max(ranks) <= len(pairs) // 3


def test_partners_are_chosen_by_what_the_dealer_can_use():
    yuan, tushan = _profile('源千代'), _profile('涂山小玉')
    assert not yuan.overload and tushan.overload
    # crit and the damage on a broken enemy are for a direct dealer, 超限强度 is not
    assert ('crit', ()) in _profile('璐璐卡').buffs and ('finish', ()) in _profile('诺诺').buffs
    assert ('overload', ()) in _profile('寒悠悠').buffs
    assert _profile('星临者').copies
    assert _profile('夏儿').holds == {'water', 'light'}


def test_team_buffs_read_their_elements():
    assert _team_buffs('使全队风属性伤害和木属性伤害提高15%，持续24秒') == {('dmg', (2, 4)): 1.0}
    # a buff on the character itself is none for the team
    assert _team_buffs('施放星决技后，自身雷属性伤害提高20%') == {}


def test_the_raised_dealers_lead_the_squads():
    raised = {**ROSTER, '源千代': 80, '涂山小玉': 70, '末音': 70}
    assert {s[0] for s in plan_squads(raised, 3)} == {'源千代', '涂山小玉', '末音'}


# The owner's kind of roster: three carries raised, their marks' makers not
RAISED = {'兰香子': 80, '源千代': 80, '星临者': 80, '涂山小玉': 70, '末音': 70, '莉莉': 70, '枫糖': 34, '忒拉拉': 31,
          '佩佩': 1, '米砂': 1, '夏儿': 1, '米蒂': 1, '艾妮丝': 1, '诺诺': 1}


def test_the_squads_are_strong_at_the_present_levels():
    squads = plan_squads(RAISED, 2)
    assert [set(s) for s in squads] == [{'源千代', '兰香子', '星临者'}, {'涂山小玉', '莉莉', '枫糖'}]
    # 末音 with 米蒂 is the better pair by its marks, not while 米蒂 is Lv.1
    kept = plan_squads(RAISED, 2, exclude=['源千代'])
    assert {'末音', '兰香子', '星临者'} in [set(s) for s in kept]
    assert all(RAISED[n] > 1 for s in squads + kept for n in s)


def test_the_plan_for_now_splits_the_raised_damage_dealers():
    squads = plan_squads(ROSTER, 2)
    assert [s[0] for s in squads] == ['末音', '涂山小玉']
    assert not set(squads[0]) & set(squads[1])
    # no Lv.1 character while raised ones are left
    assert all(ROSTER[n] > 1 for s in squads for n in s)


def test_a_better_squad_for_later_names_who_to_raise():
    planned = plan_squads(RAISED, 2)
    assert later_squads(RAISED, planned, 2) == [(('末音', '星临者', '米蒂'), ('米蒂',))]
    # nobody is behind: the plan for now is the plan for later
    even = dict.fromkeys(RAISED, 80)
    assert later_squads(even, plan_squads(even, 2), 2) == []
    assert later_squads({}, [], 2) == []


def test_the_planner_reads_who_to_raise(tmp_path, monkeypatch):
    file = ConfigFile('test', 'team', folder=str(tmp_path))
    monkeypatch.setattr(team, 'team_file', lambda name: file)
    assert team.later_members('test') == []
    file.save({'later': [{'names': ['末音', '星临者', '米蒂'], 'raise': ['米蒂']},
                         {'names': ['源千代', '兰香子', '艾妮丝'], 'raise': ['艾妮丝', '米蒂']}]})
    assert team.later_members('test') == ['米蒂', '艾妮丝']


def test_the_strongest_squad_fights_by_default():
    from module.config.config import Config
    assert Config('template', task='TeamSet').TeamSet.ActiveSquad == 'squad1'
