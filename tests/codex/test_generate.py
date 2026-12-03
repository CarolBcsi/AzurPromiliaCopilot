import json
import os

from dev_tools import keyword_extract
from tests.keyword.test_keyword_extract import make_projection, zh


def species(ident, name, number, suffix='', special=0, show=True):
    return {'id': str(ident), 'name': zh(name), 'element': [2], 'rarity': 3, 'catchable': True, 'catch_hp': 0,
            'catch_modulus': 0, 'icon': '', 'habitat': [], 'labour': None, 'wild': {}, 'enemies': [],
            'iconography': number, 'iconography_show': show, 'iconography_suffix': suffix, 'special': special}


def egg(ident, name, text):
    return {'id': str(ident), 'name': zh(name), 'description': zh(text), 'rarity': 3, 'element': 4, 'icon': '',
            'pet': None, 'hatch_seconds': 18000, 'world_item': 0}


def test_gen_codex(tmp_path):
    folder = str(tmp_path / 'data')
    make_projection(folder)
    data = {
        'kibo_species': [species(500023, '苗鸡', 12), species(500297, '苗鸡', 12, 'A', 1),
                         species(500748, '糖啾啾', 11, 'A', 1), species(500024, '菜鸡', 13),
                         species(500609, '青华幼狐', 181), species(198003, '兰香子', None, show=False)],
        'kibo_eggs': [egg(20004001, '苗鸡蛋', '可以孵化出苗鸡的蛋'),
                      egg(50001201, '曦光之蛋', '可以孵化出青华幼狐、菜鸡的蛋。'),
                      egg(40003001, '闪耀的奇波蛋·火', '可以孵化出火属性奇波的蛋。似乎含有青华幼狐的气息。'),
                      egg(20101001, '普通的恩赞奇波蛋', '可以孵化出未知奇波的蛋。')],
        'shops': [{'id': '130100', 'name': zh('特殊兑换'), 'group': 13010}],
        'shop_goods': [
            {'id': '1301005', 'shop': 130100, 'name': zh('苗鸡蛋'), 'deleted': False, 'order': 5, 'limit': 2,
             'refresh_type': 5, 'refresh_param': '1',
             'item': [{'table': 'pet_egg', 'id': '20004001', 'amount': '1', 'type': 14}],
             'cost': [{'table': 'common_item', 'id': '502002', 'amount': '75', 'type': 3}]},
            {'id': '1301001', 'shop': 130100, 'name': zh('萨满的手札'), 'deleted': False, 'order': 1, 'limit': 1,
             'refresh_type': 1, 'refresh_param': None,
             'item': [{'table': 'other', 'id': '10001', 'amount': '1', 'type': 28}],
             'cost': [{'table': 'common_item', 'id': '502002', 'amount': '15', 'type': 3}]},
        ],
    }
    for name, rows in data.items():
        with open(os.path.join(folder, f'{name}.json'), 'w', encoding='utf-8') as f:
            json.dump(rows, f, ensure_ascii=False)
    generator = keyword_extract.Generator(keyword_extract.Data(folder))
    generator.gen_codex()
    files = generator.files

    entry = files['tasks/codex/keywords/entry.py']
    # in codex order: NO.11A, NO.12, NO.12A, NO.13, NO.181; a species not in the codex has no card
    assert [line for line in entry.splitlines() if line.startswith('# NO.')] == [
        '# NO.11A 糖啾啾', '# NO.12 苗鸡', '# NO.12A 苗鸡', '# NO.13 菜鸡', '# NO.181 青华幼狐']
    assert 'CodexEntry_198003' not in entry
    assert "suffix='A'" in entry and 'special=True' in entry and 'order=4' in entry

    hatch = files['tasks/codex/keywords/egg.py']
    # the plain 苗鸡, not its special variant
    assert 'species=(500023,),\n    sure=True' in hatch
    assert 'species=(500609, 500024),\n    sure=True' in hatch
    assert 'species=(500609,),\n    sure=False' in hatch
    assert 'species=(),\n    sure=False' in hatch

    # the eggs of 特殊兑换 are ShopGoods of shop 130100 like every other good of it
    assert 'tasks/codex/keywords/shop.py' not in files
    generator.gen_shop()
    goods = generator.files['tasks/shop/keywords/goods.py']
    assert 'ShopGoods_1301005' in goods and "item=('pet_egg', 20004001, 1)" in goods
    assert "cost=('common_item', 502002, 75)" in goods and "refresh=(5, '1')" in goods and 'limit=2' in goods
    assert ('common_item', 502002) in generator.items_used
