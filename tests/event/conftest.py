import hashlib

import pytest

from module.ocr.models import OcrModel

READ = {}


@pytest.fixture(autouse=True)
def ocr_once(monkeypatch):
    """
    A loop that waits on a page which stays reads the same picture some hundred times, one test took over two minutes.
    The model gives the same for the same picture, so each is read once
    """
    def once(name):
        read = getattr(OcrModel, name)

        def out(self, image):
            key = name, image.shape, image.dtype.str, hashlib.blake2b(image.tobytes()).digest()
            if key not in READ:
                READ[key] = read(self, image)
            result = READ[key]
            return list(result) if isinstance(result, list) else result
        return out

    for name in ('rec', 'det_rec'):
        monkeypatch.setattr(OcrModel, name, once(name))
