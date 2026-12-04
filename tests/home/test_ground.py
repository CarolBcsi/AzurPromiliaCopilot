"""
The ground in view of 建造模式 and 耕作模式 (tasks/home/ground.py), on the live frames: the four ghosts of a 元素星楔
that did not fit near the spawn (2026-12-03 23:12), the 锻造铺 that fitted, the farm mode on free ground.
"""
import os

from alasio.base.image.imfile import image_load

from tasks.home.ground import FEET, VANISH, free_block, grid_vanish, ground_cells, ground_to_screen

FOLDER = os.path.join(os.path.dirname(__file__), '..', '..', 'collection', 'home')


def frame(name):
    return image_load(os.path.join(FOLDER, f'{name}.webp'))


class TestCamera:
    def test_feet(self):
        x, y = ground_to_screen(0, 0)
        assert abs(x - FEET[0]) < 1 and abs(y - FEET[1]) < 1
        # a metre further is higher on the screen and narrower
        assert ground_to_screen(0, 1)[1] < FEET[1]
        x1, y1 = ground_to_screen(-1, 1)
        x2, _ = ground_to_screen(1, 1)
        assert 100 < x2 - x1 < 160

    def test_vanish(self):
        # the camera looks along the grid in both modes: the lines meet at about (583, 191)
        for name in ('build_ghost_1', 'build_ghost_2', 'scene_farm_mode'):
            x, y = grid_vanish(frame(name))
            assert abs(x - VANISH[0]) < 15 and abs(y - VANISH[1]) < 12, name
        # turned a little on its way here: the lines meet further left
        x, _ = grid_vanish(frame('scene_build_overlap'))
        assert x < VANISH[0] - 60


class TestCells:
    def test_ghost_on_footprints(self):
        # the 元素星楔 by the mines of the owner: red where they stand, at the character and to its left, grass
        # behind it (towards the camera)
        cells = ground_cells(frame('build_ghost_2'))
        assert all(cells.get((dx, 0)) is False for dx in (-4, -3, -2, -1, 0))
        assert cells.get((-3, 1)) is False
        assert all(cells.get((dx, -1)) for dx in (-3, -2, -1, 0, 1, 2))

    def test_free_ground(self):
        # 耕作模式 on the free ground east of the fields: grass all round, room for a 3x3 beside the character
        cells = ground_cells(frame('scene_farm_mode'))
        assert sum(cells.values()) > 80 and all(cells.values())
        dx, dz = free_block(cells, (3, 3))
        assert abs(dx) + abs(dz) <= 4

    def test_inside(self):
        # grass out of the building areas is no free ground: the block on the far left is out
        image = frame('build_ghost_2')
        assert free_block(ground_cells(image), (3, 3)) is not None
        assert free_block(ground_cells(image, inside=lambda dx, dz: dx > -5), (3, 3)) is None

    def test_no_room(self):
        # by the pots and the ore of the owner: no 3x3 of grass in view
        for name in ('build_ghost_0', 'build_ghost_1', 'build_ghost_3'):
            assert free_block(ground_cells(frame(name)), (3, 3)) is None, name


class TestNudge:
    def nudge(self, monkeypatch, cells, camera):
        from module.config.config import Config
        from tasks.home import scene
        from tasks.home.home import Home
        main = Home.__new__(Home)
        main.config = Config('template', task='Home')
        main.config.HomeBuild.Expanded = 1
        main.map_camera = camera
        main.device = type('D', (), {'image': None})()
        steps = []
        main.field_step = steps.append
        main.build_confirm = lambda: True
        monkeypatch.setattr(scene, 'ground_cells', lambda image, inside=None: {
            k: v for k, v in cells.items() if not v or inside is None or inside(*k)})
        return main, steps

    def test_steps(self, monkeypatch):
        # free ground two metres behind the character, the camera looking north: two steps down, placed 2 m south
        cells = {(dx, dz): dz < 0 for dx in range(-3, 4) for dz in range(-3, 2)}
        main, steps = self.nudge(monkeypatch, cells, camera=0.)
        placed = main.build_nudge((-40.0, 20.0), (2, 2))
        assert steps == ['down', 'down'] or steps == ['down']
        assert placed[0] == -40.0 and placed[1] < 20.0

    def test_camera_east(self):
        # the camera looking east: ahead is east, to the right is south
        import math
        rad = math.radians(90.)
        dx, dz = 0, 2
        assert (round(dz * math.sin(rad) + dx * math.cos(rad), 6), round(dz * math.cos(rad) - dx * math.sin(rad), 6)) \
            == (2.0, 0.0)

    def test_no_camera(self, monkeypatch):
        main, steps = self.nudge(monkeypatch, {(0, -2): True}, camera=None)
        assert main.build_nudge((-40.0, 20.0), (2, 2)) is None
        assert steps == []

    def test_out_of_the_areas(self, monkeypatch):
        # the free grass in view is west of the building areas (x < -64): nothing to walk to
        cells = {(dx, dz): True for dx in range(-3, 4) for dz in range(-3, 3)}
        cells[(0, 0)] = False
        main, steps = self.nudge(monkeypatch, cells, camera=90.)
        # looking east from x=-64.5, everything behind and around is out of 103
        assert main.build_nudge((-66.5, 20.0), (3, 3)) is None
        assert steps == []
