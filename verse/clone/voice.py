import torch
from torch import nn
from clone.net import ConvNext, Voice, shifted

EMB = 192
F0_REF = 4.941642422609304


def describe(emb, f0):
    f0 = torch.as_tensor(f0, dtype=emb.dtype, device=emb.device).reshape(*emb.shape[:-1], 2)
    return torch.cat((emb * EMB ** .5, (f0[..., :1] - F0_REF) / .3, (f0[..., 1:] - .2) / .08), -1)


class Listener(nn.Module):
    def __init__(self, vocab, hidden, width, size=256, heads=4):
        super().__init__()
        self.heads = heads
        self.start = nn.Linear(100, size)
        self.blocks = nn.ModuleList(ConvNext(size, 7, 2, .1) for _ in range(5))
        self.norm = nn.LayerNorm(size)
        self.weigh = nn.Linear(size, size)
        self.whole = nn.Linear(2 * size, hidden)
        self.ask = nn.Parameter(torch.randn(vocab, size) * size ** -.5)
        self.query, self.key, self.value = (nn.Linear(size, size) for _ in range(3))
        self.sound = nn.Linear(size, width)
        for layer in (self.whole, self.sound):
            nn.init.zeros_(layer.weight), nn.init.zeros_(layer.bias)

    def forward(self, ref):
        x = self.start(ref)
        for b in self.blocks:
            x = b(x)
        x = self.norm(x)
        w = self.weigh(x).softmax(-2)
        mean = (w * x).sum(-2)
        spread = ((w * x ** 2).sum(-2) - mean ** 2).clamp(min=1e-5).sqrt()
        cut = lambda z: z.reshape(*z.shape[:-1], self.heads, -1).transpose(-2, -3)
        q, k, v = cut(self.query(self.ask)), cut(self.key(x)), cut(self.value(x))
        said = ((q @ k.mT) * k.shape[-1] ** -.5).softmax(-1) @ v
        return self.whole(torch.cat((mean, spread), -1)), self.sound(said.transpose(-2, -3).flatten(-2))


class CloneVoice(Voice):
    def __init__(self, vocab, width=320, blocks=8, dropout=.1, hidden=256, rank=0, tail=0, listen=False):
        super().__init__(vocab, width, blocks, dropout)
        self.count, self.rank, self.wide, self.tail, self.listen = len(self.encoder) + blocks, rank, 3 * width, tail, listen
        self.profile = nn.Sequential(nn.Linear(EMB + 2, hidden), nn.SiLU(), nn.Dropout(dropout), nn.Linear(hidden, hidden), nn.SiLU())
        self.film = nn.Linear(hidden, self.count * 2 * width)
        nn.init.zeros_(self.film.weight), nn.init.zeros_(self.film.bias)
        if rank:
            self.adapt = nn.Linear(hidden, blocks * (self.wide + 2 * rank))
            nn.init.zeros_(self.adapt.weight), nn.init.zeros_(self.adapt.bias)
            self.adapt_down = nn.Parameter(torch.randn(blocks, rank, width) * width ** -.5)
            self.adapt_up = nn.Parameter(torch.randn(blocks, rank, self.wide) * rank ** -.5)
            self.adapt_down2 = nn.Parameter(torch.randn(blocks, rank, self.wide) * self.wide ** -.5)
            self.adapt_up2 = nn.Parameter(torch.randn(blocks, rank, width) * rank ** -.5)

        if tail:
            self.adapt_tail = nn.Linear(hidden, 2 * width + tail + 100)
            nn.init.zeros_(self.adapt_tail.weight), nn.init.zeros_(self.adapt_tail.bias)
            self.adapt_tail_down = nn.Parameter(torch.randn(tail, width) * width ** -.5)
            self.adapt_tail_up = nn.Parameter(torch.randn(tail, 100) * tail ** -.5)

        if listen:
            self.adapt_ear = Listener(vocab, hidden, width)

    def films(self, who, ref=None):
        h = self.profile(who)
        if self.listen:
            whole, sounds = self.adapt_ear(ref)
            h = h + whole
            return torch.cat((self.film(h), self.adapt(h), self.adapt_tail(h), sounds.flatten(-2)), -1)
        if self.rank:
            return torch.cat((self.film(h), self.adapt(h), *((self.adapt_tail(h),) if self.tail else ())), -1)
        return self.film(h).reshape(*who.shape[:-1], self.count, 2, -1)

    def split(self, style):
        if not self.rank:
            return style, None, None, None
        sounds = None
        if self.listen:
            k = self.phones.weight.numel()
            style, sounds = style[..., :-k], style[..., -k:].reshape(*style.shape[:-1], *self.phones.weight.shape)
        n, m = self.film.out_features, self.adapt.out_features
        lead = style.shape[:-1]
        return style[..., :n].reshape(*lead, self.count, 2, -1), style[..., n:n + m].reshape(*lead, len(self.adapt_down), -1), style[..., n + m:] if self.tail else None, sounds

    def finish(self, h, tail):
        h = self.frames[-2](h)
        if tail is None:
            return self.frames[-1](h)
        width = h.shape[-1]
        gain, shift, mix, bias = tail.split((width, width, self.tail, 100), -1)
        h = h * (1 + gain) + shift
        return self.frames[-1](h) + (h @ self.adapt_tail_down.mT * mix) @ self.adapt_tail_up + bias


def block(b, x, mask, film, net=None, i=0, extra=None):
    y = x if mask is None else x * mask
    y = b.norm(shifted(b.conv, y) if y.is_cuda else b.conv(y.mT.contiguous()).mT)
    y = y * (1 + film[..., 0, :]) + film[..., 1, :]
    if extra is None:
        return x + b.gamma * b.ff(y)
    gain, first, second = extra.split((net.wide, net.rank, net.rank), -1)
    z = b.ff[2](b.ff[1](b.ff[0](y) + (y @ net.adapt_down[i].mT * first) @ net.adapt_up[i])) * (1 + gain)
    return x + b.gamma * (b.ff[3](z) + (z @ net.adapt_down2[i].mT * second) @ net.adapt_up2[i])


def run(net, phones, idx, aux, style, pmask=None, mask=None):
    film, extra, tail, sounds = net.split(style)
    if mask is not None:
        film, extra, tail = film[:, :, None], None if extra is None else extra[:, :, None], None if tail is None else tail[:, None]
    pick = (lambda z, i: z[:, i]) if mask is not None else (lambda z, i: z[i])
    h = net.phones(phones)
    if sounds is not None:
        h = h + (sounds[phones] if mask is None else torch.gather(sounds, 1, phones[..., None].expand(-1, -1, h.shape[2])))
    for i, b in enumerate(net.encoder):
        h = block(b, h, pmask, pick(film, i))
    h = (h[idx] if mask is None else torch.gather(h, 1, idx[..., None].expand(-1, -1, h.shape[2]))) + net.inputs(aux)
    n = len(net.encoder)
    for i, b in enumerate(net.frames[:-2]):
        h = block(b, h, mask, pick(film, n + i), net, i, None if extra is None else pick(extra, i))
    y = net.finish(h, tail)
    return y if mask is None else y * mask
