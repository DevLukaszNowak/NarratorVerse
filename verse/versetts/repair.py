import re

SWAP = {"I": "lł", "l": "łI", "1": "lłI", "0": "O", "|": "lłI"}
TEAR = {"Iza": "łza", "Izy": "łzy", "Izę": "łzę", "Izą": "łzą", "Izach": "łzach", "Izami": "łzami", "Izom": "łzom", "Iez": "łez"}
CRY = re.compile(r"\b(czyst|ocz|oko|oka|okie|płak|płacz|ocier|otrz|otar|uroni|roni|wylew|wyla|spływ|kap|kropl|policz|morze|gorzk|słon|dław|połyk|ukry|powstrzym|wzrusz|śmie)\w*", re.I)


def repair(text, known):
    def fix(m):
        word = m[0]
        if word in TEAR:
            return TEAR[word] if word == "Iez" or CRY.search(text) else word
        low = word.lower()
        if len(word) < 3 or known(low) or word.isupper():
            return word
        for new in SWAP.get(word[0], ""):
            made = new + word[1:]
            if known(made.lower()):
                start = not m.start() or re.search(r"[.!?…]\W*$", text[:m.start()])
                return made[0].upper() + made[1:] if start else made
        if word[-1] in "l1" and known(low[:-1]) and re.match(r"\s*$|\s+[A-ZĄĆĘŁŃÓŚŹŻ–-]", text[m.end():]):
            return word[:-1] + "!"
        return word
    return re.sub(r"(?<![\w'’-])[^\W_]+(?![\w'’-])", fix, text)
