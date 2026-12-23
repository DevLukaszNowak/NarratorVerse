import mmap
import re
from pathlib import Path
from .g2p import G2P, LETTERS, Language
from .interjections import WORDS, drawn, isolated, joined, sound
from .numbers import clean, normalize, roman
from .tokens import LONG, VOWELS

LETTER = dict(zip("abcdefghijklmnopqrstuwvxyzęąćłńóśźż", """a be ce de e ef gie ha i jot ka el em en o pe ku er es te u wu fał iks igrek zet ę ą cie eł eń o eś ziet żet""".split()))
SPELL = {"usa", "api"}
DEVOICE = {"b": "p", "d̪": "t̪", "ɡ": "k", "v": "f", "z̪": "s̪", "ʐ": "ʂ", "ʑ": "ɕ", "d̪z̪": "t̪s̪", "dʑ": "tɕ", "dʐ": "tʂ"}
VOICE = {b: a for a, b in DEVOICE.items()}
VOICED = set("b d g v z ʐ ʑ ɡ d̪ z̪ d̪z̪ dʑ dʐ bʲ vʲ ɟ".split())
VOICELESS = set("p t̪ k f s̪ ʂ tʂ x t̪s̪ tɕ ɕ pʲ fʲ c ç".split())
SOFT = {"k": "c", "ɡ": "ɟ", "m": "mʲ", "p": "pʲ", "b": "bʲ", "f": "fʲ", "v": "vʲ", "n̪": "ɲ", "l": "ʎ", "x": "ç", "r": "rʲ", "t̪": "tʲ"}
EXTRA = dict(x.split("=") for x in "juan=huan jose=hose jorge=horhe javier=hawier miguel=migel ok=okej angeles=andżeles francisco=fransisko bluetooth=blutuf weekend=łikend linux=linuks freud=frojd fahrenheit=farenhajt epstein=epsztajn hanover=hanower".split())
SOUNDING = {"a": "a", "e": "ɛ", "i": "i", "o": "ɔ", "u": "u", "y": "ɨ", "ó": "u"}
SUFFIX = re.compile(r"(owie|owi|ami|ach|iego|iemu|ego|emu|iem|ów|em|om|im|ie|ze|a|u|y|ę|ą|o)$")
FOREIGN = re.compile(r"[qvx]|sh|th|ph|ck|ee|oo|wh|gh|tch")
ENGLISH = re.compile(r"sh|th|ph|ck|ee|oo|wh|gh|tch|^y[aeiou]|ew|ow|oa|ea|ou|ay|ey|tech$|ai[nrl]|[^aeiouy]e$")
SPANISH = {"Los", "Las", "San", "Santa", "El"}
SECOND = set("""wood woods field town land lands run water waters hill hills man side port ville ton ford bridge rim gate gates fall falls light stone dale shire smith storm heart blood fire star
hawk wolf guard keep hold haven rock peak view lake bay creek world craft ship force point beach park walker hunter runner stock house""".split())


def finish(pron, last=True):
    p = list(pron)
    for i in range(len(p) - 1, -1, -1):
        if p[i] in DEVOICE and (last and i + 1 == len(p) or i + 1 < len(p) and p[i + 1] in VOICELESS):
            p[i] = DEVOICE[p[i]]
    return [SOFT.get(x, x) if i + 1 < len(p) and p[i + 1] == "i" else x for i, x in enumerate(p)]


TWINS = {"n": ("n̪", "ɲ", "ŋ"), "m": ("m", "mʲ"), "d": ("d̪",), "t": ("t̪", "tʲ"), "k": ("k", "c"), "s": ("s̪",), "z": ("z̪",), "w": ("v", "vʲ", "f")}


def settle(word, pron):
    p = list(pron)
    if len(p) > 2 and re.search("[^aeiouyąęółrlnmj]ł$", word):
        p += ["w"] * (p[-1] != "w")
        p[-2] = DEVOICE.get(p[-2], p[-2])
    for m in re.finditer(r"([nmdtkszw])\1(?=[aeiouyąęórlwjm])", word):
        runs, at = [r.start() for r in re.finditer(m[1] + "+", word)], [i for i, x in enumerate(p) if x in TWINS[m[1]]]
        if len(runs) == len(at):
            p[at[runs.index(m.start())]] += LONG
    return p


class Table:
    def __init__(self, path):
        with open(path, "rb") as f:
            self.data = mmap.mmap(f.fileno(), 0, access=mmap.ACCESS_READ)

    def get(self, word):
        key, lo, hi = word.encode(), 0, len(self.data)
        while lo < hi:
            start = self.data.rfind(b"\n", 0, (lo + hi) // 2) + 1
            end = self.data.find(b"\n", start)
            name, _, rest = self.data[start:end].partition(b"\t")
            if name == key:
                return rest.decode().split("\t")
            if name < key:
                lo = end + 1
            else:
                hi = start
        return None


def respell(line):
    left, _, right = line.split("#")[0].partition("=")
    left, right = (re.sub(r"[^" + LETTERS + "]", "", clean(x).lower()) for x in (left, right))
    return (left, right) if left and right else None


class Pronouncer:
    def __init__(self, folder, user=None):
        folder = Path(folder)
        self.lexicon, self.english = Table(folder / "lexicon.tsv"), Table(folder / "english.tsv")
        self.g2p, self.g2p_en, self.language = G2P(folder / "g2p.npz"), G2P(folder / "g2p-en.npz"), Language(folder / "lang.npz")
        self.user, self.stamp, self.own, self.cache = [Path(p) for p in ([user] if isinstance(user, (str, Path)) else user or [])], None, {}, {}

    def refresh(self):
        stamp = tuple(p.stat().st_mtime_ns if p.is_file() else 0 for p in self.user)
        if stamp != self.stamp:
            lines = [l for p, s in zip(self.user, stamp) if s for l in p.read_text(encoding="utf-8", errors="replace").splitlines()]
            self.stamp, self.cache, self.own = stamp, {}, dict(filter(None, map(respell, lines)))

    def polish(self, word):
        row = self.lexicon.get(word)
        return settle(word, row[0].split()) if row else None

    def written(self, word):
        return self.g2p(word)

    def raw(self, word, flags="NHCW"):
        if word in self.own or word in EXTRA:
            said = self.own.get(word) or EXTRA[word]
            pron = self.written(said)
            if said[-1] in "bdgwzźż":
                pron[-1] = VOICE.get(pron[-1], pron[-1])
            return pron
        if word.endswith("ez"):
            return self.g2p(word.replace("ch", "cz"))
        row = self.english.get(word)
        if row and row[0] == "P":
            return self.g2p(word)
        if row is None and word.endswith("ie") and (short := self.english.get(word[:-2])):
            return short[1].split() + ["i"] if short[0] in flags else None
        return row[1].split() if row and row[0] in flags else None

    def compound(self, word):
        for k in range(len(word) - 3, 2, -1):
            if (word[k:] in SECOND or min(k, len(word) - k) >= 4 and self.language(word) > .98) and (a := self.raw(word[:k])) and (b := self.raw(word[k:])):
                return a + b
        return None

    def inflected(self, word, flags):
        for m in filter(None, (SUFFIX.search(word), re.search("[aeuyi]$", word))):
            stem, end = word[:m.start()], m[0]
            for base in (stem, stem + "e", stem + "y" if end[0] == "i" else "", re.sub(r"(.)\1$", r"\1", stem)):
                if len(base) > 2 and (found := self.raw(base, flags)):
                    return self.join(found, end)
        return None

    def join(self, pron, end):
        pron = list(pron)
        if end == "ze" and pron[-1] == "r":
            return finish(pron[:-1] + ["ʐ", "ɛ"])
        soft = end[0] == "i" and len(end) > 1 and end[1] in "eoau"
        tail = self.g2p(end[1:] if soft else end)
        if soft and pron[-1] == "i":
            tail = ["j"] + tail
        elif soft:
            pron[-1] = SOFT.get(pron[-1], pron[-1])
        elif pron[-1] == "i" and tail and tail[0] in VOWELS:
            pron.append("j")
        return finish(pron + tail)

    def spelled_english(self, word):
        return bool(ENGLISH.search(word)) and not re.search("[ąćęłńóśźż]", word) and self.language(word) > .5

    def model(self, word):
        pron = self.g2p_en(word)
        return ["ɡ" if p == "dʐ" else p for p in pron] if "g" in word and "j" not in word else pron

    def guess(self, word):
        stem, end = word, ""
        if m := re.search(r"(owie|owi|ami|iego|iem|ego|emu|ów|em|om|a|u|ę|ą)$", word):
            if len(word) - len(m[0]) >= 4:
                stem, end = word[:m.start()], m[0]
        for w, e in ((word, ""), (stem, end)):
            found = self.compound(w) or (self.model(w) if self.spelled_english(w) else None)
            if found:
                return self.join(found, e) if e else finish(found)
        return self.g2p(word)

    def pronounce(self, word, role=""):
        key = word, role
        if key not in self.cache:
            if len(self.cache) > 20000:
                self.cache.clear()
            self.cache[key] = self.lookup(word, role)
        return list(self.cache[key])

    def lookup(self, word, role):
        base, _, end = word.partition("'")
        if end:
            stem = self.raw(base) or self.polish(base) or (self.g2p_en(base) if role else self.g2p(base))
            if end == "s":
                return finish(stem + (["ɨ", "s̪"] if stem[-1] in ("s̪", "z̪", "ʂ", "ʐ", "tʂ", "dʐ") else ["s̪"]))
            return finish(stem) if end in ("t", "re", "ll", "ve", "d", "m") else self.join(stem, end)
        if word in self.own or word in EXTRA:
            return self.written(self.own.get(word) or EXTRA[word])
        polish = self.polish(word)
        if role == "spanish":
            return polish or self.g2p(word)
        flags = {"": "", "start": "N", "name": "NH", "run": "NHW"}[role]
        if found := flags and self.raw(word, flags):
            return finish(found)
        if role and (found := self.inflected(word, "NH" if role != "start" else "N") if not polish or role != "start" or FOREIGN.search(word) else None):
            return found
        if role and ENGLISH.search(word) and (row := self.english.get(word)) and row[0] == "W":
            return finish(row[1].split())
        if polish:
            return polish
        if role or FOREIGN.search(word):
            if self.spelled_english(word) and (found := self.raw(word)):
                return finish(found)
            for m in filter(None, (SUFFIX.search(word), re.search("[aeuyi]$", word))):
                if len(word) - len(m[0]) > 3 and (re.search("[qvx]", stem := word[:m.start()]) and self.english.get(stem) or self.spelled_english(stem) or self.english.get(stem + "e") and self.spelled_english(stem + "e")) and (found := self.inflected(word, "NHCW")):
                    return found
            return self.guess(word)
        return settle(word, self.g2p(word))

    def english_name(self, word):
        word = word.partition("'")[0].replace("\u2060", "")
        row = self.english.get(word)
        if row and row[0] == "N":
            return True
        return not (row and row[0] == "P") and word not in self.own and not self.lexicon.get(word) and len(word) > 3 and self.spelled_english(word)

    def abbreviated(self, word):
        row = self.english.get(word)
        return bool(row) and len(word) < 5 and sum(p in VOWELS for p in row[1].split()) >= len(word)

    def acronyms(self, text):
        shout = text.upper() == text

        def change(m):
            low = m[0].lower()
            if low not in self.own and (sound(low) or low in WORDS) and isolated(m[0], text[m.end():], shout):
                return m[0]
            vowels = re.sub("[^aeiouyąęó]", "", low)
            if low in self.own or self.lexicon.get(low) and low not in SPELL:
                return m[0]
            if low in SPELL or not vowels or shout and self.abbreviated(low) or not shout and len(low) == 3 and not re.fullmatch("[^aeiouy][aeiouy][^aeiouy]|[aeiouy][^aeiouy][aeiouy]", low) or not shout and len(low) == 2:
                return " ".join(LETTER[c] for c in low)
            return m[0]
        return re.sub(r"(?<![\w'])[A-ZĄĆĘŁŃÓŚŹŻ]{2,5}(?![\w'])", change, text)

    def letters(self, text):
        return re.sub(r"(?<![\w'.])([B-HJ-NP-TVXYQ])(?![\w'])", lambda m: {"V": "wi", "J": "dżej"}.get(m[1], LETTER[m[1].lower()]), text)

    def odd(self, word, gap, shout):
        low = word.lower()
        if low in self.own:
            return None
        if (found := sound(low)) or low in WORDS:
            return (found or list(WORDS[low])) if isolated(word, gap, shout) else None
        if (shout or not word.isupper()) and (long := drawn(low, lambda w: self.lexicon.get(w) or self.english.get(w))):
            pron = self.pronounce(long[0], "name" if word[0].isupper() and not self.lexicon.get(long[0]) else "")
            spots = [i for i, p in enumerate(pron) if p in SOUNDING.get(long[1], ())]
            if spots:
                pron[spots[-1]] += LONG * 2
            return pron
        return None

    def __call__(self, text):
        self.refresh()
        text = clean(text)
        text = re.sub(r"(?<=[a-ząćęłńóśźż])(?=[A-Z][a-z])", "\u2060", text)
        text = roman(text, lambda w: bool(self.lexicon.get(w)) and (self.english.get(w) or "P")[0] == "P")
        text = self.letters(self.acronyms(joined(normalize(text))))
        text = re.sub(r"(?<=\w)'(?!\w)|(?<!\w)'", " ", text)
        found = list(re.finditer(r"[^\W\d_]+(?:['\u2060][^\W\d_]+)*", text))
        words, roles = [m[0] for m in found], []
        gaps = [text[m.end():(found[i + 1].start() if i + 1 < len(found) else len(text))] for i, m in enumerate(found)]
        shout = text.upper() == text
        sure = [w[0].isupper() and self.english_name(w.lower()) for w in words]
        for i, w in enumerate(words):
            if not w[0].isupper():
                roles.append("")
                continue
            start = i == 0 or bool(re.search(r"[.!?…:\n]|[–\-\"„«] ?$", gaps[i - 1])) or shout
            near = any(0 <= j < len(words) and sure[j] and re.fullmatch(r"[ \-]", gaps[min(i, j)]) for j in (i - 1, i + 1))
            alone = start and (i == 0 or shout or re.search(r"[.!?…:]", gaps[i - 1])) and re.match(r"[,!?]", gaps[i])
            row = self.english.get(w.lower())
            if i and words[i - 1] in SPANISH and gaps[i - 1] == " ":
                roles.append("spanish")
            elif near and row and row[0] != "C" and (not start or row[0] in "NH" or not self.lexicon.get(w.lower())):
                roles.append("run")
            else:
                roles.append("name" if not start or alone else "start")
        out = []
        for w, r, g in zip(words, roles, gaps):
            if odd := self.odd(w, g, shout):
                out.append((w.lower(), odd, g))
                continue
            parts = w.lower().split("\u2060")
            pron = [p for x in parts for p in self.pronounce(x, "run" if len(parts) > 1 else r)]
            out.append((w.lower().replace("\u2060", "").replace("'", ""), pron, g.replace("\u2060", "")))
        return out, text[:found[0].start()] if found else text
