from dataclasses import dataclass
from functools import lru_cache

from PySide6.QtCore import Qt
from PySide6.QtGui import QImage

from game_optimization_linux.services.narrator_ink import BRIGHT, DIMMED, InkChannels, InkLevel, choose_level, ink, packed
from game_optimization_linux.services.narrator_ocr import TesseractOcrProvider

MIN_TEXT_CELLS = 16
CELL_INK = 32
BLOCK_COLUMNS = 8
BLOCK_ROWS = 7
BLOCK_CELLS = 10
FRESH_CELLS = 9
TYPED_MIN_CELLS = 4
TYPED_CELLS = 110
TYPED_ROWS = 14


@dataclass(frozen=True, slots=True)
class TextMask:
    columns: int
    rows: int
    bits: int
    level: InkLevel

    @property
    def cells(self):
        return self.bits.bit_count()

    def comparable(self, other):
        return other is not None and (self.columns, self.rows) == (other.columns, other.rows)

    def common(self, other):
        return TextMask(self.columns, self.rows, self.bits & other.bits, self.level)

    def area(self, boxes):
        if not boxes:
            return (1 << (self.columns * self.rows)) - 1
        area = 0
        for left, top, right, bottom in boxes:
            first, last = int(left * self.columns), min(self.columns, int(right * self.columns) + 1)
            line = ((1 << max(0, last - first)) - 1) << (self.columns - last)
            for row in range(int(top * self.rows), min(self.rows, int(bottom * self.rows) + 1)):
                area |= line << (self.columns * (self.rows - 1 - row))
        return area

    def within(self, area):
        """Only the ink of recognized words, without the scenery behind them."""
        return TextMask(self.columns, self.rows, self.bits & area, self.level)

    def coverage(self, current):
        """Share of this text still visible in the current frame."""
        return (self.bits & current.bits).bit_count() / max(1, self.cells)

    def freshest_block(self, current):
        """Largest cluster of new ink, as left by an added word rather than by a noisy background."""
        fresh = current.bits & ~self.bits
        return max(((fresh & block).bit_count() for block in _blocks(self.columns, self.rows)), default=0)

    def written_at(self, current):
        """Row and column of a letter or two added after the ink of their row, None for any other change."""
        fresh = current.bits & ~self.bits
        if not TYPED_MIN_CELLS <= fresh.bit_count() <= TYPED_CELLS:
            return None
        rows = [row for row in range(self.rows) if self._row(fresh, row)]
        old = [self._row(self.bits, row) for row in range(rows[0], rows[-1] + 1)]
        new = [self._row(fresh, row) for row in rows]
        first = self.columns - max(row.bit_length() for row in new)
        last = max((self.columns - _lowest(row) for row in old if row), default=0)
        height = rows[-1] - rows[0]
        return (rows[-1], first) if first >= last - 2 and height <= TYPED_ROWS else None

    def _row(self, bits, row):
        return bits >> (self.columns * (self.rows - 1 - row)) & ((1 << self.columns) - 1)

    def weakest_block(self, current):
        """A changed word can hide behind an unchanged rest of the line."""
        weakest = 1.0
        for block in _blocks(self.columns, self.rows):
            expected = self.bits & block
            count = expected.bit_count()
            if count >= BLOCK_CELLS:
                weakest = min(weakest, (expected & current.bits).bit_count() / count)
        return weakest


def _lowest(bits):
    return (bits & -bits).bit_length() - 1


def _follows(previous, place):
    return place[1] >= previous[1] or place[0] > previous[0] + 2


@lru_cache(maxsize=8)
def _blocks(columns, rows):
    blocks = []
    for top in range(0, rows, BLOCK_ROWS):
        height = min(BLOCK_ROWS, rows - top)
        for left in range(0, columns, BLOCK_COLUMNS):
            width = min(BLOCK_COLUMNS, columns - left)
            line = ((1 << width) - 1) << (columns - left - width)
            blocks.append(sum(line << (columns * (rows - 1 - row)) for row in range(top, top + height)))
    return tuple(blocks)


class TextMaskReader:
    def read(self, frame, screen_height):
        level, _, found = choose_level(frame, self._luma(frame), screen_height=screen_height)
        return self._pool(found, frame, screen_height, level or BRIGHT)

    def read_at(self, frame, screen_height, level):
        pixels = InkChannels(frame, self._luma(frame)).pixels(level)
        return self._pool(ink(pixels, frame.width, frame.height, level, screen_height), frame, screen_height, level)

    @staticmethod
    def _luma(frame):
        return packed(TesseractOcrProvider._frame_image(frame).convertToFormat(QImage.Format.Format_Grayscale8))

    @staticmethod
    def _pool(found, frame, screen_height, level):
        cell = max(2, round(screen_height / 270))
        columns, rows = max(1, frame.width // cell), max(1, frame.height // cell)
        pooled = QImage(found, frame.width, frame.height, frame.width, QImage.Format.Format_Grayscale8).scaled(
            columns, rows, Qt.AspectRatioMode.IgnoreAspectRatio, Qt.TransformationMode.SmoothTransformation)
        return TextMask(columns, rows, int(packed(pooled).translate(_INK_DIGITS), 2), level)


_INK_DIGITS = bytes(49 if value >= CELL_INK else 48 for value in range(256))


SAME_COVERAGE = 0.85
SAME_BLOCK = 0.55
MAX_AREA_INK = 1.6
PARTIAL_COVERAGE = 0.60
PARTIAL_SIMILARITY = 0.72
STILL_COVERAGE = 0.93
BUSY_INTERVAL = 0.16
IDLE_PROBE = 0.5
SHOWN_PROBE = 1.0
TYPING_PAUSE = 0.35
TYPING_LIMIT = 6.0
DRIFT_INTERVAL = 0.3
UNSETTLED_READINGS = 12


class SubtitlePresence:
    """Tracks whether the subtitle on screen is still the one that was read."""

    def __init__(self):
        self._reader = TextMaskReader()
        self.reset()

    def reset(self):
        self.current = None
        self._previous = None
        self._shown = None
        self._area = 0
        self._shown_frames = 0
        self._misses = 0
        self._held = False
        self._faded = 0
        self._read = None
        self._read_at = None
        self._read_text = False
        self._typed = []
        self._typing_since = None
        self._repeats = 0
        self._unsettled = 0

    def observe(self, frame, screen_height):
        self._previous, self.current = self.current, self._reader.read(frame, screen_height)
        self._watch_typing(frame.timestamp_monotonic)
        if self._shown is not None:
            seen = self._seen(frame, screen_height)
            if self._visible(seen):
                self._misses = 0
                self._faded = 0 if self._faded < 2 else self._faded
                if self._shown_frames < 4:
                    self._shown = self._shown.common(seen)
                    self._shown_frames += 1
            else:
                self._misses += 1
                partial = self._shown.comparable(seen) and self._shown.coverage(seen) >= PARTIAL_COVERAGE
                self._faded = 0 if partial and self._faded < 2 else self._faded + 1
                self._held = self._held and self._misses < 2
        return self.current

    def _seen(self, frame, screen_height):
        """A line that dims or fades out keeps its shape at the lower brightness."""
        if self._visible(self.current) or self.current.level is DIMMED:
            return self.current
        return self._reader.read_at(frame, screen_height, DIMMED)

    def _visible(self, mask):
        """Scenery that fills the whole area covers any letters, so the ink there must also stay letter-like."""
        return self._same(self._shown, mask) and mask.within(self._area).cells <= MAX_AREA_INK * self._shown.cells

    @staticmethod
    def _same(reference, mask):
        return (reference.comparable(mask) and reference.cells >= MIN_TEXT_CELLS
                and reference.coverage(mask) >= SAME_COVERAGE and reference.weakest_block(mask) >= SAME_BLOCK)

    @staticmethod
    def _still(reference, mask):
        return (reference is not None and reference.comparable(mask) and reference.cells >= MIN_TEXT_CELLS
                and reference.coverage(mask) >= STILL_COVERAGE and mask.coverage(reference) >= STILL_COVERAGE
                and reference.freshest_block(mask) < FRESH_CELLS)

    def decide(self, at, *, confirming, candidate):
        """Why this frame needs OCR, or an empty string when it cannot say anything new."""
        mask = self.current
        elapsed = None if self._read_at is None else at - self._read_at
        if elapsed is None or elapsed < 0:
            return "initial_probe"
        if self._typing(at):
            return ""
        if candidate:
            return "text_confirmation" if self._unsettled < UNSETTLED_READINGS or elapsed >= DRIFT_INTERVAL else ""
        if self._shown is not None and self._held and self._visible(mask) \
                and self._read is not None and self._read.freshest_block(mask) < FRESH_CELLS:
            return "periodic_probe" if elapsed >= SHOWN_PROBE else ""
        blank = mask.cells < MIN_TEXT_CELLS
        if self._read is not None and (self._still(self._read, mask) or (blank and self._read.cells < MIN_TEXT_CELLS)):
            if elapsed >= (BUSY_INTERVAL if confirming else IDLE_PROBE):
                return "text_confirmation" if confirming else "periodic_probe"
            return ""
        if not self._read_text and elapsed < BUSY_INTERVAL:
            return ""
        if mask.level is DIMMED and not self._steady(mask) and elapsed < IDLE_PROBE:
            return ""
        if self._repeats > 1 and elapsed < DRIFT_INTERVAL and self._drifting(mask):
            return ""
        return "localized_change"

    def _drifting(self, mask):
        """A scrolling or dimming line differs a little on every frame, a new line differs at once."""
        return (self._previous is not None and self._previous.comparable(mask)
                and self._previous.coverage(mask) >= SAME_COVERAGE and mask.coverage(self._previous) >= SAME_COVERAGE)

    def _watch_typing(self, at):
        """Letters that keep appearing to the right of the previous ones are a line still being written."""
        self._typed = [event for event in self._typed if at - event[0] <= TYPING_PAUSE]
        if not self._typed:
            self._typing_since = None
        if (self._previous is None or not self._previous.comparable(self.current) or self._previous.cells < FRESH_CELLS // 2
                or self._previous.coverage(self.current) < SAME_COVERAGE):
            return
        place = self._previous.written_at(self.current)
        if place is None:
            return
        if self._typed and not _follows(self._typed[-1][1], place):
            self._typed = []
        self._typed.append((at, place))
        if self._typing_since is None:
            self._typing_since = at

    def _typing(self, at):
        return len(self._typed) > 1 and at - self._typing_since <= TYPING_LIMIT

    def _steady(self, mask):
        """Dim scenery resembles dim letters, but only letters stay in place while the picture moves."""
        return self._previous is not None and self._previous.comparable(mask) and self._previous.coverage(mask) >= SAME_COVERAGE

    def reading_started(self, mask, at):
        self._read, self._read_at = mask, at

    def reading_finished(self, *, credible):
        self._read_text = credible

    def reading_judged(self, *, repeated, pending):
        self._repeats = self._repeats + 1 if repeated else 0
        self._unsettled = self._unsettled + 1 if pending else 0

    @staticmethod
    def confirms(mask, other, boxes):
        text = mask.within(mask.area(boxes))
        return (text.comparable(other) and text.cells >= MIN_TEXT_CELLS and text.coverage(other) >= STILL_COVERAGE
                and mask.freshest_block(other) < FRESH_CELLS and other.freshest_block(text) < FRESH_CELLS)

    def accepted(self, mask, boxes):
        self._area = mask.area(boxes)
        mask = mask.within(self._area)
        self._shown, self._shown_frames, self._misses, self._faded, self._held = mask, 0, 0, 0, True

    def required_similarity(self, mask):
        """How close a new reading must be to count as a correction of the visible line; None when it is another line."""
        if self._shown is None:
            return None
        if self._held and self._visible(mask):
            return 0.0
        return PARTIAL_SIMILARITY if self._faded < 2 else None

    @property
    def blank(self):
        return self.current is not None and self.current.cells < MIN_TEXT_CELLS

    def rested(self, at):
        return self._read_at is None or at - self._read_at >= BUSY_INTERVAL

    def ended(self):
        self._shown, self._held = None, False
