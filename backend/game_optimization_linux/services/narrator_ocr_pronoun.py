import re
from statistics import median

_BAR = re.compile(r"([-\N{EN DASH}\N{EM DASH}'\"\N{LEFT SINGLE QUOTATION MARK}\N{LEFT DOUBLE QUOTATION MARK}]*)[I|l1\N{BROKEN BAR}]"
                  r"((?:['\N{RIGHT SINGLE QUOTATION MARK}](?:m|ll|d|ve))?)([|!.,?\N{HORIZONTAL ELLIPSIS}]*)")
_AFTER_I = frozenset("""am was saw think know have had will would can could do did don't didn't can't couldn't won't got get need want just said told
never should might must love hate like mean guess hope feel felt thought swear promise knew understand""".split())
_BEFORE_I = frozenset("""and but or so if when what where why how who that because while until before after than then as well do did can could will would
should have had am was think know say said guess hope swear told yeah yes no oh hey""".split())
_ASCENDERS = frozenset("bdfhkltiß")
_DESCENDERS = frozenset("gjpqy")
_X_HEIGHT = 0.72
_DESCENT = 0.25
_SENTENCE_END = (".", "!", "?", "\N{HORIZONTAL ELLIPSIS}", ":")


def _measure(token):
    letters = [character for character in str(token["text"]) if character.isalpha()]
    tall = any(character.isupper() or character in _ASCENDERS for character in letters)
    deep = any(character in _DESCENDERS for character in letters)
    capital = int(token["height"]) / ((1.0 if tall else _X_HEIGHT) + (_DESCENT if deep else 0.0))
    return capital, int(token["top"]) + int(token["height"]) - (_DESCENT * capital if deep else 0.0)


def _line_metrics(line):
    measured = [_measure(token) for token in line
                if int(token["alphabetic_characters"]) >= 2 and float(token["confidence"]) >= 60.0]
    if not measured:
        return None
    return median(capital for capital, _ in measured), median(base for _, base in measured)


def _word_gap(left, right, capital):
    gap = int(right["left"]) - int(left["left"]) - int(left["width"])
    return 0.2 * capital <= gap <= 0.95 * capital


def _word(token):
    return str(token["text"]).replace("\N{RIGHT SINGLE QUOTATION MARK}", "'").strip(".,!?").casefold()


def _reads_as_pronoun(line, index):
    """A digit stays a digit in "Player 1 was here" and "1 can of soup"."""
    following = [_word(token) for token in line[index + 1:index + 3]]
    previous = str(line[index - 1]["text"]) if index else "."
    return (following[:1] != [] and following[0] in _AFTER_I and following[1:] != ["of"]
            and (not previous[-1:].isalnum() or _word(line[index - 1]) in _BEFORE_I))


def _is_pronoun(line, index, metrics, match, last_line):
    token = line[index]
    capital, base = metrics
    prefix, contraction, suffix = match.groups()
    if "1" in match[0] and not contraction and not _reads_as_pronoun(line, index):
        return False
    extra = len(prefix) + len(contraction) + len(suffix)
    if (not 0.75 <= int(token["height"]) / capital <= 1.3
            or abs(int(token["top"]) + int(token["height"]) - base) > 0.3 * capital
            or int(token["width"]) > ((0.65 if "1" in match[0] else 0.4) + 0.55 * extra) * capital):
        return False
    previous = line[index - 1] if index else None
    following = line[index + 1] if index + 1 < len(line) else None
    attached = previous is not None and _word_gap(previous, token, capital)
    if float(token["confidence"]) < (10.0 if attached else 30.0):
        return False
    if following is not None and _word_gap(token, following, capital):
        text = str(following["text"]).lstrip("'\"\N{LEFT SINGLE QUOTATION MARK}")
        shouting = all(str(item["text"]).isupper() for item in line if int(item["alphabetic_characters"]) >= 2)
        stammer = "." in suffix or "\N{HORIZONTAL ELLIPSIS}" in suffix
        if text[:1].islower() or (stammer and text[:1] == "I") or (shouting and text[:1].isupper()):
            return True
    if not attached or int(previous["alphabetic_characters"]) < 1:
        return False
    continues = not str(previous["text"]).endswith(_SENTENCE_END)
    return continues and following is None and not last_line and str(previous["text"])[-1:].islower()


def restore_pronoun(tokens):
    """Tesseract reads the English pronoun "I" in sans-serif fonts as a vertical bar."""
    lines = {}
    for token in tokens:
        if str(token["text"]).strip():
            lines.setdefault(tuple(int(token[name]) for name in ("page", "block", "paragraph", "line")), []).append(token)
    changed = False
    groups = list(lines.values())
    for number, line in enumerate(groups):
        metrics = _line_metrics(line)
        if metrics is None:
            continue
        certainty = median(float(token["confidence"]) for token in line if int(token["alphabetic_characters"]) >= 2)
        for index, token in reversed(tuple(enumerate(line))):
            match = _BAR.fullmatch(str(token["text"]))
            if match is None or not _is_pronoun(line, index, metrics, match, number == len(groups) - 1):
                continue
            prefix, contraction, suffix = match.groups()
            text = prefix + "I" + contraction + suffix.replace("|", "").replace("!", "")
            token.update(text=text, confidence=max(certainty, float(token["confidence"])),
                         alphanumeric_characters=1 + max(0, len(contraction) - 1),
                         alphabetic_characters=1 + max(0, len(contraction) - 1),
                         isolated_character=len(text) == 1, punctuation_only=False)
            changed = True
    return changed
