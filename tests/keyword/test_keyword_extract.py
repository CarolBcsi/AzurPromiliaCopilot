import importlib
import json
import os

from PIL import Image

from dev_tools import keyword_extract

VERSIONS = {'static_package': '1', 'default_package': '2', 'raw_base_package': '2',
            'raw_nostreaming_package': '2', 'raw_streaming_package': '2'}


def zh(text):
    return {'zh-CN': text}


def ref(table, ident, amount):
    return {'type': 3 if table == 'common_item' else 10, 'table': table, 'id': str(ident),
            'ref': f'{table}:{ident}', 'amount': str(amount), 'extra': [], 'raw': ''}


def make_projection(folder):
    os.makedirs(os.path.join(folder, 'icons'))
    Image.new('RGBA', (252, 252), (200, 180, 90, 255)).save(os.path.join(folder, 'icons', 'abc.png'))
    data = {
        'manifest': {'kind': 'apc_projection', 'source_kind': 'local_client', 'client_version': '1.0.1',
                     'resource_versions': VERSIONS, 'locales': ['zh-CN']},
        'items': [
            {'key': 'common_item:310001', 'id': '310001', 'table': 'common_item', 'name': zh('普通金麦种子'),
             'quality': 1, 'type': 310, 'icon': 'UI/Icon/Item/seed.png'},
            {'key': 'common_item:400101', 'id': '400101', 'table': 'common_item', 'name': zh('普通金麦'),
             'quality': 1, 'type': 305, 'icon': ''},
            {'key': 'currency:3', 'id': '3', 'table': 'currency', 'name': zh('原初之流'), 'quality': 2, 'type': None,
             'icon': ''},
            {'key': 'common_item:999', 'id': '999', 'table': 'common_item', 'name': zh('未引用'), 'quality': 1,
             'type': 1, 'icon': ''},
        ],
        'icons': [{'icon': 'UI/Icon/Item/seed.png', 'status': 'exported', 'file': 'icons/abc.png',
                   'sha256': 'ab' * 32, 'width': 252, 'height': 252}],
        'daily_stages': [{'id': str(10100 + d), 'name': zh('银光闪闪'), 'family': '101', 'family_sort': 101,
                          'tab': '1', 'tab_name': zh('基础材料'), 'tab_sort': 30, 'difficulty': d,
                          'dungeon_id': '3580', 'recommended_level': 15, 'cost': [ref('currency', 3, 30)],
                          'unlock': '2004#1', 'reward_preview': [ref('currency', 3, 1)]} for d in (2, 1)],
        'crisis_stages': [{'id': '10201', 'name': zh('管管奇波，救救草药'), 'kind': 'regular', 'difficulty': 2,
                           'difficulty_unlock_level': 15, 'recommended_level': 30, 'dungeon_id': '3001', 'sort': 1,
                           'cost': [ref('currency', 3, 1)], 'reward_preview': [], 'unlock': ''}],
        'weekly_stages': [{'id': '101', 'name': zh('暗焰兽'), 'group': '1', 'difficulty': 1, 'recommended_level': 20,
                           'dungeon_id': '35750', 'sort': 101, 'cost': [ref('currency', 3, 40)], 'unlock': '',
                           'reward_preview': []}],
        'stamina': [{'key': 'currency:3', 'id': '3'}],
        'activity_quests': [{'id': '1', 'name': zh('每日登录'), 'tab': 'daily', 'target': 1, 'points': 20,
                             'jump': None, 'finish_condition': '12001#1'}],
        'battle_pass_tasks': [{'id': '1001101', 'name': zh('登录游戏'), 'tab': 'daily', 'target': 1,
                               'exp': [ref('currency', 50, 300)], 'jump': None, 'condition': '12001|1'}],
        'home_buildings': [{'id': '10000', 'name': zh('工作台'), 'group': '1000', 'group_name': zh('工作台'),
                            'type': 2, 'level': 1, 'production_tabs': ['301']}],
        'home_recipes': [{'id': '306001', 'name': zh('尘石砖'), 'output': [ref('common_item', 400101, 1)],
                          'materials': [ref('common_item', 310001, 3)], 'time_seconds': 3, 'tab': '301', 'type': 2}],
        'home_cooking': [{'id': '1051', 'name': zh('小份波波饼'),
                          'materials': [{'amount': '4', 'options': [{'id': '400101', 'quality': 1}]}],
                          'variants': [{'quality': 1, 'recipe': 'home_recipe:9102001',
                                        'output': [ref('common_item', 400101, 1)], 'time_seconds': 10}]}],
        'home_seeds': [{'id': '1', 'name': zh('金麦'), 'crop_id': '1', 'star': 1, 'seed_item': 'common_item:310001',
                        'harvest': [{'id': '400101', 'min': 4}], 'grow_seconds': 900, 'need_water': 60}],
        'home_foods': [],
        'home_orders': [{'id': '1101042', 'name': zh('浮音风铃委托'), 'level': 3, 'faction': 10,
                         'needs': [ref('common_item', 400101, 5)], 'reward': [ref('currency', 3, 1)]}],
    }
    for name, value in data.items():
        with open(os.path.join(folder, f'{name}.json'), 'w', encoding='utf-8') as f:
            json.dump(value, f, ensure_ascii=False)


def test_generation_idempotent(tmp_path):
    source = tmp_path / 'data'
    make_projection(str(source))
    files = keyword_extract.Generator(keyword_extract.Data(str(source))).generate()
    again = keyword_extract.Generator(keyword_extract.Data(str(source))).generate()
    assert files == again
    root = tmp_path / 'repo'
    assert keyword_extract.write(files, root=str(root))
    assert keyword_extract.write(again, root=str(root)) == []
    assert keyword_extract.write(again, root=str(root), check=True) == []

    dungeon = files['tasks/dungeon/keywords/dungeon.py']
    assert dungeon.startswith('from .classes import DailyDungeon, DailyStage\n')
    assert 'auto-generated' in dungeon and 'client 1.0.1, resources 1.2.2.2.2' in dungeon
    assert 'difficulties=(1, 2)' in dungeon and 'stamina=30' in dungeon
    # Only referenced items are generated, with their icon template
    item = files['tasks/item/keywords/item.py']
    assert 'Item_310001' in item and 'Item_999' not in item
    assert "icon_file='assets/item/icons/abababababababab.webp'" in item
    index = json.loads(files['assets/item/icons/index.json'])
    assert index['icons']['UI/Icon/Item/seed.png']['items'] == ['common_item:310001']
    with Image.open(root / 'assets/item/icons/abababababababab.webp') as image:
        assert image.size == (128, 128)
    # Generated code is valid python
    for path, content in files.items():
        if path.endswith('.py'):
            compile(content, path, 'exec')


def test_stale_icon_removed(tmp_path):
    root = tmp_path / 'repo'
    stale = root / 'assets/item/icons/0000000000000000.webp'
    stale.parent.mkdir(parents=True)
    stale.write_bytes(b'x')
    assert keyword_extract.write({}, root=str(root), check=True) == ['assets/item/icons/0000000000000000.webp']
    assert stale.exists()
    keyword_extract.write({}, root=str(root))
    assert not stale.exists()


def test_committed_keywords_load():
    dungeon = importlib.import_module('tasks.dungeon.keywords')
    item = importlib.import_module('tasks.item.keywords')
    silver = dungeon.DailyDungeon.find('银光闪闪')
    assert silver.stage(2).stamina == 30
    assert silver.tab_keyword.cn == '基础材料'
    for _, ident, _ in silver.reward_preview:
        assert item.Currency.instances.get(ident) or item.Item.instances.get(ident)
    crisis = importlib.import_module('tasks.crisis.keywords')
    herbs = crisis.CrisisStage.find('管管奇波，救救草药')
    assert item.resolve_item(herbs.cost[0]).cn == '晶钥石'
    home = importlib.import_module('tasks.home.keywords')
    seed = home.HomeSeed.find('普通金麦种子')
    assert seed.grow_seconds == 900 and seed.harvest == (400101, 4)
    icon = item.Item.find(seed.seed_item).icon_file
    assert icon and os.path.exists(os.path.join(keyword_extract.ROOT, icon))
