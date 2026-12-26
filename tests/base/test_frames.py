import os
from types import SimpleNamespace

import numpy as np
import pytest
from alasio.base.image.imfile import image_load
from alasio.ext import env
from alasio.ext.path import PathStr

from module.base import frames
from module.base.private import PrivateSheet
from module.base.frames import KEEP_DAYS, prune_records, prune_special, remove_stray_frames, save_frame, save_sheet
from module.base.private import PRIVACY_AREAS, TEAM_AREA
from tasks.explore.minigames.runner import WorldMinigames

NOW = 1_800_000_000.


@pytest.fixture
def root(tmp_path, monkeypatch):
    monkeypatch.setattr(env, 'PROJECT_ROOT', PathStr(str(tmp_path)))
    monkeypatch.delenv(frames.DEBUG_FRAMES, raising=False)
    return tmp_path


def screen():
    return np.full((720, 1280, 3), 255, dtype=np.uint8)


def test_a_kept_frame_is_masked(root):
    image = screen()
    file = save_frame(image, 'minigames', 'T10_pl1_failed')
    saved = image_load(file)
    for x1, y1, x2, y2 in PRIVACY_AREAS:
        assert saved[y1:y2, x1:x2].max() == 0
    assert saved[100, 640].min() == 255
    assert image.min() == 255, 'the screenshot itself is untouched'
    assert os.path.dirname(file) == str(root / 'log' / 'minigames')


def test_a_quick_frame_is_masked_and_counted(root):
    for name in ('0_open_0ms', '1_lock_640ms', '2_end_900ms'):
        file = save_frame(screen(), 'boss_starlink', name, keep=2, quick=True)
    saved = image_load(file)
    for x1, y1, x2, y2 in PRIVACY_AREAS:
        # The edge of a black area is not sharp in this format
        assert saved[y1 + 8:y2 - 8, x1 + 8:x2 - 8].max() < 8
    assert saved[100, 640].min() > 250
    names = sorted(p.name for p in (root / 'log' / 'boss_starlink').iterdir())
    assert len(names) == 2 and names[-1].endswith('_2_end_900ms.jpg')


def test_frames_of_a_folder_are_capped(root):
    folder = root / 'log' / 'minigames'
    folder.mkdir(parents=True)
    for i in range(5):
        (folder / f'old{i}.png').write_bytes(b'')
        os.utime(folder / f'old{i}.png', (NOW - 3e8 + i, NOW - 3e8 + i))
    (folder / 'notes.txt').write_text('mine')
    save_frame(screen(), 'minigames', 'new', keep=3)
    names = sorted(p.name for p in folder.iterdir())
    assert names[1:] == ['notes.txt', 'old3.png', 'old4.png'] and names[0].endswith('_new.png')


def test_failed_minigames_leave_nothing_without_the_switch(root, monkeypatch):
    ui = object.__new__(WorldMinigames)
    ui.device = SimpleNamespace(image=screen())
    # Its templates are not in the folder of this test
    ui._mg_is_challenge_hud = lambda: False
    spec = SimpleNamespace(type=10, id=10186)
    ui._mg_diag(spec, 'failed')
    assert not list(root.iterdir())
    monkeypatch.setenv(frames.DEBUG_FRAMES, '1')
    ui._mg_diag(spec, 'failed')
    file, = (root / 'log' / 'minigames').iterdir()
    assert file.name.endswith('_T10_pl10186_failed.png')


def test_only_old_records_beyond_the_newest_are_pruned(root, monkeypatch):
    monkeypatch.setattr(frames, 'KEEP_FILES', 2)
    folder = root / 'log' / 'combat'
    folder.mkdir(parents=True)
    for age in (1, 40, 50, 60):
        file = folder / f'{age}.csv'
        file.write_text('')
        os.utime(file, (NOW - age * 86400,) * 2)
    (folder / 'keep.json').write_text('')
    os.utime(folder / 'keep.json', (0, 0))
    assert KEEP_DAYS == 30 and prune_records(now=NOW) == 2
    assert sorted(p.name for p in folder.iterdir()) == ['1.csv', '40.csv', 'keep.json']


def special_folder(root, names, size=10):
    """The first name is the newest one"""
    folder = root / 'log' / 'bug'
    folder.mkdir(parents=True)
    for age, name in enumerate(names):
        (folder / name).write_bytes(b'0' * size)
        os.utime(folder / name, (NOW - 1e8 - age * 86400,) * 2)
    return folder


def left_of(folder):
    return sorted(p.name for p in folder.iterdir() if not p.name.startswith('20'))


def test_other_frames_do_not_push_out_the_pictures_of_special_kibo(root, monkeypatch):
    """12-25 18:21: one frame of a menu that stayed shut took all 71 pictures of the special kibo of the day before"""
    monkeypatch.setattr(frames, 'KEEP_FILES', 1)
    special = ['shiny_boss_1.webp', 'special_marker_1.webp', 'special_starcolor_1.webp', 'special_throw_1.webp']
    folder = special_folder(root, ['star_confirm_1.png', *special, 'star_confirm_2.png'])
    save_frame(screen(), 'bug', 'starlink_shut_fight', keep=2, quick=True)
    assert left_of(folder) == [*special, 'star_confirm_1.png']
    sheet = PrivateSheet()
    sheet.add(screen(), [(640, 300)], ['a'])
    save_sheet(sheet, 'bug', 'sheet', keep=1)
    prune_records()
    assert left_of(folder) == special


def test_pictures_of_special_kibo_have_a_limit_of_their_own(root, monkeypatch):
    names = ['special_throw_3.webp', 'special_star_2.webp', 'special_marker_3.webp', 'special_throw_1.webp',
             'special_starcolor_1.webp', 'shiny_boss_1.webp']
    folder = special_folder(root, [*names, 'star_confirm_1.png'])
    monkeypatch.setattr(frames, 'SPECIAL_BYTES', 60)
    assert prune_special() == 0
    # The throws go first, the oldest ones of them
    monkeypatch.setattr(frames, 'SPECIAL_BYTES', 45)
    assert prune_special() == 2
    assert left_of(folder) == sorted({*names, 'star_confirm_1.png'} - {'special_star_2.webp', 'special_throw_1.webp'})
    # Then the oldest of the others
    monkeypatch.setattr(frames, 'SPECIAL_BYTES', 20)
    prune_special()
    assert left_of(folder) == ['special_marker_3.webp', 'special_starcolor_1.webp', 'star_confirm_1.png']


def stray(tmp_path):
    day = tmp_path / 'apc-captures' / 'mg_fail' / '20261219'
    day.mkdir(parents=True)
    for name in ('T10_pl10186_failed_101112.png', 'T06_pl20001_no_read_235959.png'):
        (day / name).write_bytes(b'')
    return tmp_path / 'apc-captures', day


def test_stray_frames_of_older_versions_are_removed(tmp_path):
    folder, _ = stray(tmp_path)
    assert remove_stray_frames(folder) == 2
    assert not folder.exists()
    assert remove_stray_frames(folder) == 0


@pytest.mark.parametrize('extra', [
    'bigmap/a.png', 'mg_fail/notes.txt', 'mg_fail/20261219/holiday.png', 'mg_fail/20261219/T10/x.png'])
def test_a_folder_with_anything_else_in_it_is_left_alone(tmp_path, extra):
    folder, day = stray(tmp_path)
    (folder / extra).parent.mkdir(parents=True, exist_ok=True)
    (folder / extra).write_bytes(b'')
    before = sorted(folder.rglob('*'))
    assert remove_stray_frames(folder) == 0
    assert sorted(folder.rglob('*')) == before


def test_a_link_is_not_followed(tmp_path):
    folder, day = stray(tmp_path)
    link = tmp_path / 'link'
    link.symlink_to(folder)
    assert remove_stray_frames(link) == 0
    assert len(list(day.iterdir())) == 2


@pytest.mark.parametrize('file, playing', [
    ('explore/herd/covered_label.webp', True), ('explore/chick/seed_label_white_wall.webp', True),
    ('combat/setup.webp', False), ('dungeon/main_quest_setup.webp', False), ('combat/jp_setup_page.webp', False),
    ('base/menu.webp', False), ('crisis/mvp.webp', False), ('login/title.webp', False)])
def test_only_a_running_minigame_keeps_the_strip_of_the_team_names(monkeypatch, tmp_path, file, playing):
    """It is part of the field there; everywhere else a nickname may be in it"""
    image = image_load(os.path.join(os.path.dirname(__file__), '../../collection', file))
    ui = object.__new__(WorldMinigames)
    ui.device = SimpleNamespace(image=image, stuck_record_add=lambda button: None)
    assert ui._mg_is_challenge_hud() is playing
    monkeypatch.setenv(frames.DEBUG_FRAMES, '1')
    monkeypatch.setattr(frames, 'log_folder', lambda name: tmp_path / name)
    ui._mg_diag(SimpleNamespace(type=10, id=10186), 'failed')
    saved = image_load(str(next((tmp_path / 'minigames').iterdir())))
    for area in PRIVACY_AREAS:
        x1, y1, x2, y2 = area
        if playing and area == TEAM_AREA:
            assert np.array_equal(saved[y1:y2, x1:x2], image[y1:y2, x1:x2])
        else:
            assert saved[y1:y2, x1:x2].max() == 0


def test_a_sheet_of_cut_outs(tmp_path, monkeypatch):
    """Each cut-out is masked at its place on the screen, not on the sheet, and the folder keeps the newest ones"""
    monkeypatch.setattr(env, 'PROJECT_ROOT', PathStr(tmp_path))
    image = np.full((720, 1280, 3), 200, np.uint8)
    sheet = PrivateSheet(limit=9)
    # Next to the UID, and over the corner of the screen
    sheet.add(image, [(244, 690), (1279, 0)], ['12:00:00 500518', '12:00:00 ? icon'])
    sheet.add(image, [(640, 360)] * 8, ['12:00:01 ? text'] * 8)
    # The first and the last ones stay
    assert len(sheet.cells) == 9 and sheet.left_out == 1 and not sheet.cells[1][:44, :100].any()
    files = [frames.save_sheet(sheet, 'plates', f'{i}', keep=2) for i in range(3)]
    assert len(list((tmp_path / 'log' / 'plates').iterdir())) == 2
    picture = image_load(files[-1])
    assert picture.shape == (2 * 104, 8 * 200, 3)
    # The cut-out from (144, 645): the UID (98, 690, 244, 720), the plate of the duel (30, 655, 270, 697)
    assert not picture[45:75, :100].any() and not picture[10:52, :126].any()
    assert (picture[:10, :200] == 200).all() and (picture[:75, 126:200] == 200).all()
    assert (picture[45:89, 200:300] == 200).all() and not picture[:44, 200:400].any()
