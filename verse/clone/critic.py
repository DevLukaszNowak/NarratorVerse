import torch
from torch import nn
from torch.nn.utils.parametrizations import spectral_norm
from clone.voice import EMB
from clone.net import Patch


class Judge(Patch):
    def __init__(self, ch=32, who=EMB + 2):
        super().__init__(ch)
        self.know = nn.Sequential(nn.Linear(who, 128), nn.SiLU(), spectral_norm(nn.Linear(128, 4 * ch, bias=False)))

    def forward(self, mel, who=None):
        band = torch.linspace(-1, 1, 100, device=mel.device).expand_as(mel)
        h = self.net[:-1](torch.stack((mel, band), 1))
        y = self.net[-1](h)
        return y if who is None else y + (h * self.know(who)[:, :, None, None]).sum(1, keepdim=True)
