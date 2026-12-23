import re
import numpy as np

VOWELS = set("aɛiɨɔu") | {"ɔ̃", "ɛ̃"}
PUNCT = {"": 0, ",": 1, ".": 2, "?": 3, "!": 4, ";": 5, ":": 5, "–": 6, "-": 6, "…": 2}
STRENGTH = {0: 0, 6: 1, 1: 2, 5: 3, 2: 4, 4: 5, 3: 6}
CLITICS = set("a i o u w z we ze na do od ode po za bez przez przed pod nad dla u się mi ci go mu mnie cię ją je ich im by że to nie".split())
HEADS = CLITICS - set("się mi ci go mu mnie cię ją je ich im by".split()) | set("ku ani oraz lub albo".split())
TAILS = set("się mi ci go mu mnie cię ją je ich im by".split())
JOINS = set("i a oraz lub albo ani że który która które którzy której którego którym którą których którymi jak ale gdy kiedy gdzie aby żeby ponieważ".split())
SLOT = "sil"
LONG = "ː"
FEATURES = 12


def split(text):
    found = re.findall(r"([a-ząćęłńóśźż]+)([^a-ząćęłńóśźż]*)", text.lower())
    out = []
    for word, tail in found:
        marks = [PUNCT[c] for c in tail if c in PUNCT and c] or [0]
        if tail == "-":
            marks = [0]
        out.append((word, max(marks, key=STRENGTH.get)))
    return out


def breaks(text):
    ws = split(text)
    after = [w for w, _ in ws[1:]] + [""]
    return np.array([0. if p else -.7 + 1.5 * (n in JOINS) - 1.5 * (w in HEADS) - 3. * (n in TAILS) for (w, p), n in zip(ws, after)], np.float32)


def tokens(text, prons):
    ws = split(text)
    if len(ws) != len(prons):
        raise ValueError((len(ws), len(prons)))
    ends = [i for i, (_, p) in enumerate(ws) if p] or []
    if not ends or ends[-1] != len(ws) - 1:
        ends.append(len(ws) - 1)
    major = [i for i in ends if ws[i][1] in (2, 3, 4)] or [len(ws) - 1]
    if major[-1] != len(ws) - 1:
        major.append(len(ws) - 1)
    phones, feats, owner = [SLOT], [[0.] * FEATURES], [-1]
    start = 0
    for i, ((word, punct), pron) in enumerate(zip(ws, prons)):
        phrase_end = next(e for e in ends if e >= i)
        sentence_end = next(e for e in major if e >= i)
        mark = ws[sentence_end][1]
        left, right = i - start, phrase_end - i
        common = [min(left, 8) / 8, min(right, 8) / 8, min(sentence_end - i, 16) / 16,
                  float(mark == 3), float(mark == 4), float(ws[phrase_end][1] == 1)]
        nuclei = [j for j, p in enumerate(pron) if p in VOWELS]
        for j, p in enumerate(pron):
            before = sum(n > j for n in nuclei)
            stressed = j in nuclei and word not in CLITICS and before == min(1, len(nuclei) - 1)
            phones.append(p)
            feats.append(common + [float(stressed), min(before, 4) / 4, float(j == 0), float(j == len(pron) - 1), 0., 0.])
            owner.append(i)
        phones.append(SLOT)
        feats.append(common + [0., 0., 0., 0., 1., STRENGTH[punct] / 6])
        owner.append(-1)
        if i == phrase_end:
            start = i + 1
    return phones, np.array(feats, np.float32), np.array(owner)


def thirds(dur):
    ends = np.cumsum(dur)
    starts = ends - dur
    return starts, starts[:, None] + dur[:, None] * np.array([1, 3, 5]) / 6 - .5


def expand(dur, f0, voiced, energy):
    dur = np.asarray(dur)
    _, centers = thirds(dur)
    t = np.arange(dur.sum())
    return np.stack([np.interp(t, centers.reshape(-1), f0.reshape(-1)), np.repeat(voiced, dur), np.repeat(energy, dur)], 1).astype(np.float32)
