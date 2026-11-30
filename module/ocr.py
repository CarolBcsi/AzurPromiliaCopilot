"""Offline Chinese CPU OCR for native screenshots; no device or network actions.

    from module.ocr import recognize, read_progress
    rows = recognize(rgb, region=(640, 140, 1230, 552))
    counter = read_progress(rgb, region=(650, 186, 730, 210))  # (30, 200)

Images are uint8 RGB arrays, PIL images, or local image paths (never URLs).
Regions and output boxes are [left, top, right, bottom], in original pixels,
with exclusive right/bottom bounds. No implicit 1280x720 scaling is performed.
Results are JSON-native {text, confidence, box} dictionaries. Confidence is a
model score, not a guarantee; an empty list means no text passed the threshold.
Invalid inputs and unavailable/corrupt models raise rather than looking blank.

Install using bash bootstrap-ocr.sh. RapidOCR 3.10.0's wheel bundles the official
PaddleOCR-derived PP-OCRv6 small models (Baidu/PaddleOCR rights holders), under
Apache-2.0. Wheel hashes are pinned in requirements-ocr.lock; model hashes below
match its MODEL_LICENSES.md and default_models.yaml. The unchanged license and
attribution are retained in rapidocr-3.10.0.dist-info/licenses/. No model files
are redistributed in this repository. Upstream model cards:
https://huggingface.co/PaddlePaddle/PP-OCRv6_small_det_onnx
https://huggingface.co/PaddlePaddle/PP-OCRv6_small_rec_onnx
Packaged model source: https://www.modelscope.cn/models/RapidAI/RapidOCR/resolve/
v3.9.2/onnx/PP-OCRv6/{det/PP-OCRv6_det_small,rec/PP-OCRv6_rec_small}.onnx
"""

import hashlib
import math
import re
import threading
import unicodedata
from importlib.metadata import PackageNotFoundError, distribution
from numbers import Integral
from pathlib import Path

import numpy as np
from PIL import Image

MODEL_SHA256 = {
    "PP-OCRv6_det_small.onnx": "090f04abcd9d9a7498bc4ebf677e4cb9bdce1fe4197ddb7e529f1ef44e1ff94f",
    "PP-OCRv6_rec_small.onnx": "6f327246b50388f3c176ae304bd95767ea6dc0c9ae92153ef8cbe210b3c14884",
}


class OCRUnavailableError(RuntimeError):
    """The optional OCR installation needs bootstrap-ocr.sh or repair."""


def verify_models():
    """Verify the pinned installed assets without importing ONNX or downloading."""
    try:
        dist = distribution("rapidocr")
    except PackageNotFoundError as exc:
        raise OCRUnavailableError("Run bash bootstrap-ocr.sh to install optional OCR") from exc
    if dist.version != "3.10.0":
        raise OCRUnavailableError("OCR requires the pinned rapidocr==3.10.0")
    paths = {}
    for name, digest in MODEL_SHA256.items():
        path = Path(dist.locate_file(f"rapidocr/models/{name}"))
        try:
            with path.open("rb") as stream:
                actual = hashlib.file_digest(stream, "sha256").hexdigest()
        except OSError as exc:
            raise OCRUnavailableError(f"Missing OCR model: {path}") from exc
        if actual != digest:
            raise OCRUnavailableError(f"OCR model SHA-256 mismatch: {path}")
        paths[name] = path
    return paths


def _build_engine():
    paths = verify_models()
    try:
        import onnxruntime  # noqa: F401 - check the optional runtime before inference
        from rapidocr import RapidOCR
    except ImportError as exc:
        raise OCRUnavailableError("Run bash bootstrap-ocr.sh to install optional OCR") from exc
    # Explicit local paths bypass RapidOCR's automatic model downloader entirely.
    return RapidOCR(params={
        "Global.use_cls": False,
        "Global.log_level": "error",
        "Global.max_side_len": 4096,
        "Det.model_path": str(paths["PP-OCRv6_det_small.onnx"]),
        "Rec.model_path": str(paths["PP-OCRv6_rec_small.onnx"]),
        "Det.limit_type": "max",
        "Det.limit_side_len": 1280,
        "EngineConfig.onnxruntime.intra_op_num_threads": 2,
        "EngineConfig.onnxruntime.inter_op_num_threads": 1,
        "EngineConfig.onnxruntime.use_cuda": False,
        "EngineConfig.onnxruntime.use_dml": False,
        "EngineConfig.onnxruntime.use_cann": False,
        "EngineConfig.onnxruntime.use_coreml": False,
    })


def _rgb(image):
    if isinstance(image, (str, Path)):
        with Image.open(image) as opened:
            return _rgb(opened)
    if isinstance(image, Image.Image):
        rgba = image.convert("RGBA")
        image = np.asarray(Image.alpha_composite(
            Image.new("RGBA", rgba.size, "white"), rgba).convert("RGB"))
    if (not isinstance(image, np.ndarray) or image.dtype != np.uint8
            or image.ndim != 3 or image.shape[2] != 3
            or min(image.shape[:2]) < 1 or max(image.shape[:2]) > 4096):
        raise ValueError("Expected a nonempty uint8 RGB image, dimensions <= 4096")
    return image


def _region(region, width, height):
    if region is None:
        return (0, 0, width, height)
    if (not isinstance(region, (tuple, list, np.ndarray)) or len(region) != 4
            or any(isinstance(v, (bool, np.bool_)) or not isinstance(v, Integral)
                   for v in region)):
        raise ValueError("region must be four integer xyxy coordinates")
    left, top, right, bottom = map(int, region)
    if not (0 <= left < right <= width and 0 <= top < bottom <= height):
        raise ValueError("region must be nonempty and inside the image")
    return left, top, right, bottom


class ChineseOCR:
    """Lazy reusable CPU engine. Separate instances have separate model sessions."""

    def __init__(self):
        self._engine = None
        self._lock = threading.Lock()

    def recognize(self, image, *, region=None, min_confidence=0.5, line=False):
        """Read text, or one tightly cropped horizontal line with line=True.

        In line mode detection is skipped and the box is the supplied region,
        not a detected glyph boundary. Do not use it on a multi-line panel.
        Output preserves RapidOCR's approximate reading order.
        """
        if (isinstance(min_confidence, bool) or not isinstance(min_confidence, (int, float))
                or not math.isfinite(min_confidence) or not 0 <= min_confidence <= 1):
            raise ValueError("min_confidence must be a finite number in [0, 1]")
        if not isinstance(line, bool):
            raise TypeError("line must be a bool")
        rgb = _rgb(image)
        left, top, right, bottom = _region(region, rgb.shape[1], rgb.shape[0])
        # The surrounding project uses RGB; RapidOCR's ndarray API expects BGR.
        bgr = np.ascontiguousarray(rgb[top:bottom, left:right, ::-1])
        with self._lock:
            if self._engine is None:
                self._engine = _build_engine()
            out = self._engine(bgr, use_det=not line, use_cls=False, use_rec=True,
                               text_score=min_confidence)
        if out.txts is None:
            return []
        results = []
        for i, (text, score) in enumerate(zip(out.txts, out.scores, strict=True)):
            confidence = float(score)
            if (not text.strip() or not math.isfinite(confidence)
                    or not min_confidence <= confidence <= 1):
                continue
            if line:
                box = [left, top, right, bottom]
            else:
                points = np.asarray(out.boxes[i], dtype=float)
                if points.shape != (4, 2) or not np.isfinite(points).all():
                    raise RuntimeError("OCR backend returned an invalid box")
                x0, y0 = np.floor(points.min(axis=0)).astype(int)
                x1, y1 = np.ceil(points.max(axis=0)).astype(int) + 1
                box = [int(np.clip(x0 + left, left, right)),
                       int(np.clip(y0 + top, top, bottom)),
                       int(np.clip(x1 + left, left, right)),
                       int(np.clip(y1 + top, top, bottom))]
                if box[0] >= box[2] or box[1] >= box[3]:
                    continue
            results.append({"text": text, "confidence": confidence, "box": box})
        return results


_DEFAULT = ChineseOCR()


def recognize(image, *, region=None, min_confidence=0.5, line=False):
    """Use the process-wide cached engine; see ChineseOCR.recognize."""
    return _DEFAULT.recognize(image, region=region, min_confidence=min_confidence, line=line)


def parse_integer(text):
    """Parse only a complete unsigned integer. Never guess O/0, I/1 or labels."""
    text = unicodedata.normalize("NFKC", text).strip()
    return int(text) if re.fullmatch(r"[0-9]{1,12}", text) else None


def parse_progress(text):
    """Parse a complete current/total counter, or None; total must be positive.

    Full-width digits and slash are normalized; surrounding slash whitespace is
    allowed. Values above the target are retained, never silently clamped.
    """
    text = unicodedata.normalize("NFKC", text).strip()
    match = re.fullmatch(r"([0-9]{1,12})\s*/\s*([0-9]{1,12})", text)
    if not match or int(match[2]) == 0:
        return None
    return int(match[1]), int(match[2])


def read_progress(image, *, region, min_confidence=0.8):
    """Read one tightly cropped counter, returning (current, total) or None.

    Use recognize(..., line=True) instead when confidence/box evidence is needed.
    """
    rows = recognize(image, region=region, min_confidence=min_confidence, line=True)
    return parse_progress(rows[0]["text"]) if len(rows) == 1 else None


def read_integer(image, *, region, min_confidence=0.8):
    """Read one tightly cropped unsigned integer, returning int or None."""
    rows = recognize(image, region=region, min_confidence=min_confidence, line=True)
    return parse_integer(rows[0]["text"]) if len(rows) == 1 else None


if __name__ == "__main__":
    import argparse
    import json
    import time

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("image", type=Path)
    parser.add_argument("--region", type=int, nargs=4, metavar=("LEFT", "TOP", "RIGHT", "BOTTOM"))
    parser.add_argument("--line", action="store_true")
    parser.add_argument("--min-confidence", type=float, default=0.5)
    args = parser.parse_args()
    started = time.perf_counter()
    result = recognize(args.image, region=args.region, line=args.line,
                       min_confidence=args.min_confidence)
    print(json.dumps({"seconds": time.perf_counter() - started, "results": result},
                     ensure_ascii=False, indent=2))
