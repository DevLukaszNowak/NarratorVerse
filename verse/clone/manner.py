import copy
import random
import numpy as np
import torch
from clone.net import pad, prosody_parts

HUSH = -2.3
LIMITS = (-.15, -2, -.4, 1, 1, 1), (.15, 2, .7, 1.6, 1.5, 1.4)


def flatness(net, clips):
    n = torch.tensor([len(c["tok"]) for c in clips])
    mask = pad([torch.ones(int(k), 1) for k in n], "cpu")
    tok, feats, t = (pad([c[k] for c in clips], "cpu") for k in ("tok", "feats", "target"))
    y, out = net.batch(tok, feats, mask, n), 0.
    say = (t[..., 1] == 1) & (feats[..., 10] == 0) & (mask[..., 0] > 0)
    for on, a, b in ((say, y[..., 0], t[..., 0].clamp(min=1).log()), (say, y[..., 6], (t[..., 3] + 4) / 2), (say & (t[..., 2] > .5), y[..., 2:5].mean(-1), t[..., 4:7].mean(-1) / .2)):
        out = out + sum((p[m].std().log() - r[m].std().clamp(min=.05).log()).abs() for p, r, m in zip(a, b, on) if m.sum() > 8) / len(clips)
    return out


def tune(net, clips, steps=400, lr=3e-4, anchor=3., batch=8, seed=0, vivid=0.):
    torch.manual_seed(seed)
    rng, net = random.Random(seed), copy.deepcopy(net).train()
    start = [p.detach().clone() for p in net.parameters()]
    opt = torch.optim.AdamW(net.parameters(), lr=lr, betas=(.9, .98), weight_decay=0)
    first = last = 0
    for step in range(steps):
        opt.param_groups[0]["lr"] = lr * min(1, (step + 1) / 20) * (1 - .9 * step / steps)
        some = [rng.choice(clips) for _ in range(batch)]
        parts = prosody_parts(net, some, "cpu")
        data = sum(parts[k] for k in ("dur", "pause", "f0", "energy")) + .3 * parts["voiced"]
        loss = data + (vivid * flatness(net, some) if vivid else 0.) + anchor * sum(((p - s) ** 2).sum() for p, s in zip(net.parameters(), start)) / 100
        opt.zero_grad()
        loss.backward()
        torch.nn.utils.clip_grad_norm_(net.parameters(), 1.)
        opt.step()
        first, last = first or float(data.detach()), .95 * (last or float(data.detach())) + .05 * float(data.detach())
    return net.eval(), (round(first, 3), round(last, 3))


def leaning(net, clips):
    D, S, L, R, P, B, E = [], [], [], [], [], [], []
    with torch.no_grad():
        for c in clips:
            y, t = net(c["tok"], c["feats"]), c["target"]
            slot = c["feats"][:, 10] == 1
            slot[0] = True
            on = t[:, 1] == 1
            say, gap = on & ~slot, on & slot
            gap[0] = gap[-1] = False
            D.append(t[say, 0].log() - y[say, 0])
            L.append(t[gap, 0].log() - y[gap, 0])
            inner = slot.clone()
            inner[0] = inner[-1] = False
            S.append(torch.stack((y[inner, 1], on[inner].float()), 1))
            v = say & (t[:, 2] > .5)
            R.append(t[v, 4:7] - t[v, 4:7].mean())
            P.append(y[v, 2:5] * .2 - y[v, 2:5].mean() * .2)
            for keep, real, own in ((B, t[say, 0].log(), y[say, 0]), (E, (t[say, 3] + 4) / 2, y[say, 6])):
                keep.append(torch.stack((real - real.mean(), own - own.mean())))
    S, L = torch.cat(S), torch.cat(L)
    k = int(S[:, 1].sum())
    top = S[:, 0].sort(descending=True).values
    cut = float((top[max(0, k - 1)] + top[min(k, len(top) - 1)]) / 2) if k else 0.
    far = lambda a, b: 1 + .6 * (float(a.std() / b.std()) - 1)
    wide, beat, punch = far(torch.cat(R), torch.cat(P)), far(*torch.cat(B, 1)), far(*torch.cat(E, 1))
    return np.array([float(torch.cat(D).mean()), cut, float(L.mean()) if len(L) > 1 else 0., wide, beat, punch])


class Spoken:
    beat = punch = 1.

    def __init__(self, net, slow=0., cut=0., rest=0., wide=1., beat=1., punch=1.):
        self.net, self.slow, self.cut, self.rest, self.wide, self.beat, self.punch = net, slow, cut, rest, wide, beat, punch

    def run(self, _, d):
        with torch.no_grad():
            y = self.net(torch.from_numpy(d["phones"]), torch.from_numpy(d["feats"])).numpy()
        gap = d["feats"][:, 10] == 1
        gap[0] = True
        for k, far in ((0, self.beat), (6, self.punch)):
            y[~gap, k] = y[~gap, k].mean() + (y[~gap, k] - y[~gap, k].mean()) * far
        y[gap, 6] = np.minimum(y[gap, 6], HUSH)
        gap[0] = gap[-1] = False
        y[:, 0] += np.where(gap, self.rest, self.slow)
        y[gap, 1] -= self.cut
        w = (1 / (1 + np.exp(-y[:, 5])))[:, None]
        mid = (y[:, 2:5] * w).sum() / (3 * w.sum())
        up = y[:, 2:5] - mid
        y[:, 2:5] = mid + np.where(up > 0, up * self.wide, up)
        return [y]
