"""Squad recommendation from the game's own data."""
from types import SimpleNamespace

from tasks.combat.keywords import CharacterKit
from tasks.tool import team
from tasks.tool.team import custom_squads
from tasks.tool.team_plan import (
    SQUAD_SIZE,
    average_level,
    plan_squads,
    profile_of,
    strongest_squad,
)

ROSTER = {
    '涂山小玉': 67, '末音': 70, '星临者': 67, '枫糖': 30, '忒拉拉': 30, '莉莉': 12, '兰香子': 8,
    '佩佩': 1, '米砂': 1, '夏儿': 1, '艾妮丝': 1, '西芙莉雅': 1, '米蒂': 1, '卡塔露': 1, '诺诺': 1,
}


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
    squads = plan_squads(ROSTER, 2)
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
