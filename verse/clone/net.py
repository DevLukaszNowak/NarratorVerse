import torch
from torch import nn
from torch.nn import functional as F
from torch.nn.utils.parametrizations import spectral_norm
from torch.nn.utils.rnn import pad_sequence

WINDOW, RATIO = 64, .6


def shifted(conv, x):
    k, t = conv.kernel_size[0], x.shape[-2]
    y = nn.functional.pad(x, (0, 0, k // 2, k // 2))
    out = conv.bias
    for i in range(k):
        out = out + y.narrow(-2, i, t) * conv.weight[:, 0, i]
    return out


class ConvNext(nn.Module):
    def __init__(self, width, kernel, expand, dropout):
        super().__init__()
        self.conv = nn.Conv1d(width, width, kernel, padding=kernel // 2, groups=width)
        self.norm = nn.LayerNorm(width)
        self.ff = nn.Sequential(nn.Linear(width, expand * width), nn.GELU(), nn.Dropout(dropout), nn.Linear(expand * width, width))
        self.gamma = nn.Parameter(torch.full((width,), .1))

    def forward(self, x, mask=None):
        y = x if mask is None else x * mask
        return x + self.gamma * self.ff(self.norm(shifted(self.conv, y) if y.is_cuda else self.conv(y.mT.contiguous()).mT))


def frame_inputs(dur, prosody):
    idx = torch.repeat_interleave(dur)
    length = dur[idx].float()
    offset = torch.arange(len(idx)) - (dur.cumsum(0) - dur)[idx]
    pos = (offset + .5) / length
    f0, voiced, energy = prosody.unbind(1)
    aux = torch.stack((f0 / .24, voiced * 2 - 1, (energy + 4) / 2, pos * 2 - 1, torch.sin(pos * torch.pi),
                       length.log() - 1.6, 1 / (offset + 1.), 1 / (length - offset)), 1)
    return idx, aux


class Voice(nn.Module):
    def __init__(self, vocab, width=256, blocks=6, dropout=.1):
        super().__init__()
        self.phones = nn.Embedding(vocab, width)
        self.encoder = nn.Sequential(*(ConvNext(width, 5, 2, dropout) for _ in range(3)))
        self.inputs = nn.Sequential(nn.Linear(8, width), nn.SiLU(), nn.Linear(width, width))
        self.frames = nn.Sequential(*(ConvNext(width, 7, 3, dropout) for _ in range(blocks)), nn.LayerNorm(width), nn.Linear(width, 100))
        self.register_buffer("mean", torch.zeros(100))
        self.register_buffer("scale", torch.ones(100))

    def forward(self, phones, dur, prosody):
        if phones.shape != dur.shape or (dur < 1).any() or prosody.shape != (int(dur.sum()), 3):
            raise ValueError("niezgodna siatka czasu")
        idx, aux = frame_inputs(dur, prosody)
        h = self.encoder(self.phones(phones))[idx] + self.inputs(aux)
        return self.frames(h) * self.scale + self.mean


class Prosody(nn.Module):
    def __init__(self, vocab, features, width=128, dropout=.25):
        super().__init__()
        self.phones = nn.Embedding(vocab, width)
        self.inputs = nn.Linear(features, width)
        self.blocks = nn.Sequential(*(ConvNext(width, 5, 2, dropout) for _ in range(3)))
        self.context = nn.GRU(width, width // 2, bidirectional=True)
        self.out = nn.Sequential(nn.LayerNorm(width), nn.Dropout(dropout), nn.Linear(width, 7))

    def batch(self, phones, feats, mask, lengths):
        h = self.phones(phones) + self.inputs(feats)
        for block in self.blocks:
            h = block(h, mask)
        packed = nn.utils.rnn.pack_padded_sequence(h, lengths, batch_first=True, enforce_sorted=False)
        ctx = nn.utils.rnn.pad_packed_sequence(self.context(packed)[0], batch_first=True, total_length=h.shape[1])[0]
        return self.out(h + ctx)

    def forward(self, phones, feats):
        h = self.blocks(self.phones(phones) + self.inputs(feats))
        return self.out(h + self.context(h)[0])


class Patch(nn.Module):
    def __init__(self, ch=24):
        super().__init__()
        conv = lambda a, b, s: spectral_norm(nn.Conv2d(a, b, (5, 5), s, 2))
        self.net = nn.Sequential(conv(2, ch, (1, 2)), nn.LeakyReLU(.2), conv(ch, 2 * ch, (2, 2)), nn.LeakyReLU(.2),
                                 conv(2 * ch, 4 * ch, (2, 2)), nn.LeakyReLU(.2), conv(4 * ch, 4 * ch, (1, 2)), nn.LeakyReLU(.2),
                                 conv(4 * ch, 1, 1))

    def forward(self, mel):
        band = torch.linspace(-1, 1, 100, device=mel.device).expand_as(mel)
        return self.net(torch.stack((mel, band), 1))


def pad(xs, dev):
    return pad_sequence(xs, batch_first=True).to(dev, non_blocking=True)


def prosody_parts(net, cs, dev):
    n = torch.tensor([len(c["tok"]) for c in cs])
    mask = pad([torch.ones(int(k), 1) for k in n], dev)
    feats, t = pad([c["feats"] for c in cs], dev), pad([c["target"] for c in cs], dev)
    y, m = net.batch(pad([c["tok"] for c in cs], dev), feats, mask, n), mask[..., 0] > 0
    slot = feats[..., 10] == 1
    slot[:, 0] = True
    on = (t[..., 1] == 1) & m
    speech, voiced = on & ~slot, on & ~slot & (t[..., 2] > .5)
    return dict(dur=2 * F.huber_loss(y[..., 0][on], t[..., 0][on].log(), delta=.5),
                pause=F.binary_cross_entropy_with_logits(y[..., 1][slot & m], t[..., 1][slot & m]),
                f0=F.huber_loss(y[..., 2:5][voiced], t[..., 4:7][voiced] / .2, delta=1.),
                voiced=F.binary_cross_entropy_with_logits(y[..., 5][speech], t[..., 2][speech]),
                energy=F.huber_loss(y[..., 6][on], (t[..., 3][on] + 4) / 2, delta=.5))
