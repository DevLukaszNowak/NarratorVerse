import torch
from torch import nn
from torch.nn import functional as F
from clone.net import Prosody, pad


class Manner(nn.Module):
    def __init__(self, vocab, size=64, width=128):
        super().__init__()
        self.phones, self.inputs = nn.Embedding(vocab, width), nn.Linear(12 + 9, width)
        self.convs = nn.ModuleList(nn.Conv1d(width, width, 5, padding=2) for _ in range(2))
        self.score, self.out = nn.Linear(width, 4), nn.Linear(4 * width, size)

    def forward(self, tok, feats, seen, mask):
        h = self.phones(tok) + self.inputs(torch.cat((feats, seen), -1))
        for c in self.convs:
            h = h + F.gelu(c((h * mask).transpose(1, 2)).transpose(1, 2))
        a = self.score(h).masked_fill(mask < .5, -1e4).softmax(1)
        return self.out((a.transpose(1, 2) @ h).flatten(1))


class SpokenAs(nn.Module):
    def __init__(self, vocab, size=64, width=192):
        super().__init__()
        self.base, self.style = Prosody(vocab, 12, width=width), Manner(vocab, size)
        self.film = nn.Linear(size, 5 * 2 * width)
        nn.init.zeros_(self.film.weight), nn.init.zeros_(self.film.bias)
        self.width = width

    def batch(self, tok, feats, mask, n, style):
        b = self.base
        f = self.film(style).view(len(style), 5, 2, 1, self.width)
        bend = lambda h, i: h * (1 + f[:, i, 0]) + f[:, i, 1]
        h = bend(b.phones(tok) + b.inputs(feats), 0)
        for i, block in enumerate(b.blocks, 1):
            h = bend(block(h, mask), i)
        packed = nn.utils.rnn.pack_padded_sequence(h, n, batch_first=True, enforce_sorted=False)
        ctx = nn.utils.rnn.pad_packed_sequence(b.context(packed)[0], batch_first=True, total_length=h.shape[1])[0]
        return b.out(bend(h + ctx, 4))


def seen(base, c):
    y, t = base(c["tok"], c["feats"]), c["target"]
    on, slot = t[:, 1:2], c["feats"][:, 10:11]
    v = on * (t[:, 2:3] > .5) * (1 - slot)
    return torch.cat((on, v, on * (t[:, :1].clamp(min=1).log() - y[:, :1]), slot * (on - torch.sigmoid(y[:, 1:2])), v * (t[:, 4:7] / .2 - y[:, 2:5]), on * ((t[:, 3:4] + 4) / 2 - y[:, 6:7]), t[:, :1].clamp(min=1).log() - 1.5), 1)


def stack(cs, dev):
    n = torch.tensor([len(c["tok"]) for c in cs])
    return pad([c["tok"] for c in cs], dev), pad([c["feats"] for c in cs], dev), pad([torch.ones(int(k), 1) for k in n], dev), n


def heard(net, groups, dev):
    join = [{k: torch.cat([c[k] for c in g]) for k in ("tok", "feats", "seen")} for g in groups]
    tok, feats, mask, _ = stack(join, dev)
    return net.style(tok, feats, pad([c["seen"] for c in join], dev), mask)


class Fixed(nn.Module):
    def __init__(self, net, style):
        super().__init__()
        self.net, self.style = net, nn.Parameter(style)

    def batch(self, tok, feats, mask, n):
        return self.net.batch(tok, feats, mask, n, self.style.expand(len(tok), -1))

    def forward(self, tok, feats):
        return self.batch(tok[None], feats[None], torch.ones(1, len(tok), 1), torch.tensor([len(tok)]))[0]


def load_manner(path, base):
    d = torch.load(path, weights_only=True)
    net = SpokenAs(len(d["vocab"]))
    net.load_state_dict(d["state"])
    old = Prosody(len(d["vocab"]), 12, width=192)
    old.load_state_dict(torch.load(base, weights_only=True)["state"])
    return net.eval(), old.eval(), {p: i for i, p in enumerate(d["vocab"])}


def adopt(net, old, clips):
    with torch.no_grad():
        for c in clips:
            c["seen"] = seen(old, c)
        return Fixed(net, heard(net, [clips], "cpu"))
