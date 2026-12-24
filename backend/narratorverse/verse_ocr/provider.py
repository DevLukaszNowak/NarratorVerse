"""VerseOCR as an engine of the pipeline."""
from dataclasses import dataclass
from pathlib import Path
from threading import RLock
from time import monotonic

import cv2
import numpy

from game_optimization_linux.models.narrator import OcrResult

from .tracker import Phrase, SubtitleTracker

VERSE_OCR_ID = 'verse-ocr'
MODELS = Path('/app/share/narratorverse/verse/ocr')
EDGE = .25
LANGUAGES = frozenset(('en', 'pl', 'es'))
COLOURS = {'rgb888': (3, None), 'rgba8888': (4, cv2.COLOR_RGBA2RGB), 'bgr888': (3, cv2.COLOR_BGR2RGB),
           'bgra8888': (4, cv2.COLOR_BGRA2RGB), 'gray8': (1, cv2.COLOR_GRAY2RGB)}


@dataclass(frozen=True, slots=True)
class Glance:
    phrase: Phrase | None
    elapsed_ms: float
    guess: str
    cut: bool


def picture(frame):
    channels, conversion = COLOURS[frame.pixel_format.casefold()]
    rows = numpy.frombuffer(frame.pixels, numpy.uint8)[:frame.stride * frame.height].reshape(frame.height, frame.stride)
    image = rows[:, :frame.width * channels].reshape(frame.height, frame.width, channels)
    return numpy.ascontiguousarray(image) if conversion is None else cv2.cvtColor(image, conversion)


def inside(rows, width, span):
    """Rows that belong to the region; a row cut by its edge waits for a wider picture."""
    left, right, more_left, more_right = span
    whole = [row for row in rows if left <= (row[0] + row[2]) / 2 <= right]
    kept = [row for row in whole if not (more_left and row[0] < EDGE * (row[3] - row[1])
                                         or more_right and row[2] > width - EDGE * (row[3] - row[1]))]
    return kept, len(kept) < len(whole)


class VerseOcrProvider:
    provider_id = VERSE_OCR_ID

    def __init__(self, models=MODELS):
        self.models = Path(models)
        self._reader = None
        self._lock = RLock()

    @property
    def available(self):
        return all((self.models / name).is_file() for name in ('finder.onnx', 'reader.onnx'))

    def language_available(self, language):
        return language in LANGUAGES and self.available

    def prepare(self, language=''):
        with self._lock:
            if self._reader is None:
                from .reader import SubtitleReader
                self._reader = SubtitleReader(self.models)
            return self._reader

    def follow(self, tracker, frame, span):
        started = monotonic()
        reader, image = self.prepare(), picture(frame)
        rows, cut = inside(reader.find(image, frame.screen_height or frame.height), frame.width, span)
        phrase = tracker.observe(frame.timestamp_monotonic, image, rows, reader.read)
        return Glance(phrase, (monotonic() - started) * 1000, tracker.guess, cut)

    def recognize(self, frame, *, language=''):
        started = monotonic()
        reader, image = self.prepare(), picture(frame)
        readings = [reader.read(image, box) for box in reader.find(image, frame.screen_height or frame.height)]
        readings = [reading for reading in readings if reading.text]
        text = '\n'.join(reading.text for reading in readings)
        confidence = min((reading.confidence for reading in readings), default=None)
        return OcrResult(text, confidence, self.provider_id, (monotonic() - started) * 1000, raw_text=text, filtered_text=text)

    def cancel(self):
        pass

    def close(self):
        with self._lock:
            self._reader = None
