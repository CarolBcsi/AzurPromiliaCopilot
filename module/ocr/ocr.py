import re
import time
from datetime import timedelta

import cv2

from alasio.base.image.imfile import crop
from alasio.logger import logger

from module.base.button import ClickButton, get_button
from module.ocr.models import OCR_MODEL


def area_offset(area, offset):
    return (area[0] + offset[0], area[1] + offset[1], area[2] + offset[0], area[3] + offset[1])


def to_halfwidth(text):
    """
    Full-width characters to half-width, the game mixes both in numbers and punctuations
    """
    out = []
    for char in text:
        code = ord(char)
        if code == 0x3000:
            code = 0x20
        elif 0xFF01 <= code <= 0xFF5E:
            code -= 0xFEE0
        out.append(chr(code))
    return ''.join(out)


class BoxedResult:
    def __init__(self, box, ocr_text, score):
        """
        Args:
            box (tuple[int, int, int, int]): (x1, y1, x2, y2) on the screenshot
            ocr_text (str):
            score (float):
        """
        self.box = tuple(int(v) for v in box)
        self.ocr_text = ocr_text
        self.score = score

    def __str__(self):
        return f'BoxedResult(box={self.box}, ocr_text={self.ocr_text!r}, score={self.score:.2f})'

    __repr__ = __str__

    @property
    def button(self):
        return ClickButton(self.box, name=f'OCR_{self.ocr_text}')

    @property
    def center(self):
        return (self.box[0] + self.box[2]) // 2, (self.box[1] + self.box[3]) // 2


class Ocr:
    # Merge results with box distance <= thres
    merge_thres_x = 0
    merge_thres_y = 0

    def __init__(self, button, name=None):
        """
        Args:
            button (Asset | Button | ClickButton | tuple): The area to read, an asset or (x1, y1, x2, y2)
            name (str): Name in logs
        """
        if isinstance(button, tuple):
            self.area = tuple(button)
            self.name = name if name is not None else 'Ocr'
        else:
            button = get_button(button)
            self.area = tuple(button.area)
            self.name = name if name is not None else str(button)

    def pre_process(self, image):
        """
        Args:
            image (np.ndarray): Cropped RGB image

        Returns:
            np.ndarray:
        """
        return image

    def after_process(self, result):
        """
        Args:
            result (str): '第二行'

        Returns:
            str:
        """
        return to_halfwidth(result).strip()

    def format_result(self, result):
        """
        Will be overridden.
        """
        return result

    def _log(self, result, start_time):
        logger.attr(name='%s %ss' % (self.name, float2str(time.time() - start_time)),
                    text=str(result))

    def ocr_single_line(self, image, direct_ocr=False):
        """
        Args:
            image (np.ndarray): Screenshot, or the cropped image if direct_ocr
            direct_ocr (bool): True to skip cropping

        Returns:
            Formatted result of the line
        """
        start_time = time.time()
        if not direct_ocr:
            image = crop(image, self.area, copy=False)
        image = self.pre_process(image)
        text, _ = OCR_MODEL.rec(image)
        result = self.format_result(self.after_process(text))
        self._log(result, start_time)
        return result

    def ocr_multi_lines(self, image_list):
        """
        Args:
            image_list (list[np.ndarray]): Cropped images

        Returns:
            list[tuple[str, float]]: [(text, score), ...]
        """
        start_time = time.time()
        results = []
        for image in image_list:
            text, score = OCR_MODEL.rec(self.pre_process(image))
            results.append((self.after_process(text), score))
        self._log([text for text, _ in results], start_time)
        return results

    def detect_and_ocr(self, image, direct_ocr=False):
        """
        Detect the text boxes in the area and recognize them.
        Much slower than ocr_single_line(), use it when the layout is not fixed.

        Args:
            image (np.ndarray): Screenshot
            direct_ocr (bool): True to ignore `button` attribute and feed the image to OCR model without cropping.

        Returns:
            list[BoxedResult]: Boxes are on the screenshot
        """
        start_time = time.time()
        if not direct_ocr:
            image = crop(image, self.area, copy=False)
        image = self.pre_process(image)
        results = []
        for area, text, score in OCR_MODEL.det_rec(image):
            text = self.after_process(text)
            if not text:
                continue
            if not direct_ocr:
                area = area_offset(area, self.area[:2])
            results.append(BoxedResult(area, text, score))
        results = self.merge_results(results)
        self._log([result.ocr_text for result in results], start_time)
        return results

    def merge_results(self, results):
        """
        Merge boxes on the same line that are close to each other,
        a detector splits a line at wide spaces.
        """
        if not self.merge_thres_x and not self.merge_thres_y:
            return sorted(results, key=lambda r: (r.box[1], r.box[0]))
        results = sorted(results, key=lambda r: (r.box[1], r.box[0]))
        merged = []
        for result in results:
            for prev in merged:
                same_line = abs((prev.box[1] + prev.box[3]) - (result.box[1] + result.box[3])) / 2 \
                            <= max(self.merge_thres_y, (prev.box[3] - prev.box[1]) * 0.5)
                gap = max(result.box[0] - prev.box[2], prev.box[0] - result.box[2])
                if same_line and gap <= self.merge_thres_x:
                    left, right = (prev, result) if prev.box[0] <= result.box[0] else (result, prev)
                    prev.box = (min(prev.box[0], result.box[0]), min(prev.box[1], result.box[1]),
                                max(prev.box[2], result.box[2]), max(prev.box[3], result.box[3]))
                    prev.ocr_text = left.ocr_text + right.ocr_text
                    prev.score = min(prev.score, result.score)
                    break
            else:
                merged.append(result)
        return merged

    def matched_ocr(self, image, keywords, direct_ocr=False):
        """
        Detect and keep the results that contain one of the keywords

        Args:
            image: Screenshot
            keywords (list[str] | str):
            direct_ocr:

        Returns:
            list[BoxedResult]:
        """
        if isinstance(keywords, str):
            keywords = [keywords]
        results = self.detect_and_ocr(image, direct_ocr=direct_ocr)
        return [result for result in results if any(k in result.ocr_text for k in keywords)]


class Digit(Ocr):
    """
    A number, e.g. "2400", "x12", "12,345"
    """

    def format_result(self, result) -> int:
        result = result.replace(',', '').replace('.', '')
        result = result.replace('O', '0').replace('o', '0').replace('l', '1').replace('I', '1')
        res = re.search(r'(\d+)', result)
        if res:
            return int(res.group(1))
        logger.warning(f'No digit found in {result!r}')
        return 0


class DigitCounter(Ocr):
    """
    A counter, e.g. "47/300"
    """

    @classmethod
    def is_format_matched(cls, result) -> bool:
        return '/' in result

    def format_result(self, result) -> "tuple[int, int, int]":
        """
        Do OCR on a counter, such as `14/15`, and returns 14, 1, 15

        Returns:
            tuple[int, int, int]: (current, remain, total), (0, 0, 0) if not a counter
        """
        result = result.replace(',', '').replace(' ', '')
        result = result.replace('O', '0').replace('o', '0').replace('l', '1').replace('I', '1')
        res = re.search(r'(\d+)/(\d+)', result)
        if res:
            current, total = int(res.group(1)), int(res.group(2))
            return current, total - current, total
        logger.warning(f'No digit counter found in {result!r}')
        return 0, 0, 0


class Duration(Ocr):
    """
    A duration, e.g. "18小时5分钟", "05:32", "2天3小时", "01:25:30"
    """

    def format_result(self, result) -> timedelta:
        text = result.replace(' ', '').replace('：', ':')
        res = re.search(r'(\d+):(\d+):(\d+)', text)
        if res:
            return timedelta(hours=int(res.group(1)), minutes=int(res.group(2)), seconds=int(res.group(3)))
        res = re.search(r'(\d+):(\d+)', text)
        if res:
            return timedelta(minutes=int(res.group(1)), seconds=int(res.group(2)))
        days = self._unit(text, r'(\d+)(?:天|d)')
        hours = self._unit(text, r'(\d+)(?:小时|时|h)')
        minutes = self._unit(text, r'(\d+)(?:分钟|分|m)')
        seconds = self._unit(text, r'(\d+)(?:秒|s)')
        if not (days or hours or minutes or seconds):
            logger.warning(f'No duration found in {result!r}')
        return timedelta(days=days, hours=hours, minutes=minutes, seconds=seconds)

    @staticmethod
    def _unit(text, pattern):
        res = re.search(pattern, text)
        return int(res.group(1)) if res else 0


class OcrWhiteLetterOnComplexBackground(Ocr):
    """
    White text on a moving 3D background, keep the bright pixels only
    """
    white_preprocess = True

    def pre_process(self, image):
        if self.white_preprocess:
            gray = cv2.cvtColor(image, cv2.COLOR_RGB2GRAY)
            _, gray = cv2.threshold(gray, 190, 255, cv2.THRESH_BINARY_INV)
            image = cv2.cvtColor(gray, cv2.COLOR_GRAY2RGB)
        return image


def float2str(n, decimal=3):
    return str(round(n, decimal)).ljust(decimal + 2, '0')
