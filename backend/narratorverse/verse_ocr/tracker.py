"""Follows every line on the screen and decides when, and which part of it, to speak."""
import re
import unicodedata
from collections import Counter
from dataclasses import dataclass, field
from difflib import SequenceMatcher
from threading import Lock

from .strokes import KEPT, Strokes

GONE = .25
RESUMED, RESUMED_LONG = .45, 1.
REMEMBERED = 6.
AGAIN = .25
FADING = 1.
GROWING, SLOWEST_GROWTH = .28, 1.5
UNFINISHED, UNFINISHED_SHORT = .2, .5
TOGETHER, AFTER_ABOVE = .3, .7
PATIENCE = 1.
REREAD = .5
GOOD, SHORT_GOOD, WEAK = .86, .93, .72
WEAK_VOTES = 4
HIDDEN_VOTES = 4
LOOKALIKES = str.maketrans('0156i8', 'olsglb')
ONE_LETTER_WORDS = frozenset('aiouwyz')
NEGATION = re.compile(r"^(?:not|no|nie)\b|n't\b")
ENDING = re.compile(r'[.!?…:"\')\]♪]$')


def identity(text):
    text = unicodedata.normalize('NFKD', text.casefold().replace('ł', 'l'))
    return ''.join(char for char in text if char.isalnum())


def similar(first, second):
    return SequenceMatcher(None, first, second, autojunk=False).ratio()


@dataclass(slots=True, eq=False)
class Track:
    box: tuple
    strokes: Strokes
    first: float
    seen: float
    read_at: float = -1.
    votes: Counter = field(default_factory=Counter)
    best: dict = field(default_factory=dict)
    text: str = ''
    key: str = ''
    confidence: float = 0.
    streak: int = 0
    grew: float = -1.
    pace: float = 0.
    spoken: str | None = None
    spoken_key: str = ''
    rival: 'Track | None' = None
    again: bool = False
    ready_at: float = -1.

    def add(self, reading, at):
        self.read_at = at
        key = identity(reading.text)
        self.votes[key] += 1
        if reading.confidence > self.best.get(key, ('', 0.))[1]:
            self.best[key] = reading.text, reading.confidence
        self.streak = self.streak + 1 if key == self.key else 1
        if self.spoken is None or key.startswith(self.spoken_key):
            winner = max(self.votes, key=lambda k: (self.votes[k] * self.best[k][1] ** 4))
            self.streak = self.streak if key == winner else 0
            self.key, (self.text, self.confidence) = winner, self.best[winner]

    def grow(self, reading, at):
        self.votes.clear()
        self.best.clear()
        self.key = ''
        self.spoken_key = identity(reading.text)[:len(self.spoken_key)]
        self.pace = at - (self.grew if self.grew >= 0 else self.first)
        self.grew = at
        self.add(reading, at)

    def move(self, box, image):
        self.box, self.strokes = box, Strokes(box, image)

    @property
    def certain(self):
        """Two readings agree, or more of them when the letters are hard to read."""
        if self.streak >= 2 and self.confidence >= (SHORT_GOOD if len(self.key) < 4 else GOOD):
            return True
        return self.confidence >= (GOOD if len(self.key) < 4 else WEAK) and self.votes[self.key] >= WEAK_VOTES


@dataclass(slots=True)
class Gone:
    at: float
    key: str
    text: str
    box: tuple
    replaced: bool = False


@dataclass(frozen=True, slots=True)
class Phrase:
    lines: tuple[str, ...]
    first: float
    continuation: bool
    confidence: float

    @property
    def text(self):
        return ' '.join(self.lines)


class SubtitleTracker:
    def __init__(self, tracks=(), recent=()):
        self.tracks, self.recent, self.reads = list(tracks), list(recent), 0
        self.confirming, self.guess, self.unclaimed = False, '', False
        self._held, self._retired = [], False
        self._lock = Lock()

    def renewed(self):
        """The same memory for the next session; work still running keeps the old object."""
        with self._lock:
            self._retired = True
            return SubtitleTracker() if self.unclaimed else SubtitleTracker(self.tracks, self.recent)

    def shift(self, distance):
        """The picture now starts further to the left."""
        with self._lock:
            for item in [*self.tracks, *self.recent]:
                item.box = item.box[0] + distance, item.box[1], item.box[2] + distance, item.box[3]
            for track in self.tracks:
                track.strokes.box = track.box

    def observe(self, at, image, rows, read):
        with self._lock:
            phrase = None if self._retired else self._observe(at, image, rows, read)
            self.unclaimed = self.unclaimed or phrase is not None
            return phrase

    def _observe(self, at, image, rows, read):
        still = [track for track in self.tracks if track.strokes.compare(image) >= KEPT]
        used, waiting = [], []
        for box in rows:
            track = next((track for track in still if inside(box, track.box)), None)
            if track is None:
                waiting.append((box, None))
            elif track in used:
                continue
            else:
                used.append(track)
                if track.spoken is None or track.rival is not None or track.key != track.spoken_key or at - track.read_at >= REREAD:
                    waiting.append((track.box, track))
        for track in still:
            if track.spoken is not None and track not in used and not any(overlap(box, track.box) for box, _ in waiting):
                used.append(track)
        for track in used:
            track.seen = at
            if not any(other is track for _, other in waiting):
                track.rival = None
        free = [track for track in self.tracks if track not in used]
        for box, track in waiting:
            self.reads += 1
            reading = read(image, box)
            if track is None and any(piece(other, identity(reading.text), box) for other in used):
                continue
            placed = self._place(at, image, box, reading, free, track)
            free = [other for other in free if other is not placed and other in self.tracks]
            if track is not None and placed is not track and track in used:
                used.remove(track)
            if placed is not None and placed not in used:
                used.append(placed)
            if placed is not None and placed.rival is None:
                self.tracks = [other for other in self.tracks if other in used or other.spoken is not None or not overlap(other.box, placed.box)]
                free = [other for other in free if other in self.tracks]
        for track in [track for track in self.tracks if track not in used]:
            if at - track.seen > GONE:
                self._forget(track, track.seen)
        self.recent = [entry for entry in self.recent if at - entry.at <= REMEMBERED]
        phrase = self._speak(at, used)
        self.confirming = any(track.rival is not None or track.key != track.spoken_key and at - max(track.first, track.grew) < PATIENCE
                              for track in self.tracks)
        return phrase

    @property
    def text(self):
        return ' '.join(track.text for track in in_order(self.tracks) if track.spoken is not None)

    def _forget(self, track, at):
        self.tracks.remove(track)
        if track.spoken is None or appended(track):
            if track.certain and not track.again and track not in self._held and worth(track) and (len(track.key) > 2 or ENDING.search(track.text)):
                self._held.append(track)
        if track.spoken is not None:
            self.recent.append(Gone(at, track.spoken_key, track.spoken, track.box))

    def _place(self, at, image, box, reading, free, still):
        key = identity(reading.text)
        if not key:
            return still
        track, relation = still, 'same'
        if still is None:
            options = [(self._relation(candidate, key, reading.text, box), candidate) for candidate in free]
            options = [(relation, candidate) for relation, candidate in options if relation]
            if options:
                order = 'same', 'grown', 'faded', 'changed'
                relation, track = min(options, key=lambda option: (order.index(option[0]), abs(option[1].box[1] - box[1])))
        elif still.key and key != still.key:
            relation = self._relation(still, key, reading.text, box)
            if relation == 'changed' and not conflict(still.text, reading.text):
                relation = 'same'
        if (track is None or relation != 'same') and self._rewrapped(at, reading.text, key, box):
            track = self._start(at, image, box, reading, key)
            track.spoken, track.spoken_key = track.text, track.key
            return track
        if track is None:
            return self._start(at, image, box, reading, key)
        if relation == 'faded':
            if track.rival is None:
                track.rival = Track(box, Strokes(box, image), at, at)
            track.rival.add(reading, at)
            leftover = track.strokes.compare(image, box[0], box[2]) >= KEPT
            if at - track.rival.first < (FADING if leftover else GONE) or long_piece(key, reading.text) and key in track.spoken_key:
                track.seen = at
                return track
            relation = 'changed'
        if relation == 'changed':
            return self._replace(at, image, box, reading, key, track, still)
        if relation == 'grown':
            track.grow(reading, at)
        else:
            track.add(reading, at)
        track.rival, track.seen = None, at
        if still is None or relation == 'grown':
            track.move(box, image)
        return track

    def _rewrapped(self, at, text, key, box):
        """The same words laid out in different lines."""
        if not long_piece(key, text):
            return False
        lines = [(track.box[1], track.spoken_key) for track in self.tracks if track.spoken is not None
                 and not (overlap(track.box, box) and in_place(track, key, box))]
        lines += [(entry.box[1], entry.key) for entry in self.recent if not entry.replaced and at - entry.at <= RESUMED_LONG]
        return key in ''.join(line for _, line in sorted(lines))

    def _replace(self, at, image, box, reading, key, track, still):
        if track.spoken is None:
            if at - track.first < .5 and similar(track.key, key) > .4 and not conflict(track.text, reading.text):
                track.add(reading, at)
                track.move(box, image)
                track.seen = at
                return track
            self._forget(track, at)
            return self._start(at, image, box, reading, key)
        if track.rival is None or track.rival.votes and similar(track.rival.key, key) < .6:
            track.rival = Track(box, Strokes(box, image), at, at)
        rival = track.rival
        rival.add(reading, at)
        if not rival.certain or still is not None and rival.streak < HIDDEN_VOTES:
            track.seen = at
            return track
        self._forget(track, at)
        rival.seen = at
        rival.move(box, image)
        self._recall(rival, at)
        self.tracks.append(rival)
        return rival

    @staticmethod
    def _relation(track, key, text, box):
        old = track.key
        tall = box[3] - box[1]
        level = abs(track.box[1] - box[1]) < .5 * tall and overlap(track.box, box)
        if not old:
            return 'changed' if level else ''
        if old == key or (similar(old, key) >= .88 and not conflict(track.text, text) and abs(len(old) - len(key)) <= 1 and not level):
            return 'same'
        if len(key) > len(old) and similar(old, key[:len(old)]) >= .9 and continues(track.text, text) and (level or abs(track.box[0] - box[0]) < tall):
            return 'grown'
        if level and len(key) < len(old) and (key in old or similar(old, key) > .6):
            return 'faded' if (track.spoken is not None or key in old) and in_place(track, key, box) else 'changed'
        return 'changed' if level else ''

    def _start(self, at, image, box, reading, key):
        track = Track(box, Strokes(box, image), at, at)
        track.add(reading, at)
        self._recall(track, at)
        self.tracks.append(track)
        return track

    def _recall(self, track, at):
        """A line that only blinked is not new."""
        for entry in self.recent:
            if entry.key != track.key and (len(entry.key) < 6 or similar(entry.key, track.key) <= .9 or conflict(entry.text, track.text)):
                continue
            blinked = track.first - entry.at <= (RESUMED_LONG if len(entry.text.split()) > 2 else RESUMED)
            if blinked and not (entry.replaced and overlap(entry.box, track.box)):
                track.spoken, track.spoken_key = entry.text, entry.key
            elif not entry.replaced:
                track.again = True

    def _shown_better(self, track):
        """A broken piece or a misreading of a line that is followed on its own."""
        followed = self.tracks + [other.rival for other in self.tracks if other.rival is not None]
        others = [(other.key, other.box) for other in followed if other is not track] + [(entry.key, entry.box) for entry in self.recent if entry.key != track.spoken_key]
        return any(overlap(box, track.box) and (track.key in key or similar(track.key, key[:len(track.key)]) > .7) for key, box in others)

    def _said_in_one_line(self, at, key):
        return any(entry.key == key and not entry.replaced and at - entry.at <= RESUMED_LONG for entry in self.recent)

    @staticmethod
    def _settled(track, at):
        ended = bool(ENDING.search(track.text))
        if not worth(track):
            return False
        if track.again and at - track.first < AGAIN:
            return False
        if track.grew >= 0 and at - track.grew < (GROWING / 2 if ended else min(SLOWEST_GROWTH, max(GROWING, 2.5 * track.pace))):
            return False
        if not ended and at - track.first < (UNFINISHED_SHORT if len(track.key) < 3 else UNFINISHED):
            return False
        return track.certain

    def _speak(self, at, visible):
        waiting = [track for track in visible if len(track.key) > 1 - bool(ENDING.search(track.text)) and track.confidence >= WEAK
                   and (track.spoken is None or appended(track))]
        self.guess = ' '.join(rest(track.text, track.spoken) for track in in_order(waiting))
        rivals = [track.rival for track in visible if track.rival is not None]
        ready = [track for track in waiting if self._settled(track, at) and not any(piece(rival, track.key, track.box) for rival in rivals if rival.key)]
        vanished = [track for track in self._held if track not in visible and (track.spoken is None or appended(track)) and not self._shown_better(track)]
        self._held = ready + vanished
        if not self._held:
            return None
        for track in self._held:
            track.ready_at = track.ready_at if track.ready_at >= 0 else at
        patient = at - min(track.ready_at for track in self._held) < AFTER_ABOVE
        if patient and any(track.first <= other.first + GONE and track not in ready for track in waiting for other in vanished) and all(track in self.tracks for track in vanished):
            return None
        missed = [track for track in self.tracks if track not in visible and track not in vanished and track.spoken is None and track.confidence >= WEAK and worth(track)]
        if patient and any(abs(track.first - other.first) <= GONE for track in missed for other in self._held):
            return None
        coming = sum(track.rival is not None and track.rival.confidence >= WEAK for track in visible)
        if not vanished and len(ready) < len(waiting) + coming:
            above = any(track not in ready and at - track.first < PATIENCE for track in waiting if track.box[1] < min(other.box[1] for other in ready))
            if at - min(track.first for track in ready) < (AFTER_ABOVE if above else TOGETHER):
                return None
        ready, self._held = in_order(vanished + ready), []
        same = len(ready) > 1 and self._said_in_one_line(at, ''.join(track.key for track in ready))
        lines = tuple(rest(track.text, track.spoken) for track in ready)
        continuation = any(track.spoken is not None for track in ready)
        for track in ready:
            track.spoken, track.spoken_key, track.ready_at = track.text, track.key, -1.
            for entry in self.recent:
                entry.replaced = entry.replaced or entry.key != track.key and overlap(entry.box, track.box)
        self.recent += [Gone(track.seen, track.key, track.text, track.box) for track in ready if track not in self.tracks]
        return None if same else Phrase(lines, min(track.first for track in ready), continuation, min(track.confidence for track in ready))


def overlap(first, second):
    """Whether two boxes share a line of text."""
    tall = min(first[3] - first[1], second[3] - second[1])
    return min(first[2], second[2]) > max(first[0], second[0]) and min(first[3], second[3]) - max(first[1], second[1]) > .5 * tall


def in_order(tracks):
    """Top to bottom, and left to right within one line."""
    ordered = []
    for track in sorted(tracks, key=lambda track: track.box[1]):
        level = next((group for group in ordered if abs(group[0].box[1] - track.box[1]) < .5 * (track.box[3] - track.box[1])), None)
        if level is None:
            ordered.append([track])
        else:
            level.append(track)
    return [track for group in ordered for track in sorted(group, key=lambda track: track.box[0])]


def inside(box, outer):
    spare = .4 * (outer[3] - outer[1])
    return overlap(box, outer) and box[0] >= outer[0] - spare and box[2] <= outer[2] + spare


def piece(track, key, box):
    """Half of a line that is already followed as a whole."""
    return len(key) < len(track.key) and key in track.key and inside(box, track.box) and in_place(track, key, box)


def worth(track):
    return any(char.isalpha() for char in track.key) and (len(track.key) > 1 or bool(ENDING.search(track.text)))


def long_piece(key, text):
    return len(key) >= 10 and len(text.split()) >= 3


def appended(track):
    """Words that came after the ones already spoken."""
    size = len(track.key) - len(track.spoken_key)
    if size < 1 or not track.key.startswith(track.spoken_key):
        return False
    return size > 1 or track.key[-1].isdigit() or identity(track.text.split()[-1]) in ONE_LETTER_WORDS


def continues(text, longer):
    start, whole = longer[:len(text)], len(text.split()) - 1
    if conflict(' '.join(text.split()[:whole]), ' '.join(longer.split()[:whole])):
        return False
    return similar(text, start) >= .85 and (not ENDING.search(text) or not start[-1].isalnum())


def other_number(old, new):
    """A lone 0 or 1 next to letters may be a misread letter."""
    old, new = identity(old), identity(new)
    if old.isdigit() and new.isdigit():
        return old != new
    if not old.isdigit() and not new.isdigit() and old.translate(LOOKALIKES) == new.translate(LOOKALIKES):
        return False
    old, new = (re.sub(r'\D', '', word) if len(word) > 1 and word.isdigit() or re.search('[2-9]', word) else '' for word in (old, new))
    return old != new


def conflict(first, second):
    """Different words, not two readings of the same ones."""
    first, second = first.casefold().replace('’', "'").split(), second.casefold().replace('’', "'").split()
    for kind, a, b, c, d in SequenceMatcher(None, first, second, autojunk=False).get_opcodes():
        old, new = ''.join(first[a:b]), ''.join(second[c:d])
        if kind != 'equal' and (other_number(old, new) or bool(NEGATION.search(old)) != bool(NEGATION.search(new))
                                or max(len(identity(old)), len(identity(new))) > 1 and similar(identity(old), identity(new)) < .5):
            return True
    return False


def in_place(track, key, box):
    """Whether a piece of the line is where the whole line had it."""
    if not track.key:
        return False
    match = SequenceMatcher(None, track.key, key, autojunk=False).find_longest_match()
    width = track.box[2] - track.box[0]
    expected = track.box[0] + (match.a - match.b) / len(track.key) * width
    return abs(expected - box[0]) < box[3] - box[1] + .08 * width


def rest(text, spoken):
    if spoken is None:
        return text
    count, wanted = 0, len(identity(spoken))
    for index, char in enumerate(text):
        if count >= wanted and (char.isalnum() or char in '¿¡"\'('):
            return text[text.rfind(' ', 0, index) + 1:]
        count += len(identity(char))
    return text
