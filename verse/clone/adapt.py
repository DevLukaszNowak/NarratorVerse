import copy
import random
import numpy as np
import torch
from clone.sound import compact, pitch_energy
from clone.voice import run
from clone.net import RATIO, WINDOW, frame_inputs
from versetts.tokens import expand


def cepstrum(mel, n=20):
    m = mel - mel.mean(0)
    k = np.arange(1, n + 1)[:, None] * (np.arange(100) + .5) * np.pi / 100
    c = m @ np.cos(k).T / 10
    return (c - c.mean(0)) / (c.std(0) + .1)


def path(a, b):
    d = ((a ** 2).sum(1)[:, None] + (b ** 2).sum(1) - 2 * a @ b.T).clip(0) ** .5
    n, m = d.shape
    cost, back = np.full((n + 1, m + 1), np.inf), np.zeros((n + 1, m + 1), np.int8)
    cost[0, 0] = 0
    for s in range(2, n + m + 1):
        i = np.arange(max(1, s - m), min(n, s - 1) + 1)
        j = s - i
        opts = np.stack((cost[i - 1, j - 1], cost[i - 1, j] + .1, cost[i, j - 1] + .1))
        k = opts.argmin(0)
        cost[i, j], back[i, j] = opts[k, np.arange(len(i))] + d[i - 1, j - 1], k
    out, i, j = np.zeros(m, int), n, m
    while i and j:
        out[j - 1] = i - 1
        k = back[i, j]
        i, j = i - (k != 2), j - (k != 1)
    return out


def align(engine, text, mel, rounds=2):
    phones, dur, p = engine.plan(*engine.front(text))
    target = cepstrum(mel)
    for _ in range(rounds):
        idx = np.repeat(np.arange(len(dur)), dur)
        syn = synth(engine, phones, dur, p)
        owner = idx[path(cepstrum(syn), target)]
        dur = np.maximum(1, np.bincount(owner, minlength=len(dur)))
        while dur.sum() > len(mel):
            dur[dur.argmax()] -= 1
        dur[-1] += len(mel) - dur.sum()
    return phones, dur


def synth(engine, phones, dur, p):
    idx, aux = frame_inputs(torch.from_numpy(np.asarray(dur)).long(), torch.from_numpy(expand(dur, **p)))
    return engine.voice.run(None, {"phones": engine.ids(phones), "idx": idx.numpy(), "aux": aux.numpy(), "film": engine.film})[0]


def examples(engine, items, level):
    out = []
    for wav, mel, text in items:
        phones, dur = align(engine, text, mel)
        pitch, energy = pitch_energy(wav, len(mel))
        g = level - float(np.median(energy[pitch > 0]))
        pros = expand(dur, **compact(dur, pitch, energy + g))
        idx, aux = frame_inputs(torch.from_numpy(dur).long(), torch.from_numpy(pros))
        out.append(dict(phones=torch.from_numpy(engine.ids(phones)), idx=idx, aux=aux, mel=torch.from_numpy(np.maximum(mel + g, np.log(1e-7))).float(), names=phones, dur=dur))
    return out


def crops(pairs, count, rng):
    at = [(r, f, rng.randrange(len(r) - WINDOW)) for r, f in (pairs[i % len(pairs)] for i in range(count))]
    return (torch.stack(x) for x in zip(*((r[t:t + WINDOW], f[t:t + WINDOW]) for r, f, t in at)))


def tune(net, film, train, test, steps=300, lr=2e-3, deep=None, deep_lr=2e-4, anchor=.05, pull=.02, dev="cpu", critic=None, warm=60, ratio=RATIO, replay=(), every=3, crop=384, patches=8, apart=False, late=0., guard=False, tell=None):
    torch.manual_seed(0)
    rng = random.Random(0)
    net = copy.deepcopy(net).to(dev).eval()
    for p in net.parameters():
        p.requires_grad_(False)
    base = torch.as_tensor(film, device=dev).float()
    film = base.clone().requires_grad_(True)
    borrowed = base.clone().requires_grad_(True)
    groups = [dict(params=[film, borrowed] if apart else [film], lr=lr)]
    some = [p for m in [*net.encoder, *net.frames][-deep - 2:] for p in m.parameters()] if deep is not None else []
    start = [p.detach().clone() for p in some]
    for p in some:
        p.requires_grad_(True)
    if deep is not None:
        groups.append(dict(params=some, lr=deep_lr))
    opt = torch.optim.Adam(groups, betas=(.8, .95))
    if critic is not None:
        critic = copy.deepcopy(critic).to(dev)
        watch = torch.optim.Adam(critic.parameters(), lr=2e-4, betas=(.5, .9))
    move = lambda c: {k: v.to(dev) if torch.is_tensor(v) else v for k, v in c.items()}
    train, test, replay = ([move(c) for c in cs] for cs in (train, test, replay if deep is not None else ()))
    make = lambda c, f: run(net, c["phones"], c["idx"], c["aux"], f)
    real = lambda c: (c["mel"] - net.mean) / net.scale
    whose = lambda c: borrowed if apart and c.get("teacher") else film
    score = lambda cs: float(sum(((make(c, whose(c)) - real(c)) * net.scale).abs().mean() for c in cs) / max(1, len(cs)))
    history = []
    for step in range(steps + 1):
        if step % max(1, steps // 5) == 0:
            with torch.no_grad():
                history.append((step, round(score(train), 4), round(score(test), 4)))
        if step == steps:
            break
        if tell and step % 25 == 0:
            tell(step, steps)
        for g, top in zip(opt.param_groups, (lr, deep_lr)):
            g["lr"] = top * min(1, (step + 1) / 20) * (1 - .9 * step / steps)
        old = replay and step % every == every - 1
        if step == int(steps * (1 - late)) and any(not c.get("teacher") for c in train):
            own, guide = [c for c in train if not c.get("teacher")], [c for c in train if c.get("teacher")]
            train = [x for i, c in enumerate(guide or own) for x in ([own[(3 * i + k) % len(own)] for k in range(3)] + [c] if guard and guide else own if i == 0 else [])]
        c = replay[step // every % len(replay)] if old else train[(step - step // every if replay else step) % len(train)]
        if len(c["idx"]) > crop:
            t = rng.randrange(len(c["idx"]) - crop)
            c = dict(c, **{k: c[k][t:t + crop] for k in ("idx", "aux", "mel")})
        x, y = real(c), make(c, c["film"] if old else whose(c))
        loss = (y - x).abs().mean() + .25 * (y - x).diff(dim=0).abs().mean()
        if critic is not None and step >= warm:
            r, f = crops([(x, y)], patches, rng)
            judged = ((critic(r) - 1) ** 2).mean() + (critic(f.detach()) ** 2).mean()
            watch.zero_grad()
            judged.backward()
            watch.step()
            critic.requires_grad_(False)
            adv = ((critic(f) - 1) ** 2).mean()
            critic.requires_grad_(True)
            a, b = (torch.autograd.grad(z, y, retain_graph=True)[0].norm() for z in (loss, adv))
            loss = loss + (ratio * a / (b + 1e-8)).clamp(max=50).detach() * adv
        loss = loss + pull * ((film - base) ** 2).mean() * 100 + (pull * ((borrowed - base) ** 2).mean() * 100 if apart else 0.) + sum(((p - s) ** 2).sum() for p, s in zip(some, start)) * anchor
        opt.zero_grad()
        loss.backward()
        opt.step()
    return film.detach().cpu().numpy(), net.cpu(), history
