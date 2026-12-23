import numpy as np
import torch
from clone.adapt import cepstrum, synth
from clone.sound import compact, pitch_energy, read_mel
from clone.net import frame_inputs
from versetts.clone import LEVEL
from versetts.tokens import SLOT, expand, tokens

STOPS = {"p", "t", "k", "b", "d", "ɡ", "c", "ɟ", "ts", "tʂ", "tɕ", "dz", "dʐ", "dʑ", "t̪", "d̪", "t̪s̪", "d̪z̪", "pʲ", "bʲ"}

SILENCE = -8.6
STRETCH = 2.


class EverySlot:
    def __init__(self, net):
        self.net = net

    def run(self, names, d):
        y = self.net.run(names, d)[0].copy()
        y[:, 1] = 9
        return [y]


def loudness(mel):
    e = np.log(np.exp(mel).mean(1) + 1e-6)
    return np.convolve(np.pad(e, 1, mode="edge"), np.ones(3) / 3, "valid")


def shape(mel):
    e = np.log(np.exp(mel).mean(1) + 1e-6)
    return np.concatenate((cepstrum(mel), 4 * np.clip((e - np.percentile(e, 95) + 7) / 7, 0, 1.2)[:, None]), 1)


def silences(mel, depth=2.8):
    e = loudness(mel)
    high, low = np.percentile(e, 90), np.percentile(e, 3)
    quiet = e < max(high - depth, low + .25 * (high - low))
    return np.flatnonzero(np.diff(np.pad(quiet.astype(int), 1))).reshape(-1, 2)


def follow(a, b, stay, skip):
    d = ((a ** 2).sum(1)[:, None] + (b ** 2).sum(1) - 2 * a @ b.T).clip(0) ** .5
    n, m = d.shape
    cost, back = np.full((n + 1, m + 1), np.inf), np.zeros((n + 1, m + 1), np.int8)
    cost[0, 0] = 0
    for s in range(2, n + m + 1):
        i = np.arange(max(1, s - m), min(n, s - 1) + 1)
        j = s - i
        opts = np.stack((cost[i - 1, j - 1], cost[i - 1, j] + skip[i - 1], cost[i, j - 1] + stay[i - 1]))
        k = opts.argmin(0)
        cost[i, j], back[i, j] = opts[k, np.arange(len(i))] + d[i - 1, j - 1], k
    out, i, j = np.zeros(m, int), n, m
    while i and j:
        out[j - 1] = i - 1
        k = back[i, j]
        i, j = i - (k != 2), j - (k != 1)
    return out


def align(engine, text, mel, shortest=8, stretch=STRETCH):
    text, prons = engine.front(text)
    net = engine.prosody
    engine.prosody = EverySlot(net)
    phones, dur, p = engine.plan(text, prons)
    engine.prosody = net
    slot, target, quiet = np.array([x == SLOT for x in phones]), shape(mel), silences(mel)
    dur[slot] = np.minimum(dur[slot], 10)
    keep = np.ones(len(dur), bool)
    for turn in range(3):
        d = np.where(slot, np.maximum(dur, 6), np.maximum(dur, 1)) * keep
        syn = synth(engine, [x for x, k in zip(phones, keep) if k], d[keep], {n: v[keep] for n, v in p.items()})
        owner = np.repeat(np.arange(len(d)), d)
        cost = np.where(slot[owner], .1, stretch)
        dur = np.bincount(owner[follow(shape(syn), target, cost, cost)], minlength=len(d))
        if turn == 1:
            end = np.cumsum(dur)
            for i in np.flatnonzero(slot)[1:-1]:
                keep[i] = max((b - a for a, b in quiet if a < end[i] + 3 and b > end[i - 1] - 3), default=0) >= shortest
    cuts = np.cumsum(dur)
    for i in np.flatnonzero(slot & keep)[1:-1]:
        near = [(a, b) for a, b in quiet if a < cuts[i] + 3 and b > cuts[i - 1] - 3]
        a, b = max(near, key=lambda r: r[1] - r[0], default=(cuts[i - 1], cuts[i]))
        a, b = max(a, cuts[i - 2] + 1), min(b - 4 * (phones[i + 1] in STOPS), cuts[i + 1] - 1)
        if b - a >= 3:
            cuts[i - 1], cuts[i] = a, b
    dur = np.diff(np.concatenate(([0], cuts)))
    for i in np.flatnonzero(~slot & (dur < 1)):
        dur[max(range(max(0, i - 2), min(len(dur), i + 3)), key=lambda j: dur[j])] -= 1
        dur[i] = 1
    return phones, tokens(text, prons)[1], dur


def trusted(engine, items, longest=42):
    found = []
    for wav, text in items:
        phones, _, dur = align(engine, text, np.asarray(read_mel(wav)[0]))
        found.append(max(d for d, p in zip(dur, phones) if p != SLOT))
    limit = max(longest, sorted(found)[(len(found) - 1) // 2])
    return [x for x, worst in zip(items, found) if worst <= limit]


def example(engine, wav, text, code):
    mel = np.asarray(read_mel(wav)[0])
    phones, feats, dur = align(engine, text, mel)
    pitch, energy = pitch_energy(wav, len(mel))
    on = dur > 0
    c = compact(dur[on], pitch, energy + LEVEL - float(np.median(energy[pitch > 0])))
    target = np.zeros((len(dur), 7), np.float32)
    target[on] = np.concatenate((np.stack((dur[on], np.ones(on.sum()), c["voiced"], c["energy"]), 1), engine.own[0] + (c["f0"] - engine.shift[0]) / engine.shift[1]), 1)
    return dict(tok=torch.tensor([code[p] for p in phones]), feats=torch.from_numpy(feats), target=torch.from_numpy(target))


def examples(engine, items, level, given=None):
    out = []
    for wav, mel, text in items:
        if given:
            names, dur = given(wav, len(mel))
        else:
            phones, _, dur = align(engine, text, mel)
            on = np.flatnonzero(dur > 0)
            names, dur = [phones[i] for i in on], dur[on]
        pitch, energy = pitch_energy(wav, len(mel))
        g = level - float(np.median(energy[pitch > 0]))
        p, mel, end = compact(dur, pitch, energy + g), mel + g, np.cumsum(dur)
        for i, name in enumerate(names):
            if name == SLOT:
                p["energy"][i] = min(p["energy"][i], SILENCE)
                a, b = end[i] - dur[i], end[i]
                edge = np.minimum(np.arange(b - a) + (3 if i == 0 else 0), np.arange(b - a)[::-1] + (3 if i == len(names) - 1 else 0))
                mel[a:b] -= 4 * np.clip(edge / 3, 0, 1)[:, None]
        idx, aux = frame_inputs(torch.from_numpy(dur).long(), torch.from_numpy(expand(dur, **p)))
        out.append(dict(phones=torch.from_numpy(engine.ids(names)), idx=idx, aux=aux, mel=torch.from_numpy(np.maximum(mel, np.log(1e-7))).float(), names=names, dur=dur))
    return out
