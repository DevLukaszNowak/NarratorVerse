"""Finds subtitle ink by brightness next to a dark outline, for bright, dimmed and coloured text."""
from dataclasses import dataclass

import cv2
import numpy
from PySide6.QtGui import QImage

MIN_INK_FRACTION = 0.0012
MAX_INK_FRACTION = 0.2
SPARSE_INK_FRACTION = 0.012
BRIGHT_SCENE_FRACTION = 0.3
OUTLINE_BLOCK = 0.029
OUTLINE_DEPTH = 12
SAME_BRIGHTNESS = 32
WORD_GAP = 0.018
STROKE_CONTRAST = 35
VIVID = 35
WORD_DENSITY = (0.06, 0.45)
PLAIN_CONTRAST = 40
PLAIN_GAIN = 1.6
PANEL_FILL = 0.9
MAX_ENCLOSED = 0.5
PANEL_SHARE = 0.08
PANEL_SHADES = 31

cv2.setNumThreads(1)


@dataclass(frozen=True, slots=True)
class InkLevel:
    threshold: int
    dark: int
    brightest_channel: bool = False


BRIGHT = InkLevel(190, 110)
COLOURED = InkLevel(190, 110, True)
DIMMED = InkLevel(70, 0, True)
PLAIN = InkLevel(190, 0)
DARK = InkLevel(85, 160)


def outline_mask(
    pixels: bytes,
    width: int,
    height: int,
    *,
    threshold: int,
    dark_level: int,
    radius: int,
) -> bytes:
    """255 where pixel >= threshold and a pixel <= dark_level lies within
    the (2*radius+1)^2 square around it, else 0.

    Each pixel becomes one 0/1 byte of a big
    integer, so the square dilation of the dark map is a few byte shifts
    and ORs (horizontal, then vertical). Rows are padded with ``radius``
    zero bytes on both sides so horizontal shifts never cross into the
    neighbouring row.
    """
    if width <= 0 or height <= 0:
        return b""
    radius = max(0, radius)
    padded_width = width + 2 * radius
    total = padded_width * height
    full = (1 << (8 * total)) - 1
    pad = bytes(radius)
    dark = pixels.translate(
        bytes(1 if value <= dark_level else 0 for value in range(256))
    )
    dark_value = int.from_bytes(
        b"".join(
            pad + dark[row * width : (row + 1) * width] + pad
            for row in range(height)
        ),
        "big",
    )
    horizontal = dark_value
    for shift in range(1, radius + 1):
        horizontal |= (dark_value << (8 * shift)) | (dark_value >> (8 * shift))
    horizontal &= full
    dilated = horizontal
    for shift in range(1, radius + 1):
        step = 8 * padded_width * shift
        dilated |= (horizontal << step) | (horizontal >> step)
    dilated_bytes = (dilated & full).to_bytes(total, "big")
    near_dark = b"".join(
        dilated_bytes[row * padded_width + radius : row * padded_width + radius + width]
        for row in range(height)
    )
    bright = pixels.translate(
        bytes(1 if value >= threshold else 0 for value in range(256))
    )
    count = width * height
    text = (int.from_bytes(bright, "big") & int.from_bytes(near_dark, "big")).to_bytes(
        count, "big"
    )
    return text.translate(bytes(255 if value else 0 for value in range(256)))


def enclosed_ink(pixels, width, height, threshold, screen_height):
    """Letters of any brightness, as shapes of one brightness closed in by a darker outline."""
    image = numpy.frombuffer(pixels, numpy.uint8).reshape(height, width)
    block = max(9, round(screen_height * OUTLINE_BLOCK)) | 1
    surroundings = cv2.boxFilter(image, -1, (block, block))
    opened = (cv2.subtract(surroundings, image) <= OUTLINE_DEPTH).astype(numpy.uint8)
    count, labels, stats, _ = cv2.connectedComponentsWithStats(opened, connectivity=4)
    left, top, wide, high, area = stats.T
    letters = ((high >= screen_height * 0.004) & (high <= screen_height * 0.06) & (wide <= screen_height * 0.085) & (area >= 6)
               & (left > 0) & (top > 0) & (left + wide < width) & (top + high < height))
    letters[0] = False
    brightness = numpy.bincount(labels.ravel(), weights=image.ravel(), minlength=count) / numpy.maximum(1, area)
    letters &= brightness >= threshold
    tall = letters & (high >= screen_height * 0.011)
    if not tall.any():
        return bytes(width * height)
    shares = numpy.bincount(brightness[tall].astype(int), weights=area[tall], minlength=256)
    typical = numpy.convolve(shares, numpy.ones(31), "same").argmax()
    letters &= numpy.abs(brightness - typical) <= SAME_BRIGHTNESS
    return (letters[labels] * numpy.uint8(255)).tobytes()


def with_coloured_words(found, colours, screen_height):
    """Adds words of another colour to a bright line, such as a target named in red or green."""
    if colours is None:
        return found
    height, width = colours.shape[:2]
    letters = numpy.frombuffer(found, numpy.uint8).reshape(height, width)
    reach = round(screen_height * WORD_GAP)
    joined = cv2.morphologyEx(letters, cv2.MORPH_CLOSE, numpy.ones((1, reach), numpy.uint8), borderType=cv2.BORDER_CONSTANT, borderValue=0)
    _, _, boxes, _ = cv2.connectedComponentsWithStats(joined, connectivity=8)
    result = letters.copy()
    for left, top, wide, high, _ in boxes[1:]:
        if wide < 1.5 * high or not 0.011 * screen_height <= high <= 0.05 * screen_height:
            continue
        first, last = max(0, top - high // 4), min(height, top + high + high // 4)
        band = colours[first:last]
        brightest = band.max(2)
        colour = brightest - band.min(2)
        stroke = numpy.ones((max(5, high // 2) | 1,) * 2, numpy.uint8)
        raised = cv2.max(cv2.morphologyEx(brightest, cv2.MORPH_TOPHAT, stroke), cv2.morphologyEx(colour, cv2.MORPH_TOPHAT, stroke))
        strokes = (raised >= STROKE_CONTRAST) & (cv2.blur(colour, (5, 5)) >= VIVID)
        columns = numpy.count_nonzero(strokes[high // 4:], axis=0) >= max(2, high // 10)
        for edge, step in ((left + wide, 1), (left - 1, -1)):
            ahead = columns[edge:] if step > 0 else columns[edge::-1] if edge >= 0 else columns[:0]
            inked = numpy.flatnonzero(ahead)
            stops = numpy.flatnonzero(numpy.diff(inked, prepend=-1) > reach)
            inked = inked[:stops[0]] if len(stops) else inked
            if len(inked) < 1.2 * high:
                continue
            until = inked[-1] + 2
            word = slice(edge, edge + until) if step > 0 else slice(max(0, edge - until), edge + 1)
            if WORD_DENSITY[0] <= strokes[:, word].mean() <= WORD_DENSITY[1]:
                result[first:last, word] |= (raised[:, word] >= STROKE_CONTRAST) * numpy.uint8(255)
    return result.tobytes()


def text_lines(letters, screen_height):
    reach = round(screen_height * WORD_GAP)
    joined = cv2.morphologyEx(letters, cv2.MORPH_CLOSE, numpy.ones((1, reach), numpy.uint8), borderType=cv2.BORDER_CONSTANT, borderValue=0)
    _, _, boxes, _ = cv2.connectedComponentsWithStats(joined, connectivity=8)
    lines = []
    for left, top, wide, high, _ in boxes[1:].tolist():
        if not 0.012 * screen_height <= high <= 0.05 * screen_height or wide < 2.5 * high:
            continue
        columns = letters[top:top + high, left:left + wide].any(0).astype(numpy.int8)
        if numpy.count_nonzero(numpy.diff(columns, prepend=0) == 1) >= max(4, 0.6 * wide / high):
            lines.append((left, top, left + wide, top + high))
    return lines


def plain_ink(pixels, width, height, screen_height):
    """Bright letters without an outline, thinner than anything else that bright."""
    image = numpy.frombuffer(pixels, numpy.uint8).reshape(height, width)
    size = max(9, round(screen_height * 0.012)) | 1
    raised = cv2.morphologyEx(image, cv2.MORPH_TOPHAT, numpy.ones((size, size), numpy.uint8))
    return (((raised >= PLAIN_CONTRAST) & (image >= PLAIN.threshold)) * numpy.uint8(255)).tobytes()


def _enclosed(area):
    """Pixels shut off from the edge: little for plain letters, their whole body for outlined ones."""
    count, labels, stats, _ = cv2.connectedComponentsWithStats(area.astype(numpy.uint8), connectivity=4)
    left, top, wide, high, size = stats[1:].T
    shut = (left > 0) & (top > 0) & (left + wide < area.shape[1]) & (top + high < area.shape[0])
    return int(size[shut].sum())


def dark_ink(pixels, width, height, screen_height):
    """Dark letters on a light box."""
    image = numpy.frombuffer(pixels, numpy.uint8).reshape(height, width)
    shares = numpy.convolve(numpy.bincount(image.ravel(), minlength=256)[DARK.dark:], numpy.ones(PANEL_SHADES), "same")
    light = (numpy.abs(image.astype(numpy.int16) - DARK.dark - int(shares.argmax())) <= PANEL_SHADES // 2).astype(numpy.uint8)
    size = round(screen_height * 0.012) | 1
    count, labels, stats, _ = cv2.connectedComponentsWithStats(cv2.morphologyEx(light, cv2.MORPH_CLOSE, numpy.ones((size, size), numpy.uint8)), connectivity=4)
    result = numpy.zeros_like(image)
    for index in range(1, count):
        left, top, wide, high, area = stats[index]
        if high < 0.02 * screen_height or wide < 2 * high or area < PANEL_FILL * wide * high:
            continue
        inside = (slice(top, top + high), slice(left, left + wide))
        letters = (image[inside] <= DARK.threshold) & (labels[inside] == index)
        if _enclosed(~letters) <= MAX_ENCLOSED * numpy.count_nonzero(letters):
            result[inside] = letters * numpy.uint8(255)
    return result.tobytes()


def is_text(found, width, height, screen_height):
    """Whether most of the ink lies in lines of separate letters."""
    letters = numpy.frombuffer(found, numpy.uint8).reshape(height, width)
    ink_count = numpy.count_nonzero(letters)
    in_lines = sum(numpy.count_nonzero(letters[top:bottom, left:right]) for left, top, right, bottom in text_lines(letters, screen_height))
    return ink_count >= MIN_INK_FRACTION * width * height and in_lines >= 0.6 * ink_count


def ink(pixels, width, height, level, screen_height):
    if level is DIMMED:
        return enclosed_ink(pixels, width, height, level.threshold, screen_height)
    if level is PLAIN:
        return plain_ink(pixels, width, height, screen_height)
    if level is DARK:
        return dark_ink(pixels, width, height, screen_height)
    return outline_mask(pixels, width, height, threshold=level.threshold, dark_level=level.dark, radius=2)


def packed(image):
    width, height, stride = image.width(), image.height(), image.bytesPerLine()
    source = bytes(image.constBits())
    if stride == width:
        return source[:width * height]
    return b"".join(source[row * stride:row * stride + width] for row in range(height))


class InkChannels:
    """Luma hides saturated blue or red letters; their brightest channel does not."""

    def __init__(self, frame, luma):
        self._frame, self._luma, self._brightest = frame, luma, None

    def pixels(self, level):
        if not level.brightest_channel or self._frame.pixel_format.casefold() == "gray8":
            return self._luma
        if self._brightest is None:
            self._brightest = self.colours().max(2).tobytes()
        return self._brightest

    def colours(self):
        frame = self._frame
        if frame.pixel_format.casefold() == "gray8":
            return None
        channels = 4 if frame.pixel_format.casefold().endswith("a8888") else 3
        rows = numpy.frombuffer(frame.pixels, numpy.uint8, frame.stride * frame.height).reshape(frame.height, frame.stride)
        return rows[:, :frame.width * channels].reshape(frame.height, frame.width, channels)[:, :, :3]


def _bright_share(pixels, threshold):
    return float((numpy.frombuffer(pixels, numpy.uint8) >= threshold).mean())


def _bright_letters(letters, pixels, threshold):
    """Part of the letters that is bright itself; bright scenery only outlines grey letters."""
    letters = numpy.frombuffer(letters, numpy.uint8) > 0
    return numpy.count_nonzero(numpy.frombuffer(pixels, numpy.uint8)[letters] >= threshold) / max(1, numpy.count_nonzero(letters))


def choose_level(frame, luma, *, skip=None, screen_height=1080):
    """The first level at which the frame holds a plausible amount of ink, with that ink."""
    channels = InkChannels(frame, luma)
    area = frame.width * frame.height
    dimmed = None

    def read(level):
        found = ink(channels.pixels(level), frame.width, frame.height, level, screen_height)
        return level, channels.pixels(level), found, found.count(255) / area

    if _bright_share(luma, DARK.dark) > PANEL_SHARE:
        dark = read(DARK)
        if is_text(dark[2], frame.width, frame.height, screen_height):
            return dark[:3]
    for level in (BRIGHT, COLOURED):
        if level is skip or (level is COLOURED and frame.pixel_format.casefold() == "gray8"):
            continue
        found = read(level)
        if level is BRIGHT:
            plain = read(PLAIN)
            if plain[3] > PLAIN_GAIN * found[3] and is_text(plain[2], frame.width, frame.height, screen_height):
                return plain[:3]
        if found[3] < MIN_INK_FRACTION or (level is COLOURED and found[3] > MAX_INK_FRACTION):
            continue
        if found[3] < SPARSE_INK_FRACTION or _bright_share(found[1], level.threshold) > BRIGHT_SCENE_FRACTION:
            dimmed = dimmed or read(DIMMED)
            if max(MIN_INK_FRACTION, found[3] / 2) <= dimmed[3] <= MAX_INK_FRACTION and _bright_letters(dimmed[2], found[1], level.threshold) < 0.5:
                if level is not BRIGHT or with_coloured_words(found[2], channels.colours(), screen_height) == found[2]:
                    return dimmed[:3]
        return found[:3]
    dimmed = dimmed or read(DIMMED)
    if MIN_INK_FRACTION <= dimmed[3] <= MAX_INK_FRACTION:
        return dimmed[:3]
    return None, luma, bytes(area)
