import re
from dataclasses import dataclass
from pathlib import Path

import cv2
import numpy as np
import onnxruntime

SCREEN = 540
LINE_HEIGHT = 40
CORE = .42
SIGNS = " .,!?-:;'\"()[]&%$€#/+*=@°¿¡♪_<>~"
LETTERS = 'abcdefghijklmnopqrstuvwxyz'
POLISH, SPANISH = 'ąćęłńóśźż', 'áéíñóúü'
CHARSET = ''.join(dict.fromkeys(SIGNS + '0123456789' + LETTERS + LETTERS.upper() + POLISH + POLISH.upper() + SPANISH + SPANISH.upper()))

CONSONANT = '[bcdfghjkmnprstvwxz]'
LONE_I = re.compile(r"(?<![\w'’])l(?=['’](?:m|ll|d|ve)\b|\s+[a-z])")
CAPITAL_AT_START = re.compile(rf'(^|[.!?…] +)([-–"„]? ?)l(?={CONSONANT}|l[a-z])')
SMALL_INSIDE = re.compile(r'(?<=[a-ząćęłńóśźż])I(?=[a-ząćęłńóśźż])')


@dataclass(frozen=True, slots=True)
class Reading:
    text: str
    chances: tuple[float, ...]

    @property
    def confidence(self):
        return sum(self.chances) / len(self.chances) if self.chances else 0.

    @property
    def weakest(self):
        return min((chance for char, chance in zip(self.text, self.chances) if char.isalnum()), default=0.)


class SubtitleReader:
    def __init__(self, folder, threads=1):
        options = onnxruntime.SessionOptions()
        options.intra_op_num_threads, options.inter_op_num_threads = threads, 1
        options.add_session_config_entry('session.intra_op.allow_spinning', '0')
        load = lambda name: onnxruntime.InferenceSession(str(Path(folder) / name), options, providers=['CPUExecutionProvider'])
        self.finder, self.reader = load('finder.onnx'), load('reader.onnx')

    def find(self, image, screen_height):
        scale = SCREEN / screen_height
        height, width = max(8, round(image.shape[0] * scale)), max(8, round(image.shape[1] * scale))
        small = cv2.resize(image, (width, height), interpolation=cv2.INTER_AREA if scale < 1 else cv2.INTER_LINEAR)
        small = cv2.copyMakeBorder(small, 0, -height % 8, 0, -width % 8, cv2.BORDER_REPLICATE)
        core, body = self.finder.run(None, {'image': small[None]})[0][0]
        across, down = image.shape[1] / width * 2, image.shape[0] / height * 2
        return [(x0 * across, y0 * down, x1 * across, y1 * down) for x0, y0, x1, y1 in find_rows(core, body)]

    def read(self, image, box):
        x0, y0, x1, y1 = box
        tall = y1 - y0
        height, width = image.shape[:2]
        top, bottom = max(0, round(y0 - tall * .08)), min(height, round(y1 + tall * .08))
        left, right = max(0, round(x0 - tall * .3)), min(width, round(x1 + tall * .3))
        part = image[top:bottom, left:right]
        if part.shape[0] < 4 or part.shape[1] < 4:
            return Reading('', ())
        wide = max(16, round(part.shape[1] * LINE_HEIGHT / part.shape[0]))
        line = cv2.resize(part, (wide, LINE_HEIGHT), interpolation=cv2.INTER_AREA if part.shape[0] > LINE_HEIGHT else cv2.INTER_LINEAR)
        line = cv2.copyMakeBorder(line, 0, 0, 0, 8 + -wide % 32, cv2.BORDER_REPLICATE)
        return decode(self.reader.run(None, {'image': line[None]})[0][0])


def decode(scores):
    best, chances = scores.argmax(1), scores.max(1)
    text, strength, last = [], [], 0
    for value, chance in zip(best.tolist(), chances.tolist()):
        if value and value == last:
            strength[-1] = max(strength[-1], chance)
        elif value:
            text.append(CHARSET[value - 1])
            strength.append(chance)
        last = value
    start = next((i for i, c in enumerate(text) if c != ' '), len(text))
    end = next((i for i in range(len(text), start, -1) if text[i - 1] != ' '), start)
    return Reading(tell_i_from_l(''.join(text[start:end])), tuple(strength[start:end]))


def tell_i_from_l(text):
    """Many fonts draw both letters the same way; the word around tells which one it is."""
    return SMALL_INSIDE.sub('l', CAPITAL_AT_START.sub(r'\1\2I', LONE_I.sub('I', text)))


def find_rows(core, body, threshold=.5):
    active = (core > threshold).astype(np.uint8)
    count, labels = cv2.connectedComponents(cv2.dilate(active, np.ones((1, 9), np.uint8)), connectivity=4)
    parts = []
    for index in range(1, count):
        where = (active > 0) & (labels == index)
        if where.sum() < 6:
            continue
        columns = np.flatnonzero(where.any(0))
        x0, x1 = int(columns[0]), int(columns[-1]) + 1
        weight = where.sum(1)
        centre = float((weight * np.arange(len(weight))).sum() / weight.sum() + .5)
        reach = 1.6 * float(weight.sum()) / len(columns) / CORE
        profile = body[:, x0:x1].mean(1)
        level = .5 * profile[int(centre)]
        up = down = int(centre)
        while up > 0 and profile[up - 1] > level and centre - up < reach:
            up -= 1
        while down < len(profile) and profile[down] > level and down - centre < reach:
            down += 1
        parts.append([x0, up, x1, down])
    rows = []
    for part in sorted(parts, key=lambda p: p[1] + p[3]):
        for row in rows:
            overlap = min(part[3], row[3]) - max(part[1], row[1])
            tall = min(part[3] - part[1], row[3] - row[1])
            if overlap > .6 * tall and max(part[0], row[0]) - min(part[2], row[2]) < 2.2 * tall:
                row[:] = min(part[0], row[0]), min(part[1], row[1]), max(part[2], row[2]), max(part[3], row[3])
                break
        else:
            rows.append(part)
    return sorted(rows, key=lambda row: row[1])
