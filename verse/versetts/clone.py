import json
import sys
import wave
from pathlib import Path
import numpy as np

RATE, F0_REF = 24000, float(np.log(140.))
LEVEL = -3.600924253463745


def load(path):
    raw = Path(path).read_bytes()
    if raw[:4] != b"RIFF":
        raise ValueError("Potrzebny jest plik WAV.")
    try:
        with wave.open(str(path)) as w:
            rate, ch, width, data = w.getframerate(), w.getnchannels(), w.getsampwidth(), w.readframes(w.getnframes())
        kind = 1
    except wave.Error:
        pos, kind = 12, 0
        while pos + 8 <= len(raw):
            size = int.from_bytes(raw[pos + 4:pos + 8], "little")
            if raw[pos:pos + 4] == b"fmt ":
                kind, ch, rate, bits = (int.from_bytes(raw[pos + a:pos + b], "little") for a, b in ((8, 10), (10, 12), (12, 16), (22, 24)))
                width = bits // 8
            elif raw[pos:pos + 4] == b"data":
                data = raw[pos + 8:pos + 8 + size]
            pos += 8 + size + size % 2
        if kind not in (3, 0xFFFE):
            raise ValueError("Nieobsługiwany rodzaj WAV.") from None
    if kind == 1 and width == 2:
        x = np.frombuffer(data, "<i2") / 32768
    elif kind == 1 and width == 3:
        x = (np.frombuffer(data, np.uint8).reshape(-1, 3).astype(np.int32) @ np.array([1 << 8, 1 << 16, 1 << 24])).astype(np.int32) / 2 ** 31
    elif width == 4:
        x = np.frombuffer(data, "<i4") / 2 ** 31 if kind == 1 else np.frombuffer(data, "<f4").astype(np.float64)
    else:
        raise ValueError("Nieobsługiwany WAV, zapisz go jako 16-bitowy.")
    return resample(x.reshape(-1, ch).mean(1), rate, RATE)


def resample(x, a, b):
    if a == b:
        return np.asarray(x, np.float64)
    g = np.gcd(a, b)
    a, b = a // g, b // g
    n = -(-len(x) // a) * a
    s = np.fft.rfft(np.pad(x, (0, n - len(x))))
    m = n // a * b
    return np.fft.irfft(s[:m // 2 + 1] if m < n else np.pad(s, (0, m // 2 + 1 - len(s))), m) * m / n


def bank(n=80, size=512, rate=16000, low=20.):
    mel = lambda f: 1127 * np.log(1 + np.asarray(f) / 700)
    edges = np.linspace(mel(low), mel(rate / 2), n + 2)
    bins = mel(np.arange(size // 2) * rate / size)
    up, down = (bins - edges[:-2, None]) / np.diff(edges)[:-1, None], (edges[2:, None] - bins) / np.diff(edges)[1:, None]
    return np.pad(np.maximum(0, np.minimum(up, down)), ((0, 0), (0, 1)))


def fbank(x16):
    f = np.lib.stride_tricks.sliding_window_view(x16, 400)[::160]
    f = f - f.mean(1, keepdims=True)
    f = np.concatenate((f[:, :1] * .03, f[:, 1:] - .97 * f[:, :-1]), 1) * np.hamming(400)
    return np.log(np.maximum(np.abs(np.fft.rfft(f, 512)) ** 2 @ bank().T, np.finfo(np.float32).eps)).astype(np.float32)


def pitch(x, low=65., high=420., step=240, size=1200):
    f = np.lib.stride_tricks.sliding_window_view(np.pad(x, size // 2), size)[::step] * 1.
    f = (f - f.mean(1, keepdims=True)) * np.hanning(size)
    n = 4096
    r = np.fft.irfft(np.abs(np.fft.rfft(f, n)) ** 2, n)
    own = np.fft.irfft(np.abs(np.fft.rfft(np.hanning(size), n)) ** 2, n)
    a, b = int(RATE / high), int(RATE / low)
    c = r[:, a - 1:b + 2] / (r[:, :1] + 1e-9) / (own[a - 1:b + 2] / own[0])
    peak = (c[:, 1:-1] > c[:, :-2]) & (c[:, 1:-1] >= c[:, 2:])
    score = np.where(peak, c[:, 1:-1] - .02 * np.log2(np.arange(a, b + 1) / a), -1)
    k = score.argmax(1)
    loud = np.sqrt((f ** 2).mean(1))
    ok = (np.take_along_axis(c, k[:, None] + 1, 1)[:, 0] > .55) & (loud > .05 * np.percentile(loud, 95))
    return np.where(ok, RATE / (k + a), 0)


def log_mel(x):
    f = np.lib.stride_tricks.sliding_window_view(np.pad(x, 512, mode="reflect"), 1024)[::256] * np.hanning(1025)[:-1]
    mel = lambda hz: 2595 * np.log10(1 + np.asarray(hz) / 700)
    edges = 700 * (10 ** (np.linspace(mel(0), mel(RATE / 2), 102) / 2595) - 1)
    bins = np.linspace(0, RATE / 2, 513)
    up, down = (bins - edges[:-2, None]) / np.diff(edges)[:-1, None], (edges[2:, None] - bins) / np.diff(edges)[1:, None]
    return np.log(np.maximum(np.abs(np.fft.rfft(f, 1024)) @ np.maximum(0, np.minimum(up, down)).T, 1e-7)).astype(np.float32)


def level(x, p):
    e = np.lib.stride_tricks.sliding_window_view(np.pad(x, 384, mode="reflect"), 768)[::240][:len(p)]
    e = np.log(np.maximum(1e-5, (e ** 2).mean(1) ** .5))
    return LEVEL - float(np.median(e[p[:len(e)] > 0]))


def speech(x):
    p, m = pitch(x), log_mel(x)
    g = level(x, p)
    loud = np.flatnonzero(m.mean(1) > np.percentile(m.mean(1), 95) - 6)
    return np.maximum(m[max(0, loud[0] - 4):loud[-1] + 5] + g, np.log(1e-7)).astype(np.float32)


def room(xs, cap=-42.):
    window, out = np.hanning(1024), []
    for x in xs:
        x = x * np.exp(level(x, pitch(x)))
        f = np.lib.stride_tricks.sliding_window_view(x, 1024)[::256]
        r = np.sqrt((f ** 2).mean(1))
        loud = np.percentile(r, 95)
        f, r = f[r > 1e-4 * loud], r[r > 1e-4 * loud]
        s = (np.abs(np.fft.rfft(f[r <= np.percentile(r, 4)] * window)) ** 2).mean(0) / (window ** 2).sum()
        out.append(s * min(1, (loud * 10 ** (cap / 20)) ** 2 / (2 * s.sum() / 1024)))
    return np.median(out, 0).astype(np.float32)


class Cloner:
    def __init__(self, folder):
        import onnxruntime as ort
        o = ort.SessionOptions()
        o.intra_op_num_threads, o.log_severity_level = 2, 3
        self.speaker, self.film = (ort.InferenceSession(str(Path(folder) / f"{n}.onnx"), o, providers=["CPUExecutionProvider"]) for n in ("speaker", "film"))
        self.listens = any(i.name == "ref" for i in self.film.get_inputs())

    def embed(self, x):
        f = fbank(resample(x, RATE, 16000))
        e = self.speaker.run(None, {self.speaker.get_inputs()[0].name: (f - f.mean(0))[None]})[0][0]
        return e / np.linalg.norm(e)

    def profile(self, xs):
        xs = [xs] if isinstance(xs, np.ndarray) else list(xs)
        parts = [x[i:i + 4 * RATE] for x in xs for i in range(0, max(1, len(x) - 2 * RATE), 2 * RATE)]
        voiced = np.concatenate([p[p > 0] for p in map(pitch, xs)])
        if sum(map(len, xs)) < 3 * RATE or len(voiced) < 80:
            raise ValueError("Za mało mowy w próbce. Potrzeba co najmniej 3 sekund.")
        e = np.stack([self.embed(p) for p in parts])
        mean = e.mean(0) / np.linalg.norm(e.mean(0))
        near = e @ mean
        e = e[near >= np.median(near) - .15].mean(0)
        e /= np.linalg.norm(e)
        f = np.log(voiced)
        ref = np.concatenate([speech(x) for x in xs])[:1500] if self.listens else None
        return self.finish(e, float(np.median(f)), float(np.percentile(f, 84) - np.percentile(f, 16)) / 2, ref)

    def finish(self, emb, mu, spread, ref=None):
        who = np.concatenate((emb * len(emb) ** .5, [(mu - F0_REF) / .3, (spread - .2) / .08])).astype(np.float32)
        return dict(film=self.film.run(None, {"who": who} | ({"ref": ref} if self.listens else {}))[0], f0=np.array([mu, spread]), emb=emb.astype(np.float32))


def main(folder, source, out):
    p = Cloner(folder).profile(load(source))
    np.savez(out, **p)
    print(json.dumps(dict(f0_hz=round(float(np.exp(p["f0"][0])), 1), rozrzut=round(float(p["f0"][1]), 3), bajty=Path(out).stat().st_size)))


if __name__ == "__main__":
    main(*sys.argv[1:4])
