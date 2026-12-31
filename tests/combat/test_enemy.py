import math
from pathlib import Path
from types import SimpleNamespace

import cv2
import numpy as np
import pytest
from alasio.base.image.imfile import image_load
from alasio.testing.screenshot import image

from assets.combat.enemy.asset import BATTLE_BANNER, ENEMY_POINTER
from dev_tools.background_check import SCENES, full_screen
from module.base.button import get_button
from tasks.combat.enemy import (
    POINTER_AXES, POINTER_CENTRE, elite_bars, enemy_bars, enemy_pointers, fight_sign, is_battle_banner, red_bars)
from tasks.combat.state import CombatState
from tasks.map.world.world import World

COLLECTION = Path(__file__).parents[2] / 'collection'


class TestEnemyBars:
    @image('combat/enemy_mobs.webp')
    def test_mobs(self, main: CombatState):
        # Wave 1 of 银光闪闪 II right after the walk to the arena: three wolves in reach
        bars = enemy_bars(main.device.image)
        assert len(bars) == 3
        assert all(2 <= bar.h <= 6 and bar.w >= 40 for bar in bars)

    @image('combat/enemy_golem.webp')
    def test_elite(self, main: CombatState):
        # The elite 火岩卫 at full HP, close to the camera
        bars = enemy_bars(main.device.image)
        assert len(bars) == 1
        assert bars[0].w > 150

    @image('combat/enemy_cutin.webp')
    def test_skill_cutin(self, main: CombatState):
        # A skill cut-in covers the screen, its red cloth is not a bar
        assert enemy_bars(main.device.image) == []

    @image('combat/stall_28404.webp')
    def test_no_enemy(self, main: CombatState):
        assert enemy_bars(main.device.image) == []

    @image('combat/team_s1_start.webp')
    def test_world_hud(self, main: CombatState):
        assert enemy_bars(main.device.image) == []

    @image('combat/field_elite.webp')
    def test_field_elite(self, main: CombatState):
        # 钻山蜥 (Lv.35) in the field: elites have their bar at the top of the screen
        bars = enemy_bars(main.device.image)
        assert len(bars) == 1
        assert bars[0].y < 60 and bars[0].w > 250
        assert main.is_combo()
        assert main.is_hp_bar() and main.hp_ratio() == 1.

    @image('explore/stronghold/jp_hud_two_objectives.webp')
    def test_half_under_the_minimap(self, main: CombatState):
        bars = enemy_bars(main.device.image, near=True)
        assert len(bars) == len(enemy_bars(main.device.image)) + 1
        assert abs(bars[0].x - 265) < 3 and bars[0].w > 100

    @pytest.mark.parametrize('x, y, w, h, near', [
        (500, 200, 230, 5, False),
        # The bat of 12-25 10:54, 2 m away: thick, and most of it under the objectives
        (500, 200, 230, 11, True), (188, 149, 230, 11, True), (204, 225, 187, 5, True)])
    def test_right_beside_her(self, x, y, w, h, near):
        img = np.full((720, 1280, 3), 40, dtype=np.uint8)
        img[y:y + h, x:x + w] = (225, 90, 90)
        cv2.putText(img, 'Lv.62', (x + 30, y - 2 * h), cv2.FONT_HERSHEY_SIMPLEX, h / 11 + .1, (255, 255, 255), 2)
        assert enemy_bars(img, near=True) == [(x, y, w, h)]
        assert enemy_bars(img) == ([] if near else [(x, y, w, h)])
        # Of one that shows by less than 20 px nothing can be told
        img = img.copy()
        img[:, 340:] = 40
        assert x >= 330 or enemy_bars(img, near=True) == []

    @staticmethod
    def drawn(x, line=230, red=230, between=40):
        img = np.full((720, 1280, 3), 40, dtype=np.uint8)
        cv2.putText(img, 'Lv.53', (x + 5, 190), cv2.FONT_HERSHEY_SIMPLEX, .6, (255, 255, 255), 2)
        img[200:205, x:x + red] = (225, 90, 90)
        img[205:209, x:x + line] = between
        img[209:211, x:x + line] = 230
        return img

    def test_the_line_of_an_elite(self):
        # As wide as the line, whatever HP is left, and with a mark in the line
        img = self.drawn(500, red=120)
        img[209:211, 560:568] = 40
        assert elite_bars(img) == [(500, 200, 230, 5)] and enemy_bars(img)[0].w == 120
        # The nearest of two, a plain one beside them
        img = img.copy()
        img[:, 800:] = self.drawn(850, line=100, red=100)[:, 800:]
        img[350:450] = self.drawn(500, line=0)[150:250]
        assert len(enemy_bars(img)) == 3 and [bar.x for bar in elite_bars(img)] == [500, 850]

    @pytest.mark.parametrize('kwargs', [{'line': 0}, {'between': 230}, {'line': 120}])
    def test_no_line(self, kwargs):
        # A plain one, a white scene right under the bar, and something short below it
        assert enemy_bars(self.drawn(500, **kwargs)) and not elite_bars(self.drawn(500, **kwargs))

    @staticmethod
    def large(x, y, w, red, line=True, between=40):
        """In star-link mode as on 12-31 05:56 and 06:00: 14 px high, the line 17 px below with its two marks"""
        img = np.full((760, 1700, 3), 40, dtype=np.uint8)
        img[20 + y:34 + y, 200 + x:200 + x + red] = (225, 80, 80)
        img[34 + y:51 + y, 200 + x:200 + x + w] = between
        if line:
            img[51 + y:56 + y, 200 + x:200 + x + w] = 220
            for share in (.27, .71):
                img[51 + y:56 + y, 185 + x + round(share * w):215 + x + round(share * w)] = 40
        return img[20:740, 200:1480].copy()

    @pytest.mark.parametrize('x, y, w, red, found', [
        (500, 200, 400, 400, (500, 400)), (500, 200, 400, 100, (500, 400)),
        # Above the picture but for some rows, out of it at the right, and below the cards at the left
        (497, -8, 360, 360, (497, 360)), (885, 281, 408, 408, (885, 408)), (60, 200, 400, 400, (52, 408))])
    def test_a_large_one_in_star_link_mode(self, x, y, w, red, found):
        img = self.large(x, y, w, red)
        (bar,) = elite_bars(img, star=True)
        assert (bar.x, bar.w) == (pytest.approx(found[0], abs=3), pytest.approx(found[1], abs=6))
        assert bar.y == max(y, 0) and elite_bars(img) == []

    @pytest.mark.parametrize('name', SCENES)
    def test_a_large_one_on_any_background(self, name):
        """The game darkens what is round the bar by about a half"""
        img, bar = full_screen(name).copy(), self.large(500, 200, 400, 150)
        img[180:246, 490:910] //= 2
        shown = bar.max(axis=2) > 40
        img[shown] = bar[shown]
        assert [(found.y, found.w) for found in elite_bars(img, star=True)] == [(200, pytest.approx(400, abs=10))]

    @pytest.mark.parametrize('name', SCENES)
    def test_any_red_one(self, name):
        img = full_screen(name).copy()
        assert red_bars(img) == []
        # The ring at a low rate, and her own HP
        for x1, y1, x2, y2 in ((630, 312, 670, 318), (500, 652, 800, 658)):
            img[y1:y2, x1:x2] = 220, 50, 40
        assert red_bars(img) == []
        for x1, y1, x2, y2 in ((605, 280, 689, 282), (760, 131, 1021, 142), (1191, 200, 1280, 206)):
            img[y1:y2, x1:x2] = 220, 50, 40
        assert sorted((bar.x, bar.w) for bar in red_bars(img)) == [(605, 84), (760, 261), (1191, 89)]

    def test_no_large_one(self):
        for kwargs in ({'line': False}, {'between': 220}):
            assert elite_bars(self.large(500, 200, 400, 400, **kwargs), star=True) == []
        # A bright scene from the line on
        img = self.large(500, 200, 400, 400)
        img[236:300] = 230
        assert elite_bars(img, star=True) == []

    def test_small_ones_in_star_link_mode(self):
        assert elite_bars(self.drawn(500, red=120), star=True) == [(500, 200, 230, 5)]

    @image('combat/enemy_mobs.webp')
    def test_mobs_are_no_elites(self, main: CombatState):
        assert elite_bars(main.device.image) == []

    @image('combat/field_aura.webp')
    def test_field_aura(self, main: CombatState):
        # The red aura at a 未知气息 marker: a red streak with sparks above, but no dark frame
        assert enemy_bars(main.device.image) == []

    @image('combat/field_loot.webp')
    def test_field_loot(self, main: CombatState):
        # 钻山蜥 beaten, its drops in toasts at the bottom left: nothing to fight
        assert enemy_bars(main.device.image) == []
        assert not main.is_combo()


def blended(image, shape, x, y, dark=False):
    """
    The white `shape` on `image`, its middle at x, y
    """
    high, wide = shape.shape
    x, y = int(round(x)) - wide // 2, int(round(y)) - high // 2
    part, share = image[y:y + high, x:x + wide], shape[..., None] / 255
    part[:] = part * (1 - share) + (0 if dark else 250) * share


class TestFightOnTheMount:
    """
    12-30: five scans of 17 for a special kibo went on in a fight, which hides its marker, and counted as a proof
    """
    @staticmethod
    def pointer(image, degrees):
        """What points at an enemy out of the picture, 0 ahead of the view, 90 on the right"""
        upright = np.clip(get_button(ENEMY_POINTER).templates[0].image.min(axis=2).astype(int) - 45, 0, 200) * 1.275
        middle = upright.shape[0] / 2 - .5
        turned = cv2.warpAffine(upright.astype(np.uint8), cv2.getRotationMatrix2D((middle, middle), -degrees, 1),
                                upright.shape)
        angle = math.radians(degrees)
        x = POINTER_CENTRE[0] + POINTER_AXES[0] * math.sin(angle)
        y = POINTER_CENTRE[1] - POINTER_AXES[1] * math.cos(angle)
        blended(image, turned, x, y)
        return x, y

    @image('map/control/hud_riding.webp')
    def test_an_enemy_out_of_the_picture(self, main: CombatState):
        calm = main.device.image
        assert enemy_pointers(calm) == [] and not is_battle_banner(calm) and fight_sign(calm, riding=True) == ''
        for degrees in range(100, 262, 7):
            shown = calm.copy()
            x, y = self.pointer(shown, degrees)
            assert any(math.dist((x, y), found) <= 2 for found in enemy_pointers(shown)), degrees
            assert fight_sign(shown, riding=True) == 'an enemy out of the picture'
        # At another place of the screen it is something else
        shown = calm.copy()
        shown[400:460, 560:620] = 60
        blended(shown, get_button(ENEMY_POINTER).templates[0].image.min(axis=2), 590, 430)
        assert enemy_pointers(shown) == []

    @pytest.mark.parametrize('name, sign', [
        ('fight_03', 'an enemy out of the picture'), ('fight_08', 'an HP bar'),
        ('fight_12', 'an enemy out of the picture'), ('fight_17', 'an enemy out of the picture'),
        ('fight_22', 'an enemy out of the picture'), ('calm_11', ''), ('calm_13', ''), ('calm_15', '')])
    def test_looks_of_the_scans(self, name, sign):
        """By the number of the visit, 12-30 16:14 to 16:43. None of these fights had a sign up to then"""
        shown = image_load(str(COLLECTION / 'combat' / f'scan_{name}.webp'))
        assert fight_sign(shown, riding=True) == sign

    @pytest.mark.parametrize('name, hidden', [('fight_03', True), ('fight_17', True), ('calm_11', False)])
    def test_it_hides_a_special_kibo(self, name, hidden):
        """The catch looks for one, waits until it is calm and tells that it is gone: none of that in such a fight"""
        main = World.__new__(World)
        main.device = SimpleNamespace(image=image_load(str(COLLECTION / 'combat' / f'scan_{name}.webp')))
        main.is_field_combat = main.is_combo = lambda: False
        assert main.is_special_unproven() is hidden and not main.is_special_hidden()

    @pytest.mark.parametrize('dark', [False, True])
    @pytest.mark.parametrize('size', [.96, 1.02, 1.12])
    @image('map/control/hud_riding.webp')
    def test_the_banner(self, main: CombatState, dark, size):
        x1, y1, x2, y2 = get_button(BATTLE_BANNER).area
        letters = get_button(BATTLE_BANNER).templates[0].image.min(axis=2)
        shown = main.device.image.copy()
        # Black ones are on a light band
        if dark:
            shown[y1:y2] = shown[y1:y2] // 4 + 150
        blended(shown, cv2.resize(letters, None, fx=size, fy=size, interpolation=cv2.INTER_AREA),
                641 + ((x1 + x2) / 2 - 641) * size, (y1 + y2) / 2, dark=dark)
        assert is_battle_banner(shown) and fight_sign(shown, riding=True)

    @pytest.mark.parametrize('x, y, h, on_foot', [
        # Where the buttons of a fight are on foot, and below what is read there
        (828, 561, 7, False), (768, 613, 9, False), (560, 610, 5, False), (560, 500, 5, True)])
    def test_a_bar_low_on_the_screen(self, x, y, h, on_foot):
        img = np.full((720, 1280, 3), 40, dtype=np.uint8)
        img[y:y + h, x:x + 200] = (225, 90, 90)
        cv2.putText(img, 'Lv.55', (x + 30, y - 2 * h), cv2.FONT_HERSHEY_SIMPLEX, .7, (255, 255, 255), 2)
        assert enemy_bars(img, near=True, riding=True) == [(x, y, 200, h)]
        assert bool(enemy_bars(img, near=True)) == on_foot

    def test_her_own_hp_is_no_bar(self):
        img = np.full((720, 1280, 3), 40, dtype=np.uint8)
        cv2.putText(img, 'buffs', (505, 640), cv2.FONT_HERSHEY_SIMPLEX, .6, (255, 255, 255), 2)
        img[651:656, 502:600] = (225, 60, 60)
        assert enemy_bars(img, near=True, riding=True) == []
