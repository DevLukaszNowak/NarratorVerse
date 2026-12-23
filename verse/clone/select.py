import json
from pathlib import Path
import numpy as np
from clone.sound import write
from versetts.clone import RATE, resample

FRAME, WINDOW, HOP = 270, 160000, 16000
SETS = (), (0,), (1,), (2,), (0, 1), (0, 2), (1, 2)
GAP, SHORT, SURE = .3, 1.2, .35


def others(x, session):
    x = resample(x, RATE, 16000).astype(np.float32)
    total = len(x) // FRAME + 2
    score, weight = np.zeros(total), np.zeros(total)
    for a in range(0, max(1, len(x) - WINDOW + HOP), HOP):
        part = x[a:a + WINDOW]
        p = np.exp(session.run(None, {session.get_inputs()[0].name: np.pad(part, (0, WINDOW - len(part)))[None, None]})[0][0])
        main = np.argmax([sum(p[:, k].sum() for k, who in enumerate(SETS) if s in who) for s in range(3)])
        other = sum(p[:, k] for k, who in enumerate(SETS) if any(s != main for s in who))
        first = a // FRAME
        n = min(len(p), total - first)
        w = np.hanning(len(p) + 2)[1:-1][:n] + .05
        score[first:first + n] += other[:n] * w
        weight[first:first + n] += w
    return score / np.maximum(weight, 1e-9)


def runs(mask):
    return np.flatnonzero(np.diff(np.pad(mask.astype(int), 1))).reshape(-1, 2)


def pauses(x, step=240):
    e = np.sqrt((x[:len(x) // step * step].reshape(-1, step) ** 2).mean(1))
    e = np.convolve(e, np.ones(3) / 3, "same")
    return [(a * step / RATE, b * step / RATE) for a, b in runs(e < np.percentile(e, 90) * 10 ** (-19 / 20)) if (b - a) * step / RATE >= GAP]


def intruders(x, session):
    return [(a * FRAME / 16000 - .1, b * FRAME / 16000 + .1) for a, b in runs(others(x, session) > .2)]


def fragments(x, words, session, longest=12., busy=None):
    busy = intruders(x, session) if busy is None else busy
    rests = pauses(x)
    groups, end = [[]], None
    for a, b, word, sure in words:
        rest = next((r for r in rests if end is not None and r[0] < (a + b) / 2 and r[1] > end - .15 and r[0] > end - .6), None)
        between = end is not None and any(p < a and q > end for p, q in busy)
        if groups[-1] and (rest or between or b - groups[-1][0][0] > longest):
            groups.append([])
        if sure < SURE or any(c.isdigit() for c in word) or any(p < b and q > a for p, q in busy):
            if groups[-1]:
                groups.append([])
        else:
            groups[-1].append((a, b, word))
        end = b
    out = []
    for g in groups:
        if not g:
            continue
        a, b = g[0][0], g[-1][1]
        for p, q in rests:
            if p < a < q:
                a = q
            if p < b < q or a < p and b - .6 < p < b:
                b = p
        if b - a >= SHORT:
            out.append((a, b, "".join(w for _, _, w in g).strip()))
    return out


def cut(x, a, b):
    part = x[max(0, int((a - .06) * RATE)):int((b + .08) * RATE)].astype(np.float32)
    edge = np.linspace(0, 1, 480, dtype=np.float32)
    part[:480] *= edge
    part[-480:] *= edge[::-1]
    return part


def save(folder, x, found):
    folder, rows = Path(folder), []
    folder.mkdir(parents=True, exist_ok=True)
    for i, (a, b, text) in enumerate(found):
        write(folder / f"{i:03}.wav", cut(x, a, b))
        rows.append((str(folder / f"{i:03}.wav"), text))
    (folder / "fragmenty.json").write_text(json.dumps(rows, ensure_ascii=False, indent=1))
    return rows
