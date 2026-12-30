from unittest.mock import patch

import pytest
from alasio.base.image.imfile import image_load
from alasio.ext import env
from alasio.testing.screenshot import image

from assets.freebies.asset import CODEX_REWARD
from assets.kibo_skill.asset import CODEX_DETAIL_CHECK
from assets.team.asset import KIBO_PICK_CHECK, QUICK_TEAM_CHECK, QUICK_TEAM_CONFIRM, SQUAD_LIST_CHECK
from module.base.lang import set_game_lang
from tasks.combat.field import ring_fill
from tasks.kibo_skill.skill import KIBO_SKILL_RING, KiboSkill, cell_kibo, resolve_species, species_by_name
from tasks.tool.team import OCR_KIBO_CELLS
from tasks.tool.team_picker import fighters


@pytest.fixture(autouse=True)
def jp():
    set_game_lang('jp')
    yield
    set_game_lang('cn')


class TestKiboSkillJP:
    @image('kibo_skill/jp_detail_0of3.webp')
    def test_detail_two_lines(self, main: KiboSkill):
        # リーフォのアクティブスキルを / 3回発動する, its card starts higher; the slash read as a 7
        assert main.appear(CODEX_DETAIL_CHECK)
        p = main.skill_detail_read(500258)
        assert (p.casts, p.tier, p.done, p.exp, p.need) == (0, 3, False, 0, 20)

    @image('kibo_skill/jp_detail_36of50.webp')
    def test_detail_last_task(self, main: KiboSkill):
        p = main.skill_detail_read(500244)
        assert (p.casts, p.tier, p.done, p.exp, p.need) == (36, 50, False, 0, 30)

    @image('kibo_skill/jp_codex_cards.webp')
    def test_cards(self, main: KiboSkill):
        assert not main.appear(CODEX_DETAIL_CHECK)
        assert main.appear(CODEX_REWARD)

    @image('kibo_skill/jp_squad_list_bottom.webp')
    def test_squad_list(self, main: KiboSkill):
        assert main.appear(SQUAD_LIST_CHECK)
        rows = main.skill_preset_rows()
        assert sorted(rows) == [8, 9, 10]

    @image('kibo_skill/jp_kibo_list.webp')
    def test_kibo_list(self, main: KiboSkill):
        assert main.appear(QUICK_TEAM_CHECK) and main.appear(QUICK_TEAM_CONFIRM) and main.appear(KIBO_PICK_CHECK)
        table = species_by_name()
        names = [resolve_species(OCR_KIBO_CELLS[r][c].ocr_single_line(main.device.image), table)
                 for r in range(3) for c in range(10)]
        # 星彩のクロディーメ is a クロディーメ, 農園内 (at work) and 騎乗中 (ridden) are none
        assert names[3] == names[29] == table['クロディーメ']
        assert names[0] is None and names[2] is None
        assert table['ギガンシャウラ'] in names

    @image('kibo_skill/jp_kibo_list.webp')
    def test_a_kibo_of_the_squad(self, main: KiboSkill):
        # 星彩のセレージャ, dimmed under a glow: told by the slots, whatever is read. And one of the two カトゥ at work
        # without its feet
        table, frame = species_by_name(), main.device.image
        ids = {name: ident for ident, name in fighters().items()}
        own = [('', 0), ('柯瑞夏', 70), ('摩空球', 80)]
        assert cell_kibo(frame, 0, 9, table).species == ids['柯瑞夏']
        with patch.object(OCR_KIBO_CELLS[0][9], 'ocr_single_line', return_value='レーク'):
            assert cell_kibo(frame, 0, 9, table).species == 0
            assert cell_kibo(frame, 0, 9, table, own=own).species == ids['柯瑞夏']
        cell = cell_kibo(frame, 1, 4, table)
        assert cell.busy and cell.species == ids['加杜']

    @image('kibo_skill/jp_stage_kibo_ready.webp')
    def test_stage(self, main: KiboSkill):
        center, radius = KIBO_SKILL_RING
        assert ring_fill(main.device.image, center, radius) > 0.9
        assert main.team_side_slots() == [1, 3]

    @pytest.mark.parametrize('name, row, col, label', [
        ('jp_kibo_list_all_houses', 1, 0, 'ブルーシィグナ'), ('jp_kibo_list_house12', 2, 1, 'ツリィフ')])
    def test_other_look(self, name, row, col, label):
        """異彩のブルーシィグナ and 異彩のツリィフ (12-21): only 星彩の was taken off"""
        image = image_load(f'{env.PROJECT_ROOT}/collection/team/{name}.webp')
        table = species_by_name()
        text = OCR_KIBO_CELLS[row][col].ocr_single_line(image)
        assert text.startswith('異彩の')
        assert resolve_species(text, table) == table[label]
        assert cell_kibo(image, row, col, table).species == table[label]

    @image('kibo_skill/jp_kibo_list.webp')
    def test_names_misread_and_at_work(self, main: KiboSkill):
        table, frame = species_by_name(), main.device.image
        told = {(r, c): cell_kibo(frame, r, c, table) for r in range(3) for c in range(10)}
        # モーモ read as 8 and グルル 農園内, told by their pictures
        assert told[(0, 4)].species == 500244 and told[(1, 7)].species == 500213
        # 騎乗中 on a lit cell, 農園内
        assert [cell for cell, kibo in told.items() if kibo.busy] == [
            (0, 0), (0, 2), (0, 6), (1, 4), (1, 5), (1, 7), (1, 8), (1, 9), (2, 0), (2, 2), (2, 6), (2, 7)]
