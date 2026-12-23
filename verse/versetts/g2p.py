import numpy as np

LETTERS = "aąbcćdeęfghijklłmnńoópqrsśtuvwxyzźż"
WINDOW = 6


class G2P:
    code = {c: i + 1 for i, c in enumerate(LETTERS)}

    def __init__(self, path):
        with np.load(path) as f:
            self.emb = f["emb"].astype(np.float32)
            self.layers = [(f[f"w{i}"].astype(np.float32).T, f[f"b{i}"].astype(np.float32)) for i in range(3)]
            self.classes = [c.split() for c in f["classes"].tolist()]

    @classmethod
    def windows(cls, word):
        x = np.pad(np.array([cls.code.get(c, 0) for c in word]), WINDOW)
        return np.lib.stride_tricks.sliding_window_view(x, 2 * WINDOW + 1).copy()

    def scores(self, word):
        h = self.emb[self.windows(word)].reshape(len(word), -1)
        for i, (w, b) in enumerate(self.layers):
            h = h @ w + b
            if i < 2:
                h = np.maximum(h, 0)
        return h

    def __call__(self, word):
        return [p for c in self.scores(word).argmax(1) for p in self.classes[c]]


class Language(G2P):
    def __call__(self, word):
        return float(1 / (1 + np.exp(-self.scores(word).sum() / len(word) ** .5)))
