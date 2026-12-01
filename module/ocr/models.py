import os
import threading

from alasio.ext.cache import cached_property
from alasio.logger import logger


class OcrModel:
    """
    The OCR engine of the process, PP-OCR small models shipped inside the rapidocr wheel.
    Loaded on first use, a task that never reads text never loads it.
    """

    def __init__(self):
        self._lock = threading.Lock()

    @cached_property
    def engine(self):
        logger.info('Loading OCR model')
        # onnxruntime logs a harmless GPU discovery warning on boards without a DRM vendor file
        os.environ.setdefault('ORT_LOGGING_LEVEL', '3')
        import onnxruntime
        onnxruntime.set_default_logger_severity(3)
        from rapidocr import RapidOCR
        # More threads barely help the small models and steal CPU from the game on a single board device
        threads = 2
        return RapidOCR(params={
            'Global.use_cls': False,
            'Global.log_level': 'error',
            'Global.max_side_len': 2000,
            'Global.text_score': 0.4,
            'Det.limit_type': 'max',
            'Det.limit_side_len': 960,
            'EngineConfig.onnxruntime.intra_op_num_threads': threads,
            'EngineConfig.onnxruntime.inter_op_num_threads': 1,
        })

    def rec(self, image):
        """
        Recognize one text line

        Args:
            image (np.ndarray): RGB image of a single line

        Returns:
            tuple[str, float]: (text, score)
        """
        with self._lock:
            result = self.engine(image, use_det=False, use_cls=False, use_rec=True)
        txts = result.txts
        if not txts:
            return '', 0.
        return txts[0], float(result.scores[0])

    def det_rec(self, image):
        """
        Detect text boxes and recognize them

        Args:
            image (np.ndarray): RGB image

        Returns:
            list[tuple[tuple[int, int, int, int], str, float]]: [(area, text, score), ...]
                area is (x1, y1, x2, y2) on the given image
        """
        with self._lock:
            result = self.engine(image, use_det=True, use_cls=False, use_rec=True)
        if result.boxes is None or result.txts is None:
            return []
        out = []
        for box, text, score in zip(result.boxes, result.txts, result.scores):
            xs = [float(p[0]) for p in box]
            ys = [float(p[1]) for p in box]
            area = (int(min(xs)), int(min(ys)), int(max(xs) + 0.5), int(max(ys) + 0.5))
            out.append((area, text, float(score)))
        return out


OCR_MODEL = OcrModel()
