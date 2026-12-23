"""The nickname on the pages after 危机讨伐, on kept frames and in the log. The name is invented and painted on."""
import os
import zipfile
from collections import deque
from datetime import datetime
from pathlib import Path

import cv2
import numpy as np
import pytest
from alasio.base.image.imfile import image_decode, image_load
from alasio.device.base import DeviceBase
from alasio.ext import env
from alasio.ext.path import PathStr

from module.base import private
from module.base.frames import save_frame
from module.exception import GameStuckError
from module.main import Scheduler, privacy_mask
from module.ocr.ocr import Ocr
from tasks.base.rescue import read_dialog

NAME = 'Wanderer'
ROOT = os.path.join(os.path.dirname(__file__), '../../collection')
PAGES = {'crisis/mvp.webp': 0, 'crisis/result.webp': 1, 'combat/jp_crisis_result.webp': 1}


@pytest.fixture(autouse=True)
def names(monkeypatch):
    monkeypatch.setattr(private, '_names', set())
    return private._names


@pytest.fixture
def logged(monkeypatch):
    """Everything that is logged"""
    from alasio.logger import logger
    lines = []
    for level in ('info', 'warning', 'attr'):
        monkeypatch.setattr(logger, level, lambda *args, **kwargs: lines.append(f'{args} {kwargs}'))
    return lines


def page(file):
    """The page with the invented name on its plate"""
    image = image_load(os.path.join(ROOT, file)).copy()
    x1, y1, x2, y2 = private.RESULT_PLATES[PAGES[file]]
    image[y1:y2, x1:x2] = 30
    cv2.putText(image, NAME, (x1 + 60, y2 - 9), cv2.FONT_HERSHEY_SIMPLEX, 0.75, (240, 240, 240), 2, cv2.LINE_AA)
    return image


@pytest.mark.parametrize('file', PAGES)
def test_plate_is_masked_on_every_kept_frame(tmp_path, monkeypatch, file):
    monkeypatch.setattr(env, 'PROJECT_ROOT', PathStr(str(tmp_path)))
    image = page(file)
    x1, y1, x2, y2 = private.RESULT_PLATES[PAGES[file]]
    assert image[y1:y2, x1:x2].max() > 200
    assert privacy_mask(image)[y1:y2, x1:x2].max() == 0
    # 12-23 07:28: the frame of the rescue has its own masks
    assert image_load(save_frame(image, 'rescue', 'BACK'))[y1:y2, x1:x2].max() == 0
    assert image[y1:y2, x1:x2].max() > 200, 'the screenshot itself is untouched'


def test_released_templates_do_not_matter(tmp_path, monkeypatch):
    """Tasks release their templates; the check neither reads the disk again nor fails"""
    from module.base.button import release_buttons
    release_buttons()
    monkeypatch.setattr(env, 'PROJECT_ROOT', PathStr(str(tmp_path)))
    assert private.result_plate(page('crisis/mvp.webp')) == private.RESULT_PLATES[0]
    assert private.result_plate(np.zeros((100, 100, 3), dtype=np.uint8)) is None


@pytest.mark.parametrize('file', ['combat/result.webp', 'combat/defeat.webp', 'weekly/settlement.webp',
                                  'combat/chest.webp', 'base/world_day.webp'])
def test_other_pages_are_kept(file):
    image = image_load(os.path.join(ROOT, file))
    assert private.result_plate(image) is None
    x1, y1, x2, y2 = private.RESULT_PLATES[0]
    assert np.array_equal(privacy_mask(image)[y1:y2, x1:x2], image[y1:y2, x1:x2])


def test_dialog_reading_skips_the_plate(logged):
    text = read_dialog(page('crisis/mvp.webp'))
    assert NAME not in text
    assert any('OCR_DIALOG' in line for line in logged) and NAME not in str(logged)


@pytest.mark.parametrize('file', ['crisis/mvp.webp', 'crisis/result.webp'])
def test_name_is_learned_without_a_line(logged, names, file):
    assert private.learn_from_plate(page(file))
    assert names == {NAME}
    assert NAME not in str(logged)
    # From here on no text recognition logs it, wherever the game shows it
    x1, y1, x2, y2 = private.RESULT_PLATES[PAGES[file]]
    assert NAME in Ocr((x1, y1, x2, y2), name='Reply').ocr_single_line(page(file))
    assert 'Reply' in str(logged) and NAME not in str(logged)


def test_hide_names(names):
    for text in ('Lv.51 ' + NAME, 'Al', '旅人甲', 'X', '1234', '', None):
        private.learn_name(text)
    assert names == {NAME, 'Al', '旅人甲'}
    assert private.hide_names(f'[{NAME!r}] 你好旅人甲。Also Al') == "['***'] 你好***。Also ***"
    assert private.hide_names(f'x {NAME} 旅人甲'.encode()) == b'x *** ***'


def test_error_zip_has_no_name(tmp_path, monkeypatch):
    """12-23 07:28: readable under MVP and in the line of OCR_DIALOG"""
    class Device:
        screenshot_deque_iter = DeviceBase.screenshot_deque_iter
        # The second frame is not recognised, the page fades out
        screenshot_deque = deque({'time': datetime.now(), 'image': image} for image in (
            page('crisis/mvp.webp'), np.full((720, 1280, 3), 255, dtype=np.uint8)))

    class Stuck(Scheduler):
        def Stuck(self):
            from alasio.logger import logger
            logger.info(f'[OCR_DIALOG 1.133s] {NAME}')
            raise GameStuckError('Wait too long')
    monkeypatch.setattr(env, 'PROJECT_ROOT', PathStr.new(str(tmp_path)))
    monkeypatch.setattr('alasio.base.scheduler.scheduler.interruptable_sleep', lambda second: True)
    scheduler = Stuck('template')
    scheduler.__dict__['device'] = Device()
    scheduler._run_task('Stuck')
    file, = tmp_path.joinpath('log', 'error').glob('*.zip')
    with zipfile.ZipFile(file) as archive:
        log = archive.read('log.txt').decode()
        assert '[OCR_DIALOG 1.133s] ***' in log and NAME not in log
        images = [image_decode(np.frombuffer(archive.read(name), dtype=np.uint8))
                  for name in archive.namelist() if name.endswith('.webp')]
    assert len(images) == 2
    x1, y1, x2, y2 = private.RESULT_PLATES[0]
    assert all(image[y1:y2, x1:x2].max() == 0 for image in images)


def test_team_card_of_the_player(logged, names, monkeypatch):
    from alasio.testing.screenshot_device import ScreenshotDevice

    from module.config.config import Config
    from tasks.tool.team import AVATAR, TeamSet
    texts = iter(['末音', NAME, '夏儿'])
    monkeypatch.setattr('module.ocr.ocr.OCR_MODEL', type('Model', (), {'rec': lambda self, image: (next(texts), 1.)})())
    monkeypatch.setattr(TeamSet, 'team_cell_has_card', lambda self, r, c: r == 0 and c < 3)
    main = TeamSet(Config('template'), device=ScreenshotDevice(np.zeros((720, 1280, 3), dtype=np.uint8)))
    assert [card.name for card in main.team_cards_read(names=True)] == ['末音', AVATAR, '夏儿']
    assert '末音' in str(logged) and NAME not in str(logged)
    assert names == {NAME}


def test_no_golden_frame_has_a_readable_plate():
    """The frames of the repository are public"""
    from module.ocr.models import OCR_MODEL
    pages = []
    for folder in ('collection', 'docs'):
        for path in sorted(Path(ROOT).parent.joinpath(folder).rglob('*')):
            if path.suffix not in ('.webp', '.png'):
                continue
            image = image_load(str(path))
            if image.shape != (720, 1280, 3):
                continue
            plate = private.result_plate(image)
            if plate is None:
                continue
            pages.append(f'{path.parent.name}/{path.name}')
            x1, y1, x2, y2 = plate
            middle = (x1 + x2) // 2
            assert image[y1 + 4:y2 - 4, middle - 45:middle + 45].max() == 0, f'{path}: the nickname is not masked'
            assert OCR_MODEL.rec(image[y1:y2, x1:x2])[0].strip() == '', f'{path}: text is left on the plate'
    assert set(PAGES) <= set(pages)
