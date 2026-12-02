"""
Trails of the map textures: the line detector, thinning, vectorisation and the parts kept, on drawn images;
the generated networks against the gathering nodes.
"""
import math

import cv2
import numpy as np

from dev_tools.route_extract import (TRAIL_PX_M, build_roads, extract_trails, segment_distance, skeleton_chains,
                                     thinning, trail_mask, trail_new_parts)
from tasks.map.route.roads import load_roads
from tasks.map.route.target import GATHER_CATEGORIES, select_targets
from tasks.map.route.walk import LAND, ROAD, WalkGrid, load_walk

GRASS = (59, 102, 48)
TRAIL = (181, 176, 119)


def canvas(size=400):
    return np.full((size, size, 3), GRASS, dtype=np.uint8)


def test_mask_lines_not_areas():
    image = canvas()
    cv2.line(image, (20, 200), (380, 200), TRAIL, 5)
    # A dirt plaza of the same colour is an area, not a trail
    cv2.rectangle(image, (100, 20), (200, 120), TRAIL, -1)
    # A whiter outline (tree crowns) is not tan
    cv2.line(image, (20, 300), (380, 300), (235, 240, 225), 3)
    mask = trail_mask(image)
    assert mask[200, 50:350].all() and not mask[150:170].any()
    assert not mask[60:80, 140:160].any() and not mask[300].any()


def test_thinning_and_chains():
    mask = np.zeros((100, 100), bool)
    mask[48:53, 10:90] = True
    mask[10:50, 48:53] = True
    skeleton = thinning(mask)
    assert skeleton.sum() < mask.sum() / 3 and skeleton[50, 20:80].any()
    chains = skeleton_chains(skeleton)
    # A T: three chains meeting at the junction
    assert len([c for c in chains if len(c) > 5]) == 3


def test_extract_trails():
    image = canvas(600)
    # A 300 m trail (0.7 m a pixel) and a mesh of small loops
    cv2.polylines(image, [np.array([[30, 300], [250, 280], [570, 320]])], False, TRAIL, 5)
    for x in range(50, 250, 25):
        for y in range(450, 560, 25):
            cv2.rectangle(image, (x, y), (x + 20, y + 20), TRAIL, 2)
    origin = (0., 0.)
    trails, stats = extract_trails(image, origin, road_nodes=[])
    lengths = [sum(math.dist(a, b) for a, b in zip(t, t[1:])) for t in trails]
    assert sum(lengths) > 0.9 * 540 * TRAIL_PX_M and stats['parts'] == 1
    # Every point on the trail, in world metres with z going south from the origin
    assert all(-330 * TRAIL_PX_M < z < -270 * TRAIL_PX_M for t in trails for _, z in t)
    # The mesh joins the roads when a road node is next to it
    _, joined = extract_trails(image, origin, road_nodes=[(150 * TRAIL_PX_M, -500 * TRAIL_PX_M)])
    assert joined['parts'] == 2 and joined['parts_joined'] == 1


def test_trail_new_parts():
    path = [((0., 0.), (100., 0.))]
    # Along the path for 100 m, then away from it
    trail = [(0., 3.), (50., 3.), (100., 3.), (120., 30.), (140., 60.)]
    parts, covered = trail_new_parts([trail], path)
    assert parts == [[(100., 3.), (120., 30.), (140., 60.)]] and covered == 100
    assert np.allclose(segment_distance([(50., 10.), (150., 0.)], path), [10., 50.])


def test_build_roads_with_trails():
    walk = WalkGrid(np.full((100, 100), LAND, dtype=np.uint8), 4., (-200., 200.))
    records = [{'id': '1', 'plane': 1, 'points': [[0., 0., 0.], [10., 0., 0.], [20., 0., 0.]],
                'users': ['ai:bevtree_npc_move']}]
    trail = [(20., 8.), (60., 8.), (100., 40.)]
    roads = build_roads(records, 1, walk, walk, trails=[trail])
    assert len(roads['trails']) == 2 and roads['stats']['trail_metres'] == round(40 + math.dist((60, 8), (100, 40)))
    # The trail starts 8 m from the end of the path: joined there
    assert roads['stats']['joins'] == 1 and roads['stats']['parts'] == [6]
    assert all(node[2] is None for node in roads['nodes'][3:])


def test_generated_trails():
    roads = load_roads(100000)
    assert len(roads.trails) > 300 and roads.metres > 15000
    walk = load_walk(100000)
    i, j = roads.trails[0]
    a, b = roads.nodes[i], roads.nodes[j]
    cell = walk.cell_of(*((a + b) / 2))
    assert walk.classes[cell[1], cell[0]] == ROAD
    # The gathering nodes near a road: 39 % / 60 % within 30 / 60 m of the game's paths alone, 58 % / 83 % with the
    # trails
    targets = np.array([t.position for t in select_targets(100000, categories=list(GATHER_CATEGORIES))])
    segments = [(roads.nodes[i], roads.nodes[j]) for i, j in np.concatenate([roads.roads, roads.trails]).tolist()]
    d = segment_distance(targets, segments)
    assert (d <= 30).mean() > 0.55 and (d <= 60).mean() > 0.8
