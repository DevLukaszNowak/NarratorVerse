from .pronounce import DEVOICE, VOICE, VOICED, Pronouncer
from .tokens import VOWELS, split

SONORANT = "mnɲrlwjʎ"
PREPOSITIONS = {"w", "z", "nad", "pod", "przed", "od", "bez", "przez", "ze", "we"}


class Frontend(Pronouncer):
    def __call__(self, text):
        found, head = super().__call__(text)
        spoken = head.lower() + "".join(w + gap for w, _, gap in found)
        prons, ws = [p for _, p, _ in found], split(spoken)
        if len(ws) != len(prons) or not ws:
            raise ValueError("niezgodny podział na wyrazy")
        for i, (word, punct) in enumerate(ws):
            last = prons[i][-1]
            after = prons[i + 1][0] if i + 1 < len(ws) and not punct else None
            if word in PREPOSITIONS and after is not None:
                loud = after in VOWELS or after in VOICED or after[0] in SONORANT
                prons[i][-1] = (VOICE if loud else DEVOICE).get(last, last)
        return spoken, prons
