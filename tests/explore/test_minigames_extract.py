"""CN 3325092, default_package, checked by playable_<id>.asset path and bundle CRC.

playable   asset    bundle   CRC         m_Name
10173      254149   214563   1198655927  playable_10173
10179      254153   214567    417258282  playable_10173
20267      254521   214935   3929023481  playable_20266
20268      254522   214936   4289867400  playable_20266
"""
import json
from collections import Counter

import pytest

from dev_tools.minigames_extract import _index_playables, _merge_monobehaviour, extract
from tasks.explore.minigames.data import minigame_spec, minigame_specs, solve_t13_monument_square

ITEM = 'Assets/ResourcesAssets/Config/World/Playable/Item/'


def test_distinct_paths_take_priority_over_duplicated_object_names():
    a = {'m_Name': 'playable_20266', 'path': ITEM + 'playable_20267.asset'}
    b = {'m_Name': 'playable_20266'}
    rows = {'20266': a, ITEM + 'playable_20268.asset': b, '12055': {}}
    assert _index_playables(rows) == {20267: a, 20268: b, 12055: {}}
    with pytest.raises(ValueError, match='Duplicate.*20267'):
        _index_playables({**rows, '20267': {}})
    with pytest.raises(ValueError, match='Invalid playable asset path'):
        _index_playables({'20267': {'path': 'Other/playable_20267.asset'}})
    with pytest.raises(ValueError, match='Conflicting playable asset paths'):
        _index_playables({ITEM + 'playable_20268.asset': a})


def test_legacy_numeric_key_cannot_graft_10179_onto_10173():
    static = {'id': 10173, 'objects': [[1, 6021480, 3.94, 2.75, .38, 0], [5, 6021500, -.311, 7.037, -.169, 0]]}
    wrong = {'str': 'other', 'objects': [[1, 6021480, 0., 0., 0., 'box'], [5, 6021500, 2.648, -5.425, -.549, 'za']]}
    with pytest.raises(ValueError, match='10173.*asset path'):
        _merge_monobehaviour(static, wrong)
    assert 'str_param' not in static


def test_partial_path_import_preserves_other_rich_boards(tmp_path):
    def write(name, rows):
        (tmp_path / f'{name}.json').write_text(json.dumps({'rows': rows}), encoding='utf-8')

    ids = (10173, 10179)
    write('playable', [{'id': pid, 'type': 13, 'statusReward': '6001502'} for pid in ids])
    write('playable_type', [{'id': 13}])
    write('world_spawner', [{'id': 6040000, 'objectType': 101}])
    write('playable_object', [])
    write('world_area', [{'id': 100005}])
    write('worldmap_100', [
        {'id': pid, 'spawnerId': 6040000, 'expandId': pid, 'worldAreaIds': '100005', 'position': '1|2|3'}
        for pid in ids
    ])
    write('worldmap_101', [])
    original = [16, 50030, 8.04, 6.15, -.038, 0, 'chest']
    existing = tmp_path / 'minigames.json'
    prior = {'planes': {'100000': [{'id': 10173, 'objects': [original]}]},
             'music': {'1': []}, 'child_playables': {'2': {}}}
    existing.write_text(json.dumps(prior), encoding='utf-8')
    rich = {'playables': {ITEM + 'playable_10179.asset': {
        'm_Name': 'playable_10173', 'objects': [[16, 50030, 3.15, -16.63, -.485, 'chest']],
    }}}
    result = extract(tmp_path, rich_data=rich, existing_path=existing)
    old, new = result['planes']['100000']
    assert old['id'] == 10173 and old['objects'] == [original]
    assert new['id'] == 10179 and new['objects'] == [[16, 50030, 3.15, -16.63, -.485, 0, 'chest']]
    assert result['music'] == prior['music']
    assert result['child_playables'] == prior['child_playables']


def test_monument_alias_retains_its_own_geometry_and_chest():
    old = minigame_spec(10173)
    new = minigame_spec(10179)
    assert len(old.objects) == len(new.objects) == 16
    assert old.object_world_pos(old.objects_by_tag('chest')[0]) == (-496.882, 346.877, 103.827)
    assert new.object_world_pos(new.objects_by_tag('chest')[0]) == (129.04, 574.79, 205.415)
    assert new.object_world_pos(new.objects_by_tag('box')[0]) == new.pos
    assert new.parsed_params()['BoxMoveSpeed'] == '5'
    assert [o.idx for o in new.objects_by_tag('za')] == [5, 9, 15]
    plan = solve_t13_monument_square(new)
    assert plan[-1]['to_pos'] == new.object_world_pos(new.objects_by_tag('des')[0]) == (124.439, 580.636, 205.351)


def test_mole_aliases_keep_independent_entry_points_and_rewards():
    assert all(len(s.objects_by_spawner(6040761)) == 1 for s in minigame_specs(types=[24]))
    for pid, gold in ((20267, (444.36, 1011.87, 253.195)), (20268, (345.5, 305.514, 202.392))):
        spec = minigame_spec(pid)
        assert spec.parsed_params() == {'challengeTime': '70', 'tier1': '6', 'tier2': '8', 'tier3': '10'}
        assert Counter(o.tag for o in spec.objects) == {
            'entry': 1, 'fake': 1, 'mole': 2, 'hole': 5, 'chest_0': 1, 'chest_1': 1, 'chest_2': 1,
        }
        chest, = spec.objects_by_spawner(50030)
        assert chest.tag == 'chest_2' and spec.object_world_pos(chest) == gold
