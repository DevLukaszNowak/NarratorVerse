import json
import re
from contextlib import nullcontext
from pathlib import Path
import numpy as np
import onnxruntime as ort
from .frontend import Frontend
from .interjections import RISE, VOICELESS, Sound
from .tokens import LONG, PUNCT, SLOT, breaks, expand, split, thirds, tokens

FALLBACK = {"ŋ": "n̪", "ɟ": "ɡ", "dʐ": "d̪z̪", "j̃": "j", "fʲ": "f", "ç": "x", "ʎ": "l", "rʲ": "r", "tʲ": "t̪", "ʔ": SLOT}
HOP, SIZE, MARGIN = 256, 1024, 29
BLOCKS = (16, 64, 128)
VOWELS = set("aɛiɨɔu")
SONORANTS = {"rn", "n̪", "m", "mʲ", "l", "r", "w", "j", "ɲ", "ʎ", "ŋ", "v", "vʲ"}
DRAWN = 42
TRILL = 1.6
VOICED_LEVEL = .1
FADE = 1200
WINDOW = np.hanning(SIZE + 1)[:-1].astype(np.float32)
LIMIT = 150


def pieces(text):
    out = []
    for part in re.findall(r"[^.!?…]+(?:[.!?…]+[\"”»)]*|$)", text) or [text]:
        while len(part) > 2 * LIMIT:
            cut = max(part.rfind(c, LIMIT // 2, 2 * LIMIT) for c in ",;:–")
            cut = cut + 1 if cut > 0 else part.rfind(" ", LIMIT // 2, 2 * LIMIT) + 1 or 2 * LIMIT
            out.append(part[:cut])
            part = part[cut:]
        if out and len(out[-1]) + len(part) <= LIMIT:
            out[-1] += part
        else:
            out.append(part)
    joined = []
    for part in out:
        if joined and (re.search(r"(\d|\b(ul|np|itd|itp|dr|mr|mrs|tzn|m\.in|r))\.$", joined[-1], re.I) or not re.search(r"\w", part)):
            joined[-1] += part
        else:
            joined.append(part)
    return [p for p in joined if re.search(r"\w", p)]


def istft(re_, im):
    frames = np.fft.irfft(re_ + 1j * im, SIZE, axis=1).astype(np.float32) * WINDOW
    n = len(frames)
    total, weight = np.zeros((n + 3) * HOP, np.float32), np.zeros((n + 3) * HOP, np.float32)
    square = WINDOW ** 2
    for k in range(4):
        total[k * HOP:(k + n) * HOP] += frames[:, k * HOP:(k + 1) * HOP].reshape(-1)
        weight[k * HOP:(k + n) * HOP] += np.tile(square[k * HOP:(k + 1) * HOP], n)
    return total[SIZE // 2:(n + 1) * HOP] / weight[SIZE // 2:(n + 1) * HOP]


def hiss(power, n=48000):
    size = np.sqrt(n * np.interp(np.linspace(0, len(power) - 1, n // 2 + 1), np.arange(len(power)), power))
    return np.fft.irfft(size * np.exp(2j * np.pi * np.random.default_rng(0).random(len(size))), n).astype(np.float32)


def glide(f0, voiced, dur, reach=25., width=1.3):
    on = voiced > .5
    if not on.any():
        return f0
    every = thirds(dur)[1]
    at, own, phrase = every[on], f0[on], np.cumsum(voiced == 0)[on]
    level = own.mean(1)
    near = np.exp(-.5 * ((at[:, 1:2] - at[:, 1]) / reach) ** 2) * (phrase[:, None] == phrase) * (dur * voiced)[on]
    slow = near @ level / near.sum(1)
    line = slow + (level - slow) * width
    first = np.diff(phrase, prepend=-1) != 0
    last = np.append(first[1:], True)
    x = np.concatenate((at[:, 1], at[first, 0], at[last, 2]))
    y = np.concatenate((line, (line + own[:, 0] - level)[first], (line + own[:, 2] - level)[last]))
    order = np.argsort(x)
    return np.interp(every, x[order], y[order]).astype(np.float32)


def full(phones, voiced, floor=.95):
    sound = np.array([p in VOWELS or p in SONORANTS and v > .4 for p, v in zip(phones, voiced)])
    return np.where(sound, np.maximum(voiced, floor), voiced).astype(np.float32)


def master(pcm, gain, ceiling=.94, step=64):
    x = pcm * gain
    n = -(-len(x) // step)
    peak = np.abs(np.pad(x, (0, n * step - len(x)))).reshape(n, step).max(1)
    wide = np.lib.stride_tricks.sliding_window_view(np.pad(peak, 5), 11).max(1)
    cut = np.minimum(1, ceiling / np.maximum(wide, 1e-6))
    smooth = np.convolve(np.pad(cut, 3, mode="edge"), np.array([1, 2, 3, 4, 3, 2, 1]) / 16, "valid")
    return (x * np.interp(np.arange(len(x)), (np.arange(n) + .5) * step, smooth)).astype(np.float32)


class Engine:
    rate = 24000

    def __init__(self, folder=None, threads=1, user=None, gain=5.5):
        folder = Path(folder or Path(__file__).with_name("model"))
        options = ort.SessionOptions()
        options.intra_op_num_threads, options.inter_op_num_threads = threads, 1
        options.add_session_config_entry("session.intra_op.allow_spinning", "0")
        options.enable_mem_pattern = False
        options.log_severity_level = 3
        load = lambda name: ort.InferenceSession(str(folder / f"{name}.onnx"), options, providers=["CPUExecutionProvider"])
        self.prosody, self.voice, self.vocos = map(load, ("prosody", "voice", "vocos"))
        config = json.loads((folder / "config.json").read_text())
        self.code = {p: i for i, p in enumerate(config["phones"])}
        self.limits, self.gain = config["limits"], gain
        self.front = Frontend(folder, user)
        self.own = config.get("f0", (-.208, .099))
        self.cloning = any(i.name == "film" for i in self.voice.get_inputs())
        self.shift, self.film, self.room = (0., 1.), None, None
        if self.cloning:
            self.use(folder / "default.npz")

    def use(self, profile):
        if not self.cloning:
            raise ValueError("Ten model nie obsługuje klonowania.")
        with (np.load(profile) if isinstance(profile, (str, Path)) else nullcontext(profile)) as p:
            film, (mu, spread) = np.asarray(p["film"], np.float32), np.asarray(p["f0"], float)
            self.room = hiss(p["room"]) * self.gain if "room" in p else None
        self.film, self.shift = film, (mu - float(np.log(140.)), float(np.clip(spread / self.own[1], .65, 1.6)))

    def ids(self, phones):
        return np.array([self.code[p if p in self.code else FALLBACK[p]] for p in phones], np.int64)

    def plan(self, text, prons, tempo=1.):
        return self.drawn(text, prons, tempo)[:3]

    def drawn(self, text, prons, tempo=1.):
        phones, feats, owner = tokens(text, prons)
        stretch = np.array([1.6 ** p.count(LONG) for p in phones])
        phones = [p.rstrip(LONG) for p in phones]
        y = self.prosody.run(None, {"phones": self.ids(phones), "feats": feats})[0]
        slot = np.array([p == SLOT for p in phones])
        low = np.array([1 if s else self.limits.get(p, 2) for p, s in zip(phones, slot)])
        dur = np.maximum(low, np.rint(np.exp(y[:, 0]) * stretch / tempo)).astype(int)
        y[stretch > 2, 6] = np.maximum(y[stretch > 2, 6], VOICED_LEVEL)
        dur = np.where(stretch > 2, np.maximum(dur, round(DRAWN / tempo)), dur)
        y[np.flatnonzero(slot)[1:], 1] += breaks(text)
        keep = ~slot | (y[:, 1] > 0)
        keep[0], keep[-1] = True, True
        dur[0], dur[-1] = min(dur[0], 2), max(dur[-1], 12)
        voiced = np.where(slot, 0, np.maximum(stretch > 2, 1 / (1 + np.exp(-y[:, 5])))).astype(np.float32)
        f0 = y[:, 2:5] * .2
        center = (f0.mean(1) * voiced).sum() / max(voiced.sum(), 1e-3)
        f0 = (center + .45 * np.tanh((f0 - center) / .45)).astype(np.float32)
        fixed = np.zeros(len(phones), bool)
        for i, (pron, (_, mark)) in enumerate(zip(prons, split(text))):
            if isinstance(pron, Sound):
                loudly = 1.2 if mark == PUNCT["!"] else 1.
                tones = RISE if mark == PUNCT["?"] else [t * loudly ** 2 + (1.5 if loudly > 1 else 0) for t in pron.tune]
                at = np.flatnonzero(owner == i)
                fixed[at] = True
                dur[at] = np.maximum(2, np.rint(np.array(pron.frames) / tempo * (1 if 2 in pron.frames else loudly))).astype(int)
                voiced[at] = [.01 if p in VOICELESS else 1. for p in pron]
                loud = at[voiced[at] > .5]
                y[loud, 6] = np.maximum(y[loud, 6], VOICED_LEVEL)
                y[[k for k in at[1::2] if phones[k] == phones[k - 1]], 6] -= TRILL
                f0[at] = self.tune(pron, dur[at], voiced[at] > .5, tones, center if any(not isinstance(p, Sound) for p in prons) else self.own[0])
        if self.film is not None:
            f0 = (self.shift[0] + (f0 - self.own[0]) * self.shift[1]).astype(np.float32)
        return [p for p, k in zip(phones, keep) if k], dur[keep], dict(f0=f0[keep], voiced=voiced[keep], energy=y[keep, 6] * 2 - 4), fixed[keep]

    @staticmethod
    def tune(pron, dur, on, tones, center):
        every = thirds(dur)[1]
        first, last = (every[on][0, 0], every[on][-1, 2]) if on.any() else (0, 1)
        return center + np.interp(every, np.linspace(first, last, len(tones)), tones) * np.log(2) / 12

    def mel(self, text, tempo=1.):
        phones, dur, prosody, fixed = self.drawn(*self.front(text), tempo)
        if self.cloning:
            prosody["voiced"] = full(phones, prosody["voiced"])
            smooth = glide(prosody["f0"], prosody["voiced"], dur, 25 / tempo)
            prosody["f0"] = np.where(fixed[:, None], prosody["f0"], smooth).astype(np.float32)
        idx = np.repeat(np.arange(len(dur)), dur)
        length = dur[idx].astype(np.float32)
        offset = (np.arange(len(idx)) - (np.cumsum(dur) - dur)[idx]).astype(np.float32)
        pos = (offset + .5) / length
        f0, voiced, energy = expand(dur, **prosody).T
        aux = np.stack((f0 / .24, voiced * 2 - 1, (energy + 4) / 2, pos * 2 - 1, np.sin(pos * np.pi),
                        np.log(length) - 1.6, 1 / (offset + 1), 1 / (length - offset)), 1).astype(np.float32)
        return self.voice.run(None, {"phones": self.ids(phones), "idx": idx.astype(np.int64), "aux": aux} | ({"film": self.film} if self.cloning else {}))[0]

    def decode(self, mel):
        return master(istft(*self.vocos.run(None, {"mel": mel})), self.gain)

    def stream(self, text, tempo=1., stop=lambda: False):
        parts, done = pieces(text), 0
        for k, part in enumerate(parts):
            if stop():
                return
            mel = self.mel(part, tempo)
            last, pos, n = len(mel) - 1, 0, 0
            while pos < last:
                if stop():
                    return
                end = min(last, pos + BLOCKS[min(n, len(BLOCKS) - 1)])
                start = max(0, pos - MARGIN)
                pcm = self.decode(mel[start:end + MARGIN + 1])
                block = pcm[(pos - start) * HOP:(end - start) * HOP]
                if self.room is not None:
                    at = done + np.arange(len(block))
                    fade = np.minimum(1, at / FADE)
                    if end == last and k == len(parts) - 1:
                        fade = np.minimum(fade, np.arange(len(block), 0, -1) / FADE)
                    block = np.clip(block + self.room[at % len(self.room)] * fade, -1, 1).astype(np.float32)
                    done += len(block)
                yield block
                pos, n = end, n + 1

    def pcm(self, text, tempo=1., stop=lambda: False):
        for block in self.stream(text, tempo, stop):
            yield np.rint(np.clip(block, -1, 1) * 32767).astype("<i2").tobytes()
