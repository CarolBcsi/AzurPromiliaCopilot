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
        # The homestead economy
        'home_production_buildings': [{'id': '10000', 'production_group': 1, 'queues': 4, 'job': 4001,
                                       'labor_types': [2, 10], 'pet_sizes': [1, 2]}],
        'home_building_limits': [{'id': '1', 'group': 1000, 'home_level': 1, 'add': 1},
                                 {'id': '2', 'group': 1000, 'home_level': 15, 'add': 1}],
        'home_levels': [{'level': level, 'id': str(level), 'exp': 100, 'worker_max': 4, 'dispatch_worker_max': 0,
                         'pasture_worker_max': 12, 'table_food_max': 900, 'reward': [ref('currency', 3, 1)],
                         'building_caps': {'1000': 1 if level < 15 else 2}} for level in (1, 15)],
        'home_labor_types': [{'id': '5', 'name': zh('耕作'), 'effects': ['SeedRecycle', 'SeedHarvest'],
                              'parameter': 0}],
        'home_labor_jobs': [{'id': '2001', 'name': zh('林果园'), 'labor_type': 3,
                             'satiety': {'seconds': 576, 'amount': 1}}],
        'home_labor_efficiency': [{'id': '100', 'score': 100, 'effects': {
            'TimeReduct': 9000, 'SeedRecycle': 2000, 'SeedHarvest': 2000, 'WaterTimeReduct': 2000,
            'AccessoryTimeReduct': 8000, 'GatherTimeReduct': 3182, 'EggTimeReduct': 7222,
            'PastureTimeReduct': 3182}}],
        'home_talents': [{'id': '10020310', 'name': zh('浇水先锋'), 'group': 100203, 'level': 1, 'labor_type': 6,
                          'job': 1002, 'buffs': [1023], 'buff_params': '300'}],
        'home_sell_prices': [{'id': '1', 'item': 'common_item:400101', 'price': 28}],
        'shops': [{'id': '200001', 'name': zh('栗栗花商店-种子商店'), 'group': 20000}],
        'shop_goods': [{'id': '2010102', 'shop': 200001, 'name': zh('金麦种子*10'), 'deleted': False, 'order': 2,
                        'item': [ref('common_item', 310001, 10)], 'cost': [ref('currency', 3, 10)], 'limit': 25,
                        'refresh_type': 4, 'refresh_param': '040000', 'player_level': 5}],
        'home_technologies': [{'id': '1002401', 'name': zh('精炼工艺'), 'level': 1, 'type': 10024, 'point': 1,
                               'player_level': 35, 'home_level': None, 'new_products': [], 'buffs': [2022],
                               'buff_params': '1000#1'}],
        'home_forging': [{'id': '4', 'name': zh('苍雷之卫'), 'materials': [ref('currency', 3, 400)],
                          'material_choices': {'10113': [ref('common_item', 400101, 24)]}, 'time': 1,
                          'queue_limit': 1, 'satiety_cost': 20, 'condition': '13112#30104#1', 'dungeon': 30104,
                          'difficulty': 4, 'drop': 660004}],
        'home_ranch_drops': [{'id': '10001', 'item': 'common_item:400101', 'min': 3, 'max': 3, 'rate': 10000,
                              'drop_time': 1800, 'species': [500023]}],
    }
    data.update(world_projection(folder))
    for name, value in data.items():
        with open(os.path.join(folder, f'{name}.json'), 'w', encoding='utf-8') as f:
            json.dump(value, f, ensure_ascii=False)


def world_projection(folder):
    """Minimal open-world datasets: one plane with a region, a zone, a place, a teleport and a boss"""
    os.makedirs(os.path.join(folder, 'map_textures'))
    Image.new('RGBA', (40, 40), (90, 180, 250, 255)).save(os.path.join(folder, 'map_textures', 'csd.webp'),
                                                          lossless=True)
    icon = 'UI/Icon/MapNode/tex_icon_mapnode_csd.png'
    square = [[-300, -600], [-100, -600], [-100, -400], [-300, -400]]
    landing = {'id': 10050, 'scene': 100, 'plane': 100000, 'position': [-220.018, 137.31, -611.864]}
    return {
        'map_textures': [{'asset_path': 'Assets/Arts/' + icon, 'kind': 'icon', 'status': 'exported',
                          'file': 'map_textures/csd.webp', 'sha256': 'cd' * 32, 'width': 40, 'height': 40}],
        'world_planes': [{'id': '100000', 'name': zh('新芽山谷'), 'scene': 100, 'scene_name': zh('新芽山谷'),
                          'parent': None, 'texture': 'UI/Texture/MiniMap/tex_miniMap_100000.png',
                          'tiles': {'rows': 8, 'cols': 8, 'cell': 1024}, 'texture_size': [8192, 8192],
                          'map_size': [8192.0, 8192.0], 'map_offset': [11.0, -44.0], 'scene_size': [2100.0, 2100.0],
                          'rotation': 0.0, 'north_angle': 0, 'border': None, 'enter_scale': 0.5},
                         {'id': '6400001', 'name': {}, 'scene': 6400, 'scene_name': {}, 'parent': None,
                          'texture': 'UI/Texture/MiniMap/tex_miniMap_6400001.png', 'tiles': None,
                          'texture_size': None, 'map_size': [2048, 2048], 'map_offset': [0, 0],
                          'scene_size': [100, 100], 'rotation': 0.0, 'north_angle': 0, 'border': None,
                          'enter_scale': 1.0}],
        'world_regions': [
            {'id': '100004', 'name': zh('狼嚎平原'), 'kind': 'region', 'city': False, 'plane': 100000,
             'parent': 100000, 'exp': 1865, 'polygon': square, 'label': None},
            {'id': '100013', 'name': zh('1-2'), 'kind': 'zone', 'city': False, 'plane': 100000, 'parent': 100004,
             'exp': 0, 'polygon': [[-300, -600], [-200, -600], [-200, -500]], 'label': None},
            {'id': '100055', 'name': zh('猎影丘陵'), 'kind': 'place', 'city': False, 'plane': 100000,
             'parent': 100004, 'exp': 0, 'polygon': square, 'label': 10063},
            {'id': '101010', 'name': {}, 'kind': 'other', 'city': False, 'plane': 101000, 'parent': None, 'exp': 0,
             'polygon': square, 'label': None}],
        'world_labels': [{'id': '10063', 'name': zh('猎影丘陵'), 'plane': 100000,
                          'position': [-74.875, 119.172, -510.392], 'place': 100055, 'region': 100004}],
        'world_markers': [
            {'id': '1000001', 'name': zh('狼嚎平原·星脉节点'), 'type': 2, 'plane': 100000, 'region': 100004,
             'position': [-227.322, 137.31, -602.819], 'landing': landing, 'unlock': None, 'icon': icon,
             'fog_mask': 'UI/MapMask/Sdf/tex_map_sdf_001_a1__ig.png', 'object': 200128},
            {'id': '1004003', 'name': zh('新芽山谷'), 'type': 16, 'plane': 100000, 'region': 100004,
             'position': [-126.6, 200, -1036.4], 'landing': None, 'unlock': None, 'icon': None, 'fog_mask': None,
             'object': 200029}],
        'world_marker_types': [{'id': '2', 'name': zh('星脉节点'), 'filter_icon': None, 'filter_show': True,
                                'dynamic': False, 'zoom': [10, 100]}],
        'world_objects': [{'scene': 100, 'plane': 100000,
                           'columns': ['id', 'category', 'spawner', 'x', 'z', 'y', 'area', 'region', 'items', 'pet',
                                       'egg', 'group', 'marker', 'appear', 'reborn'],
                           'rows': [[200128, 'star_node', 26004, -227.322, -602.819, 137.31, 100004, 100004, [], None,
                                     None, None, 1000001, None, None],
                                    [300001, 'enemy_fixed', 99010, -260.04, -560.0, 100.0, 100013, 100004, [], None,
                                     None, 3282, None, None, '6|600']]}],
        'world_bosses': [{'id': '1001002', 'name': zh('铁鬃霸主'), 'kind': 'boss', 'plane': 100000, 'region': 100004,
                          'zone': 100013, 'position': [-154.11, 103.613, -326.54],
                          'landing': {'position': [-161.681, 107.156, -367.974]}, 'enemy_group': 102,
                          'enemies': [400062], 'enemy': 400062, 'pet': 0, 'element': [7, 3], 'appear': '2007#106013',
                          'unlock': None, 'reborn': '6|60', 'icon': None,
                          'first_chest': {'id': 101, 'reward_display': [ref('currency', 3, 1)]}}],
        'gather_items': [{'id': '1001', 'name': zh('红果'), 'category': 1, 'category_name': zh('浆果'),
                          'item': 'common_item:400101', 'spawners': [11000], 'placed': {'100': 75}}],
        'collection_buildings': [{'id': '1', 'name': zh('伐木场'), 'collection_type': 1, 'plane': 100000,
                                  'region': 100004, 'position': [-222.25, 138.346, -629.21], 'object': 900377,
                                  'object_found': True, 'levels': [{'id': 1110101}], 'marker': 1002001,
                                  'icon': icon}],
        'kibo_species': [{'id': '500001', 'name': zh('迅狼'), 'element': [2], 'rarity': 3, 'catchable': True,
                          'catch_hp': 10000, 'catch_modulus': 15000, 'icon': '',
                          'habitat': [{'id': 10063, 'found': True, 'plane': 100000, 'position': [-74.875, -510.392],
                                       'place': 100055, 'region': 100004}],
                          'labour': {'types': [{'type': 3, 'name': zh('伐木'), 'score': [20, 35]}], 'size': 1},
                          'wild': {'100': 36}, 'enemies': [300032]}],
        'kibo_eggs': [{'id': '20004001', 'name': zh('苗鸡蛋'), 'rarity': 2, 'element': 4, 'icon': '', 'pet': None,
                       'hatch_seconds': 18000, 'world_item': 551100}],
    }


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
    # The homestead economy: level-dependent caps, the shop goods, the efficiency table
    level = files['tasks/home/keywords/level.py']
    assert 'caps=((1000, 1),)' in level and 'caps=((1000, 2),)' in level
    assert "refresh=(4, '040000')" in files['tasks/home/keywords/shop.py']
    assert 'time_reduct=9000' in files['tasks/home/keywords/labor.py']
    assert 'limits=((1, 1), (15, 1))' in files['tasks/home/keywords/building.py']
    # Generated code is valid python
    for path, content in files.items():
        if path.endswith('.py'):
            compile(content, path, 'exec')
    # Open world: planes without a decoded texture are skipped, gates lead to the plane named after them
    plane = files['tasks/map/keywords/plane.py']
    assert 'MapPlane_100000' in plane and 'MapPlane_6400001' not in plane
    assert 'texture_size=(8192, 8192)' in plane and 'tiles=(8, 8, 1024)' in plane
    teleport = files['tasks/map/keywords/teleport.py']
    assert "kind='star_node'" in teleport and 'landing=(-220.018, -611.864)' in teleport
    assert "kind='gate'" in teleport and 'arrival_plane_id=100000' in teleport
    assert "icon_file='assets/map/icons/cdcdcdcdcdcdcdcd.webp'" in teleport
    assert 'MapZone_100013' in files['tasks/map/keywords/region.py']
    assert 'MapRegion_101010' not in files['tasks/map/keywords/region.py']
    objects = json.loads(files['assets/map/100000/objects.json'])
    assert objects['columns'] == ['x', 'z', 'y', 'id', 'spawner', 'region', 'ref']
    assert objects['objects']['enemy_fixed'] == [[-260, -560, 100, 300001, 99010, 100004, 3282]]
    assert objects['objects']['star_node'][0][-1] == 1000001
    assert 'first_chest_reward=((' in files['tasks/world/keywords/boss.py']
    # Gather items register their item, so the icon template comes along
    assert 'Item_400101' in files['tasks/item/keywords/item.py']
    species = files['tasks/kibo/keywords/species.py']
    assert 'Habitat(point=10063, plane=100000' in species and 'KiboWork(labour=3, score=(20, 35))' in species
    users = json.loads(files['assets/map/icons/index.json'])['icons']['UI/Icon/MapNode/tex_icon_mapnode_csd.png']
    assert users['used_by'] == ['Teleport_1000001', 'MapMarkerType_2', 'CollectionBuilding_1']


def make_tables(root):
    """Decoded world_interact of the data repo, CN and JP beside it"""
    columns = [{'name': 'id', 'text': False}, {'name': 'desc', 'text': True}, {'name': 'icon', 'text': False},
               {'name': 'interactAction', 'text': False}]
    rows = [(1, 'a', 'UI/Icon/Interact/tex_dungeon_btn_duihua.png', 1), (23, 'b', 'chest.png', 63),
            (24, 'b', 'chest.png', 64), (26, 'c', '', 10003), (34, 'd', 'duel.png', 70), (38, 'd', 'duel.png', 70),
            (1011, 'e', 'shop.png', 7)]
    texts = {'zh-CN': {'a': '对话', 'b': '开启宝箱', 'c': '', 'd': '奇波对决·{0}', 'e': '特殊兑换'},
             'ja-JP': {'a': '話しかける', 'b': '宝箱を開ける', 'd': 'キボファイト・{0}', 'e': '特殊交換'}}
    for region, lang in (('CN', 'zh-CN'), ('JP', 'ja-JP')):
        folder = root / region / 'tables'
        folder.mkdir(parents=True)
        table = {'columns': columns, 'rows': [dict(id=i, desc=d, icon=c, interactAction=a) for i, d, c, a in rows],
                 'texts': {lang: texts[lang]}}
        (folder / 'world_interact.json').write_text(json.dumps(table, ensure_ascii=False), encoding='utf-8')
    (root / 'CN' / 'version.json').write_text(json.dumps({'client_version': '1.0.1', 'resource_versions': {
        k: '3' for k in ('static_package', 'default_package', 'raw_base_package', 'raw_nostreaming_package',
                         'raw_streaming_package')}}), encoding='utf-8')
    return str(root / 'CN' / 'tables')


def test_interactions(tmp_path):
    source = tmp_path / 'data'
    make_projection(str(source))
    tables = make_tables(tmp_path)
    files = keyword_extract.Generator(keyword_extract.Data(str(source)), keyword_extract.Tables(tables)).generate()
    interact = files['tasks/map/keywords/interact.py']
    assert 'tables of client 1.0.1, resources 3.3.3.3.3' in interact
    # One keyword per text, the ids that show it; rows without a text are left out
    assert "Interaction_23 = Interaction(\n    id=23,\n    name='Interaction_23',\n    cn='开启宝箱'" in interact
    assert 'ids=(23, 24)' in interact and 'Interaction_24' not in interact and 'Interaction_26' not in interact
    assert "jp='キボファイト・{0}'" in interact and 'ids=(34, 38)' in interact
    assert 'from .interact import *' in files['tasks/map/keywords/__init__.py']
    # The CLI finds the tables beside the projection
    assert keyword_extract.main(['--data', str(source), '--check']) in (0, 1)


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
