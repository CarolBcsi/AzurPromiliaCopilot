import cv2
import numpy as np

from module.ocr.ocr import DigitCounter


class MaterialCounter(DigitCounter):
    """
    The `owned/needed` counter under a material icon of the cooking pot, e.g. "72/4".

    The digits are grey, the owned part turns red when it is not enough. Read on
    the whole fixed area the small slash comes back as a digit ("9/4" -> "974",
    "76/4" -> "7674"), so the ink is cut out tightly and binarized first.
    """

    def pre_process(self, image):
        r, g, b = [image[:, :, i].astype(np.int16) for i in range(3)]
        red = (r - g > 50) & (r - b > 30)
        dark = image.max(axis=2) < 170
        ink = red | dark
        ys, xs = np.where(ink)
        if not len(xs):
            return image
        x1, x2, y1, y2 = xs.min(), xs.max() + 1, ys.min(), ys.max() + 1
        ink = ink[y1:y2, x1:x2]
        out = np.where(ink, 0, 255).astype(np.uint8)
        # A 2 px margin, no scaling: wider margins or an upscale bring the "9/4" -> "914" misread back
        out = cv2.copyMakeBorder(out, 2, 2, 2, 2, cv2.BORDER_CONSTANT, value=255)
        return cv2.cvtColor(out, cv2.COLOR_GRAY2RGB)
