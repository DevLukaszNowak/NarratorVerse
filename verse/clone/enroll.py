import time
from pathlib import Path
import numpy as np
import onnx
import torch
from clone.adapt import examples, tune
from clone.critic import Judge
from clone.voice import CloneVoice, describe
from clone.net import Patch, frame_inputs
from clone.sound import read_mel
from versetts.clone import Cloner, load, room
from versetts.engine import Engine

LEVEL = -3.600924253463745


def network(path):
    v = torch.load(path, weights_only=True, map_location="cpu")
    net = CloneVoice(len(v["vocab"]), **v["size"]).eval()
    net.load_state_dict(v["state"])
    return net


class Familiar(torch.nn.Module):
    def __init__(self, critic, who):
        super().__init__()
        self.critic = critic
        self.register_buffer("who", who[None])

    def forward(self, mel):
        return self.critic(mel, self.who.expand(len(mel), -1))


def rehearse(path):
    out = []
    for c in torch.load(path, weights_only=True):
        idx, aux = frame_inputs(c["dur"].long(), c["prosody"])
        out.append(dict(phones=c["phones"], idx=idx, aux=aux, mel=c["mel"].float(), film=c["film"].float()))
    return out


def personal(folder, out, net, film, profile):
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    graph = onnx.load(Path(folder) / "voice.onnx")
    state = net.state_dict()
    for t in graph.graph.initializer:
        if (name := t.name.removeprefix("net.")) in state:
            t.CopyFrom(onnx.numpy_helper.from_array(state[name].numpy(), t.name))
    onnx.save(graph, out / "voice.onnx")
    for f in Path(folder).iterdir():
        if f.name not in ("voice.onnx", "default.npz", "film.onnx", "speaker.onnx"):
            (out / f.name).unlink(missing_ok=True)
            try:
                (out / f.name).hardlink_to(f)
            except OSError:
                (out / f.name).symlink_to(f.resolve())
    np.savez(out / "default.npz", **dict(profile, film=film.astype(np.float32)))


def enroll(folder, train, pairs, out, steps=2000, dev="cpu", teacher=(), **k):
    began = time.time()
    engine, train = Engine(folder, threads=4), Path(train)
    real = [load(w) for w, _ in pairs if w not in teacher] or [load(w) for w, _ in pairs]
    profile = Cloner(folder).profile(real) | dict(room=room(real))
    engine.use(profile)
    items = examples(engine, [(w, read_mel(w)[0].numpy(), t) for w, t in pairs], LEVEL)
    for (w, _), c in zip(pairs, items):
        c["teacher"] = w in teacher
    seen = torch.load(train / "critic.pt", weights_only=True)
    critic = Judge(32) if any(k.startswith("know") for k in seen) else Patch(32)
    critic.load_state_dict(seen)
    if isinstance(critic, Judge):
        critic = Familiar(critic, describe(torch.from_numpy(profile["emb"]), profile["f0"]))
    ready = time.time()
    film, net, history = tune(network(train / "last.pt"), engine.film, items, items[:1], steps, dev=dev, critic=critic, replay=rehearse(train / "replay.pt"),
                              **(dict(deep=8, deep_lr=5e-4, ratio=1., anchor=.01) | k))
    personal(folder, out, net, film, profile)
    return dict(przygotowanie=round(ready - began, 1), uczenie=round(time.time() - ready, 1), blad=[history[0][1], history[-1][1]])
