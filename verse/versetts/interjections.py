import re

FALL, CALM, FLAT, ARCH, NOD, DENY, RISE, CRY = (4, 1, -.5, -3), (3, 1.5, .5, -1.5), (.5, -.5, -1, -1), (-1, 4, 2.5, -3), (-1.5, -2.5, 2, 1), (3, 2.5, -1.5, -3), (1, 2, 5, 8), (7, 5, 1, -4)
VOICELESS = {"p", "t̪", "k", "f", "s̪", "ʂ", "x", "t̪s̪", "ɕ", "ʔ"}
SOUNDS = [(re.compile(pattern), [re.fullmatch(r"(\D+)(\d+)", x).groups() for x in body.split()], tune) for pattern, body, tune in (
    ("hm|hu+h+", "x6 m22", FALL),
    ("hmm", "x7 m30", FALL),
    ("hm{3,}", "x7 m40", FALL),
    ("mm", "m26", CALM),
    ("m{3,}", "m38", ARCH),
    ("m+h+m+|[yau]h+m+|m{2,}h*m+|u+h+u+m+|u+h{2,}u+h+|m+h+u+h+", "m9 x8 m22", NOD),
    ("u+hu+h+|n[au]+h+u+h+", "ɛ12 ʔ5 ɛ20", DENY),
    ("[uo]+ho+h+", "ɔ12 ʔ5 ɔ20", DENY),
    ("u+h|uh+|er|y{2,}|yh+", "ɨ30", FLAT),
    ("u+m+|erm+|y+m+", "ɨ18 m18", FLAT),
    ("e{2,}h*", "ɛ32", CALM),
    ("eh+", "ɛ14 x9", CALM),
    ("oh|aw", "ɔ20", CALM),
    ("oh{2,}|o{2,}h+|o{3,}|aww+", "ɔ32", ARCH),
    ("ah", "a18 x7", CALM),
    ("ah{2,}|a{2,}h+|a{3,}", "a34", FALL),
    ("u{3,}", "u32", ARCH),
    ("o+w+|a+u{2,}", "a18 w16", CRY),
    ("u+r*gh+", "u15 x22", FALL),
    ("a+r*gh+|a+rr+h*", "a42 r9 x12", CRY),
    ("sh+|sz(sz)+|sz{2,}|ci{2,}|[cs]i?[ćś]{2,}", "ʂ46", FLAT),
    ("p+s+t+", "p6 s̪22 t̪9", FLAT),
    ("p+f+t*", "p6 f32", FLAT),
    ("ph+e+w+|wh+e+w+|u+f+", "u14 f30", FALL),
    ("t+s+k+", "t̪s̪14", FLAT),
    ("b+r{2,}", "b7" + " r2" * 20, FLAT),
    ("g+r{2,}", "ɡ7" + " r2" * 20, FALL),
    ("wr{2,}|vr{2,}", "v7" + " r2" * 20, FLAT),
    ("z{3,}", "z̪44", FLAT),
    ("h+u*m+p?[hf]+", "x6 m16 f9", FALL),
    ("wh?o+a+h*", "w8 ɔ18 w14", ARCH))]
WORDS = {word: phones.split() for words, phones in {"oops whoops ups": "u p s̪", "eww ew": "f u j", "boo": "b uː", "yay": "j ɛ j", "ahem ehem": "ɛ k x ɛ m", "achoo": "a p ɕ i k",
                                                   "hehe": "x ɛ x ɛ", "hihi": "ç i ç i", "ouch": "a w tɕ"}.items() for word in words.split()}
UNSURE = {"er", "um", "ow", "mm", "aw", "sh", "ee", "ew"}
INITIALS = {"pst", "ups"}
PAIR = re.compile(r"(?<![\w'-])([^\W\d_]{1,5}) ?--? ?([^\W\d_]{1,5})(?![\w'-])")


class Sound(list):
    def __init__(self, phones, frames, tune):
        super().__init__(phones)
        self.frames, self.tune = frames, tune


def sound(word):
    for pattern, body, tune in SOUNDS:
        if pattern.fullmatch(word):
            return Sound([p for p, _ in body], [int(n) for _, n in body], tune)
    return None


def isolated(word, gap, shout):
    low = word.lower()
    if word.isupper() and not shout and (low in UNSURE or low in INITIALS or len(set(low)) == 1):
        return False
    return low not in UNSURE or not gap.strip() and "\n" in gap or not gap or gap.lstrip()[:1] in tuple(",.…!?–-;:")


def joined(text):
    def change(m):
        a, b = m[1].lower(), m[2].lower()
        if a == b and a in ("e", "y", "ee", "uh", "mm"):
            return "uhuh"
        return m[1] + b if sound(a + b) and (len(a) > 1 or a == b[0]) else m[0]
    return PAIR.sub(change, text)


def drawn(word, known):
    word = re.sub("(?:o+ó|óo)[oó]*", lambda m: "ó" * len(m[0]), word)
    m = re.search(r"([^\W\d_])\1{2,}", word)
    if not m or len(set(word)) == 1:
        return None
    short, double = (re.sub(r"([^\W\d_])\1{2,}", r"\1" * n, word) for n in (1, 2))
    return (double if known(double) and not known(short) else short), m[1]
