from pathlib import Path
import torch
from torch import nn
from clone.manner import HUSH


class Speech(nn.Module):
    def __init__(self, spoken):
        super().__init__()
        self.base = spoken.net.net.base
        with torch.no_grad():
            self.film = nn.Parameter(spoken.net.net.film(spoken.net.style).view(5, 2, -1).clone())
        self.register_buffer("lean", torch.tensor([spoken.slow, spoken.cut, spoken.rest, spoken.wide, spoken.beat, spoken.punch], dtype=torch.float32))

    def forward(self, phones, feats):
        b, f = self.base, self.film
        slow, cut, rest, wide, beat, punch = self.lean
        bend = lambda h, i: h * (1 + f[i, 0]) + f[i, 1]
        h = bend(b.phones(phones) + b.inputs(feats), 0)
        for i, block in enumerate(b.blocks, 1):
            h = bend(block(h), i)
        y = b.out(bend(h + b.context(h[:, None])[0][:, 0], 4))
        slot = (feats[:, 10] > .5).float()
        place = torch.cumsum(torch.ones_like(slot), 0)
        first, last = (place < 1.5).float(), (place > slot.shape[0] - .5).float()
        still = torch.maximum(slot, first)
        gap, say = still * (1 - first) * (1 - last), 1 - still
        spread = lambda v, far: torch.where(say > .5, (m := (v * say).sum() / say.sum()) + (v - m) * far, v)
        time, energy = spread(y[:, 0], beat), spread(y[:, 6], punch)
        energy = torch.where(still > .5, energy.clamp(max=HUSH), energy)
        time = time + torch.where(gap > .5, rest, slow)
        w = torch.sigmoid(y[:, 5:6])
        tune = y[:, 2:5]
        mid = (tune * w).sum() / (3 * w.sum())
        tune = mid + torch.where(tune > mid, (tune - mid) * wide, tune - mid)
        return torch.cat((time[:, None], (y[:, 1] - gap * cut)[:, None], tune, y[:, 5:6], energy[:, None]), 1)


def bake(spoken, folder):
    net = Speech(spoken).eval()
    n = torch.export.Dim("N", min=3, max=4000)
    p = torch.onnx.export(net, (torch.randint(1, 40, (30,)), torch.rand(30, 12)), dynamo=True, dynamic_shapes=({0: n}, {0: n}), output_names=["y"], opset_version=20, verbose=False)
    p.optimize()
    out = Path(folder) / "prosody.onnx"
    out.unlink(missing_ok=True)
    p.save(out, external_data=False)
    return out
