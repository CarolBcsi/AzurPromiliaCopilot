import zipfile
from collections import deque
from datetime import datetime

import numpy as np
import pytest
from alasio.base.image.imfile import image_decode
from alasio.base.scheduler.scheduler import SchedulerError
from alasio.device.base import DeviceBase
from alasio.ext import env
from alasio.ext.path import PathStr

from module.main import PRIVACY_AREAS, Scheduler, privacy_mask


class ErrorDevice:
    """
    The screenshot cache of a device and nothing else
    """
    screenshot_deque_iter = DeviceBase.screenshot_deque_iter

    def __init__(self, images):
        self.screenshot_deque = deque({'time': datetime.now(), 'image': image} for image in images)


class CrashScheduler(Scheduler):
    def Crash(self):
        raise ValueError('Synthetic crash')


def white_screenshot():
    return np.full((720, 1280, 3), 255, dtype=np.uint8)


def assert_masked(image):
    for x1, y1, x2, y2 in PRIVACY_AREAS:
        assert image[y1:y2, x1:x2].max() == 0
    # Around the areas the screenshot is kept
    assert image[690:720, 244:300].min() == 255
    assert image[86:120, 116:396].min() == 255
    assert image[310:340, 16:256].min() == 255


def test_privacy_mask():
    image = white_screenshot()
    masked = privacy_mask(image)
    assert_masked(masked)
    assert image.min() == 255, 'the screenshot itself is untouched'


def test_error_zip_is_masked(tmp_path, monkeypatch):
    monkeypatch.setattr(env, 'PROJECT_ROOT', PathStr.new(str(tmp_path)))
    scheduler = CrashScheduler('template')
    scheduler.__dict__['device'] = ErrorDevice([white_screenshot(), white_screenshot()])

    with pytest.raises(SchedulerError):
        scheduler._run_task('Crash')

    files = list(tmp_path.joinpath('log', 'error').glob('*_template.zip'))
    assert len(files) == 1
    with zipfile.ZipFile(files[0]) as archive:
        names = [name for name in archive.namelist() if name.endswith('.webp')]
        assert len(names) == 2
        for name in names:
            image = image_decode(np.frombuffer(archive.read(name), dtype=np.uint8))
            assert image.shape == (720, 1280, 3)
            assert_masked(image)
