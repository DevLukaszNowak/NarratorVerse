"""Vocal sounds and drawn-out words that the translation model was never trained on."""

from __future__ import annotations

from collections.abc import Callable
import re


_SOUND = re.compile(
    r"h+m+|m+h+m*|m{2,}|u+h+|u+m+|e+r+m*|e+h+|o+h+|a+h+|a{2,}|e{2,}|o{3,}|u+g+h+|a+r+g+h+|s+h+|p+s+t+|t+s+k+|"
    r"p+f+t*|ph+e+w+|b+r{2,}|g+r{2,}|z{3,}|h+m+p+h+|(?:h+[aeio]+h*)+",
    re.IGNORECASE,
)
_ASSENT = re.compile(r"\bu+h+-h+u+h+\b", re.IGNORECASE)
_SPANISH_LAUGH = re.compile(r"\b[jJ]([aei])(?:j\1)+\b")
_WORD = re.compile(r"[^\W\d_]+")
_COMPOUND = re.compile(r"[^\W\d_]+(?:-[^\W\d_]+)+")
_DRAWN = re.compile(r"([^\W\d_])\1{2,}", re.IGNORECASE)
_NOT_SOUNDS = {"he", "hi", "ho", "hoe"}


def is_vocal_sound(text: str) -> bool:
    words = _WORD.findall(_ASSENT.sub("uh", text))
    return bool(words) and all(
        _SOUND.fullmatch(word) and (word.casefold() not in _NOT_SOUNDS) for word in words
    ) and not any(character.isdigit() for character in text)


def spell_sounds_in_english(text: str) -> str:
    return _SPANISH_LAUGH.sub(lambda match: re.sub("[jJ]", "h", match[0]), text)


def undrawn(text: str, is_known: Callable[[str], bool]) -> str:
    """"Stoooop" as "Stop" and "Goooood" as "Good", whichever the model knows."""

    def change(match: re.Match[str]) -> str:
        word = match[0]
        if not _DRAWN.search(word) or _SOUND.fullmatch(word) or len(set(word.casefold())) == 1:
            return word
        for count in (2, 1):
            candidate = _DRAWN.sub(lambda run: run[0][:count], word)
            if is_known(candidate):
                return candidate
        return word

    return _WORD.sub(change, text)


def restore_compounds(source: str, translated: str) -> str:
    """The detokenizer turns "Uh-huh" into "Uh--huh" or "Uh- huh"."""

    for compound in set(_COMPOUND.findall(source)):
        loose = r"\s*-+\s*".join(re.escape(part) for part in compound.split("-"))
        translated = re.sub(rf"(?<!\w){loose}(?!\w)", lambda _match: compound, translated)
    return translated


def drop_clicks(text: str) -> str:
    """A tongue click cannot be synthesized, so "Tsk, tsk. Szkoda." becomes "Szkoda."."""
    return re.sub(r"(?<!\w)[Tt][Ss][Kk]+(?!\w)[\s,.!?…-]*", "", text).strip()
