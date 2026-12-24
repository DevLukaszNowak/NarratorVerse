"""Notices subtitles that continue outside the selected region."""
import numpy
from PySide6.QtGui import QImage

from game_optimization_linux.models.narrator import NormalizedRect
from game_optimization_linux.services.narrator_ink import choose_level, packed, text_lines
from game_optimization_linux.services.narrator_ocr import TesseractOcrProvider
from game_optimization_linux.services.narrator_pipeline import crop_frame

MARGIN_X = 0.06
MARGIN_Y = 0.05
NEEDED_LINES = {'above': 2, 'below': 2, 'left': 3, 'right': 3}
CHECK_INTERVAL = 1.5


def cut_side(frame, region, sides=tuple(NEEDED_LINES)):
    """Side of the region behind which the subtitle goes on, with the size of the part left out."""
    x, y = max(0.0, region.x - MARGIN_X), max(0.0, region.y - MARGIN_Y)
    wider = NormalizedRect(x, y, min(0.999, region.x + region.width + MARGIN_X) - x, min(0.999, region.y + region.height + MARGIN_Y) - y)
    crop = crop_frame(frame, wider)
    screen_height = crop.screen_height
    luma = packed(TesseractOcrProvider._frame_image(crop).convertToFormat(QImage.Format.Format_Grayscale8))
    _, _, found = choose_level(crop, luma, screen_height=screen_height)
    lines = text_lines(numpy.frombuffer(found, numpy.uint8).reshape(crop.height, crop.width), screen_height)
    scale = screen_height / (frame.screen_height or frame.height)
    screen_width, screen_rows = frame.width * scale, frame.height * scale
    first_x, first_y = (region.x - x) * screen_width, (region.y - y) * screen_rows
    last_x, last_y = first_x + region.width * screen_width, first_y + region.height * screen_rows
    inside = [line for line in lines if line[1] >= first_y - 2 and line[3] <= last_y + 2 and line[2] > first_x and line[0] < last_x]
    for left, top, right, bottom in inside:
        high = bottom - top
        long = right - left >= 6 * high
        if long and 'left' in sides and left < first_x - high / 2:
            return 'left', round(right - left)
        if long and 'right' in sides and right > last_x + high / 2:
            return 'right', round(right - left)
        for other in lines:
            if other in inside or not 0.6 <= (other[3] - other[1]) / high <= 1.6 or other[2] <= left or other[0] >= right:
                continue
            if bottom <= other[1] + high / 4 and other[1] - bottom <= 1.2 * high:
                return 'below', other[2] - other[0]
            if other[3] <= top + high / 4 and top - other[3] <= 1.2 * high:
                return 'above', other[2] - other[0]
    return None


class RegionWatch:
    sides = tuple(NEEDED_LINES)

    def __init__(self):
        self.reset()

    def reset(self):
        self.side = ''
        self._text = ''
        self._checked_at = None
        self._sizes = {}

    def observe(self, frame, region, text, now):
        if self.side or not text or text == self._text or self._checked_at is not None and now - self._checked_at < CHECK_INTERVAL:
            return
        self._text, self._checked_at = text, now
        cut = cut_side(frame, region, self.sides)
        if cut is None:
            return
        side, size = cut
        sizes = self._sizes.setdefault(side, [])
        if all(abs(size - known) > 0.01 * frame.height for known in sizes):
            sizes.append(size)
        if len(sizes) >= NEEDED_LINES[side]:
            self.side = side
