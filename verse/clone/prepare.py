import os
import time
import numpy as np
import torch
from clone import enroll as voice, rhythm
from clone.bake import bake
from clone.manner import LIMITS, Spoken, leaning, tune
from clone.manner_model import adopt, load_manner
from versetts.clone import Cloner, load
from versetts.engine import Engine

HOME = os.environ.get("VERSETTS_CLONE", "")
BASE, TRAIN, MANNER, READER = (f"{HOME}/{n}" for n in ("base", "train", "manner.pt", "reader.pt"))


def mixed(teacher, real, share):
    turns = max(1, round(len(teacher) * share / len(real))) if teacher else 1
    return [x for i in range(turns) for x in teacher[i::turns] + real]


FEW = 20


def span(clips):
    t = torch.cat([c["target"][(c["target"][:, 1] == 1) & (c["feats"][:, 10] == 0) & (c["target"][:, 2] > .5)] for c in clips])
    if len(t) < FEW:
        return None
    pitch, order = t[:, 4:7].mean(1).sort()
    share = torch.cumsum(t[order, 0], 0) / t[:, 0].sum()
    return [float(pitch[torch.searchsorted(share, q).clamp(max=len(pitch) - 1)]) for q in (.5, .16, .84)]


def register(borrowed, own):
    there, here = span(borrowed), span(own)
    if not there or not here:
        return borrowed
    (was, low, high), (now, bottom, top) = there, here
    scale = float(np.clip((top - bottom) / max(high - low, 1e-3), .8, 1.25))
    out = []
    for c in borrowed:
        t, said = c["target"].clone(), c["target"][:, 1] == 1
        t[said, 4:7] = now + (t[said, 4:7] - was) * scale
        out.append(dict(c, target=t))
    return out


def prepare(folder, real, teacher=(), steps=None, threads=4, dev="cpu", tell=None):
    began, teacher = time.time(), list(teacher)
    torch.set_num_threads(threads)
    engine = Engine(BASE, threads=threads)
    cloner = Cloner(BASE)
    engine.use(cloner.profile([load(w) for w, _ in real]))
    kept = rhythm.trusted(engine, real)
    engine.use(cloner.profile([load(w) for w, _ in kept]))
    net, reader, code = load_manner(MANNER, READER)
    own, borrowed = ([rhythm.example(engine, w, t, code) for w, t in part] for part in (kept, teacher))
    if borrowed:
        borrowed = register(borrowed, own)
    torch.set_num_threads(1)
    net, _ = tune(adopt(net, reader, own), mixed(borrowed, own, .5), steps=300, anchor=1., lr=3e-4)
    spoken = Spoken(net, *np.clip(leaning(net, own), *LIMITS))
    torch.set_num_threads(threads)
    voice.examples = rhythm.examples
    voice.enroll(BASE, TRAIN, mixed(teacher, kept, .35), folder, steps or (3000 if teacher else 1500), dev, deep=11, anchor=.001, deep_lr=5e-4, ratio=1.,
                 teacher={w for w, _ in teacher}, apart=bool(teacher), late=.4 if teacher else 0., guard=True, tell=tell)
    bake(spoken, folder)
    return dict(fragmenty=len(kept), odrzucone=len(real) - len(kept), sekundy=round(time.time() - began))
