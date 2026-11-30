"""Offline OCR contracts plus an optional private 1280x720 capture regression."""

import hashlib
import json
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest
from PIL import Image

from module import ocr


@pytest.fixture
def fake(monkeypatch):
    calls = []

    def engine(image, **kwargs):
        calls.append((image.copy(), kwargs))
        return SimpleNamespace(txts=("30/200", "low", "", "nan"),
                               scores=(0.99, 0.2, 1.0, float("nan")),
                               boxes=np.array([[[1, 2], [15, 2], [15, 8], [1, 8]]] * 4))

    monkeypatch.setattr(ocr, "_build_engine", lambda: engine)
    return ocr.ChineseOCR(), calls


def test_rgb_crop_offset_and_json(fake):
    engine, calls = fake
    rgb = np.zeros((40, 80, 3), dtype=np.uint8)
    rgb[:, :, 0] = 255
    rows = engine.recognize(rgb, region=(10, 20, 70, 40))
    assert rows == [{"text": "30/200", "confidence": 0.99, "box": [11, 22, 26, 29]}]
    assert calls[0][0].shape == (20, 60, 3)
    assert calls[0][0][0, 0].tolist() == [0, 0, 255]
    assert calls[0][1]["use_cls"] is False
    json.dumps(rows, allow_nan=False)
    assert rgb[0, 0].tolist() == [255, 0, 0]


def test_lazy_cached_engine_and_line_resets_detection(fake, monkeypatch):
    engine, calls = fake
    rgb = np.zeros((20, 40, 3), dtype=np.uint8)
    rows = engine.recognize(rgb, region=(5, 6, 35, 18), line=True)
    assert rows[0]["box"] == [5, 6, 35, 18]
    monkeypatch.setattr(ocr, "_build_engine", lambda: pytest.fail("engine reloaded"))
    engine.recognize(rgb)
    assert [kwargs["use_det"] for _, kwargs in calls] == [False, True]


def test_local_path_and_pil_are_rgb(fake, tmp_path):
    engine, calls = fake
    image = Image.new("RGB", (40, 20), (255, 0, 0))
    path = tmp_path / "red.png"
    image.save(path)
    assert engine.recognize(image) == engine.recognize(path)
    assert all(pixels[0, 0].tolist() == [0, 0, 255] for pixels, _ in calls)


@pytest.mark.parametrize("image", [None, np.zeros((20, 20)),
    np.zeros((20, 20, 4), dtype=np.uint8), np.zeros((0, 20, 3), dtype=np.uint8),
    np.zeros((20, 20, 3), dtype=float)])
def test_invalid_image_does_not_load_engine(fake, image):
    engine, calls = fake
    with pytest.raises(ValueError):
        engine.recognize(image)
    assert not calls and engine._engine is None


@pytest.mark.parametrize("region", [(-1, 0, 10, 10), (0, 0, 21, 10),
    (0, 10, 10, 5), (0, 0, 0, 10), (0, 0, 10.5, 10), (True, 0, 10, 10), (0, 0)])
def test_invalid_regions(fake, region):
    with pytest.raises(ValueError):
        fake[0].recognize(np.zeros((20, 20, 3), dtype=np.uint8), region=region)
    assert not fake[1]


@pytest.mark.parametrize("confidence", [-0.1, 1.1, float("nan"), float("inf"), True, "0.5"])
def test_invalid_threshold(fake, confidence):
    with pytest.raises(ValueError):
        fake[0].recognize(np.zeros((20, 20, 3), dtype=np.uint8), min_confidence=confidence)


def test_empty_result_and_filter():
    engine = ocr.ChineseOCR()
    engine._engine = lambda *args, **kwargs: SimpleNamespace(txts=None)
    assert engine.recognize(np.zeros((20, 20, 3), dtype=np.uint8)) == []


@pytest.mark.parametrize("text,expected", [
    ("30/200", (30, 200)), ("26 / 30", (26, 30)), (" 0/1 ", (0, 1)),
    ("1/1", (1, 1)), ("31/30", (31, 30)), ("１００／１００", (100, 100)),
    ("0/0", None), ("3O/200", None), ("1/1/1", None), ("-1/5", None),
    ("1.5/5", None), ("progress 1/5", None), ("1 0/20", None), ("", None),
])
def test_parse_progress(text, expected):
    assert ocr.parse_progress(text) == expected


@pytest.mark.parametrize("text,expected", [
    ("100", 100), ("０", 0), (" 20 ", 20), ("O", None), ("x20", None),
    ("100/100", None), ("1.2", None), ("-1", None), ("1 0", None),
])
def test_parse_integer(text, expected):
    assert ocr.parse_integer(text) == expected


def test_numeric_helpers_do_not_merge_ambiguous_results(monkeypatch):
    monkeypatch.setattr(ocr, "recognize", lambda *a, **kw: [{"text": "1"}, {"text": "/1"}])
    assert ocr.read_progress(None, region=(0, 0, 1, 1)) is None
    assert ocr.read_integer(None, region=(0, 0, 1, 1)) is None
    monkeypatch.setattr(ocr, "recognize", lambda *a, **kw: [{"text": "1/1"}])
    assert ocr.read_progress(None, region=(0, 0, 1, 1)) == (1, 1)


def test_missing_package(monkeypatch):
    def missing(_):
        raise ocr.PackageNotFoundError("rapidocr")
    monkeypatch.setattr(ocr, "distribution", missing)
    with pytest.raises(ocr.OCRUnavailableError, match="bootstrap-ocr"):
        ocr.verify_models()


@pytest.mark.parametrize("mode", ["missing", "corrupt", "wrong_version"])
def test_model_verification_fail_closed(monkeypatch, tmp_path, mode):
    if mode == "corrupt":
        path = tmp_path / "rapidocr/models/PP-OCRv6_det_small.onnx"
        path.parent.mkdir(parents=True)
        path.write_bytes(b"not a model")
    monkeypatch.setattr(ocr, "distribution", lambda _: SimpleNamespace(
        version="3.9.0" if mode == "wrong_version" else "3.10.0",
        locate_file=lambda name: tmp_path / name))
    with pytest.raises(ocr.OCRUnavailableError):
        ocr.verify_models()


@pytest.fixture(scope="module")
def capture():
    store = Path(__file__).resolve().parents[2] / "state/script-assets"
    path = store / "captures/active_ready_1796056306402.json"
    if not path.exists():
        pytest.skip("private original screenshot is not distributed")
    pytest.importorskip("rapidocr")
    pytest.importorskip("onnxruntime")
    meta = json.loads(path.read_text())
    original = store / meta["original"]
    assert hashlib.sha256(original.read_bytes()).hexdigest() == meta["sha256"]
    with Image.open(original) as im:
        rgb = np.asarray(im.convert("RGB"))
    assert rgb.shape == (720, 1280, 3)
    return rgb


def test_real_capture_offline(capture, monkeypatch):
    from rapidocr.utils.download_file import DownloadFile
    monkeypatch.setattr(DownloadFile, "run", lambda *a, **kw: pytest.fail("runtime download"))
    engine = ocr.ChineseOCR()
    rows = engine.recognize(capture)
    texts = {row["text"] for row in rows}
    assert {"日常活跃", "周常活跃", "消耗200点原初之流", "累计击败30个敌人",
            "参与1次任意模式的奇波对决", "每日登录", "进行中", "已领取",
            "30/200", "26/30", "0/1", "1/1"} <= texts
    for row in rows:
        x0, y0, x1, y1 = row["box"]
        assert 0 <= x0 < x1 <= 1280 and 0 <= y0 < y1 <= 720
        assert 0.5 <= row["confidence"] <= 1
    for region, expected in [((650, 186, 730, 210), (30, 200)),
                             ((650, 299, 719, 324), (26, 30)),
                             ((650, 411, 699, 438), (0, 1)),
                             ((650, 526, 696, 551), (1, 1)),
                             ((237, 633, 393, 660), (100, 100))]:
        lines = engine.recognize(capture, region=region, line=True, min_confidence=0.8)
        assert len(lines) == 1 and ocr.parse_progress(lines[0]["text"]) == expected
        assert lines[0]["box"] == list(region)
    region_rows = engine.recognize(capture, region=(640, 140, 1230, 552))
    assert {"30/200", "26/30", "0/1", "1/1"} <= {r["text"] for r in region_rows}
    assert all(r["box"][0] >= 640 and r["box"][1] >= 140 for r in region_rows)
    assert engine.recognize(np.full((60, 200, 3), 255, dtype=np.uint8)) == []
    assert engine._engine.text_det.session.session.get_providers() == ["CPUExecutionProvider"]
    assert engine._engine.text_rec.session.session.get_providers() == ["CPUExecutionProvider"]
