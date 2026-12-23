import re
import unicodedata
from .g2p import LETTERS

UNITS = "zero jeden dwa trzy cztery pięć sześć siedem osiem dziewięć dziesięć jedenaście dwanaście trzynaście czternaście piętnaście szesnaście siedemnaście osiemnaście dziewiętnaście".split()
TENS = "x x dwadzieścia trzydzieści czterdzieści pięćdziesiąt sześćdziesiąt siedemdziesiąt osiemdziesiąt dziewięćdziesiąt".split()
HUNDREDS = "x sto dwieście trzysta czterysta pięćset sześćset siedemset osiemset dziewięćset".split()
ORDINAL = "x pierwsz drug trzec czwart piąt szóst siódm ósm dziewiąt dziesiąt jedenast dwunast trzynast czternast piętnast szesnast siedemnast osiemnast dziewiętnast".split()
ORDINAL_TENS = "x x dwudziest trzydziest czterdziest pięćdziesiąt sześćdziesiąt siedemdziesiąt osiemdziesiąt dziewięćdziesiąt".split()
ABBREV = {"ul.": "ulicy", "np.": "na przykład", "itd.": "i tak dalej", "itp.": "i tym podobne", "tzn.": "to znaczy", "m.in.": "między innymi",
          "nr": "numer", "dr": "doktor", "mr.": "mister", "mrs.": "misis", "mr": "mister", "mrs": "misis", "km/h": "kilometrów na godzinę", "km": "kilometrów", "kg": "kilogramów"}
UNITS_AFTER = {"mm": "milimetrów", "cm": "centymetrów", "m": "metrów", "ml": "mililitrów", "mg": "miligramów", "g": "gramów", "min": "minut"}

def cardinal(n):
    if n >= 1000000:
        k, rest = divmod(n, 1000000)
        few = k % 10 in (2, 3, 4) and k % 100 not in (12, 13, 14)
        return ("milion" if k == 1 else cardinal(k) + (" miliony" if few else " milionów")) + (" " + cardinal(rest) if rest else "")
    if n >= 1000:
        k, rest = divmod(n, 1000)
        few = k % 10 in (2, 3, 4) and k % 100 not in (12, 13, 14)
        return ("tysiąc" if k == 1 else cardinal(k) + (" tysiące" if few else " tysięcy")) + (" " + cardinal(rest) if rest else "")
    parts = [HUNDREDS[n // 100]] if n >= 100 else []
    n %= 100
    if n >= 20:
        parts.append(TENS[n // 10])
        n %= 10
    if n or not parts:
        parts.append(UNITS[n])
    return " ".join(parts)


def ordinal(n, ending):
    if n >= 20:
        return ORDINAL_TENS[n // 10] + ending + (" " + ordinal(n % 10, ending) if n % 10 else "")
    stem = ORDINAL[n]
    if stem == "drug":
        return stem + {"y": "i", "a": "a", "ą": "ą", "ym": "im"}.get(ending, "i" + ending)
    if stem == "trzec":
        return stem + {"y": "i", "ym": "im"}.get(ending, "i" + ending)
    return stem + ending


def year(n, ending):
    return ordinal(n % 100, ending) if n % 100 and n < 100 else cardinal(n - n % 100) + " " + ordinal(n % 100, ending) if n % 100 else cardinal(n)


def number(digits):
    return cardinal(int(digits)) if len(digits) <= 9 and (digits[0] != "0" or len(digits) == 1) else " ".join(UNITS[int(c)] for c in digits)


def clean(text):
    text = text.replace("’", "'").replace("ʼ", "'").replace("—", "–").replace("...", "…")
    out = []
    for c in unicodedata.normalize("NFC", text):
        if c.lower() in LETTERS or c in "ß":
            out.append("ss" if c == "ß" else c)
        elif c.isalpha():
            base = {"ø": "o", "Ø": "O", "æ": "e", "Æ": "E", "đ": "d", "ð": "d", "þ": "t"}.get(c, unicodedata.normalize("NFD", c)[0])
            out.append(base if base.lower() in LETTERS else " ")
        else:
            out.append(c)
    return "".join(out)


def normalize(text):
    text = re.sub(r"(?<=\d)[ \u00a0](?=\d{3}(?!\d))", "", text)
    text = re.sub(r"\b(o|od|do|po|przed|około) (\d{1,2})[:.](\d{2})\b", lambda m: m[0] if int(m[2]) > 24 or int(m[3]) > 59 else f"{m[1]} " + ("północy" if m[2] in ("0", "00", "24") else ordinal(int(m[2]), "ej")) + ("" if m[3] == "00" else " " + number(m[3].lstrip("0"))), text)
    text = re.sub(r"\b([Ww]e?) (1[0-9]{3}|20\d\d)(?= (r\.|roku)(?!\w))", lambda m: f"{m[1]} {year(int(m[2]), 'ym')}", text)
    text = re.sub(r"\b(1[0-9]{3}|20\d\d)(?= (r\.|roku)(?!\w))", lambda m: year(int(m[1]), "ego"), text)
    text = re.sub(r"(?<=[a-ząćęłńóśźż] )r\.(?!\w)", "roku", text)
    text = re.sub(r"\b([Ww]) (\d{1,2})\. (?=[a-z])", lambda m: f"{m[1]} {ordinal(int(m[2]), 'ym')} " if int(m[2]) else m[0], text)
    for short, full in ABBREV.items():
        text = re.sub(r"(?<!\w)" + re.escape(short) + (r"(?!\w)" if short[-1] != "." else ""), full, text, flags=re.I)
    text = re.sub(r"(?<=\d) ?(" + "|".join(UNITS_AFTER) + r")(?![\w'])", lambda m: " " + UNITS_AFTER[m[1]], text)
    text = re.sub(r"(\d+)[.,](\d+)", lambda m: f"{number(m[1])} przecinek {number(m[2])}", text)
    text = re.sub(r"[$€](\d+)", lambda m: f"{m[1]} " + {"$": "dolarów", "€": "euro"}[m[0][0]], text)
    text = text.replace("%", " procent").replace("&", " i ").replace("+", " plus ").replace("$", " dolarów")
    return re.sub(r"\d+", lambda m: f" {number(m[0])} ".replace("  ", " "), text)

ROMAN = re.compile(r"(?<![\w'])(?:X{0,3}(?:IX|IV|V?I{0,3}))(?![\w'])")
BEFORE = {}
for forms, endings in (("rozdział rozdziału rozdziale rozdziałem", "y ego ym ym"), ("akt aktu akcie aktem", "y ego ym ym"), ("tom tomu tomie tomem", "y ego ym ym"),
                       ("etap etapu etapie etapem", "y ego ym ym"), ("poziom poziomu poziomie poziomem", "y ego ym ym"), ("wiek wieku wiekiem", "y ego ym"),
                       ("część części częścią", "a ej ą"), ("księga księgi księdze księgę", "a ej ej ą"), ("faza fazy fazie fazę", "a ej ej ą"),
                       ("klasa klasy klasie klasę", "a ej ej ą"), ("epizod epizodu epizodzie", "y ego ym"), ("odcinek odcinka odcinku", "y ego ym")):
    BEFORE.update(zip(forms.split(), endings.split()))
AFTER = dict(zip("wojna wojny wojnie wojnę wojną wiek wieku wiekiem rzesza rzeszy rzeszę rozdział rozdziału część części dywizja dywizji".split(),
                 "a ej ej ą ą y ego ym a ej ą y ego a ej a ej".split()))


def roman(text, polish_name):
    def change(m):
        digits = m[0]
        if not digits:
            return ""
        value = sum({"I": 1, "V": 5, "X": 10}[c] * (-1 if {"I": 1, "V": 5, "X": 10}[c] < {"I": 1, "V": 5, "X": 10}.get(d, 0) else 1) for c, d in zip(digits, digits[1:] + " "))
        left = re.search(r"([^\W\d_]+) $", text[:m.start()])
        right = re.match(r" ([^\W\d_]+)", text[m.end():])
        before, after = left[1] if left else "", right[1].lower() if right else ""
        if after in AFTER and (digits != "I" or before.lower() not in BEFORE):
            return ordinal(value, "ym" if after == "wieku" and before.lower() in ("w", "we") else AFTER[after])
        if before.lower() in BEFORE:
            return ordinal(value, BEFORE[before.lower()])
        if digits == "I":
            return digits
        if len(before) > 1 and before[0].isupper() and polish_name(before.lower()):
            return ordinal(value, "ego" if before[-1] == "a" else "emu" if before.endswith("owi") else "ym" if before.endswith("em") else "y")
        if len(digits) > 1 or len(before) > 1 and (before.isupper() or before[0].isupper() and text[:left.start()].strip()[-1:] not in ("", ".", "!", "?", "…")):
            return cardinal(value)
        return digits
    return ROMAN.sub(change, text)
