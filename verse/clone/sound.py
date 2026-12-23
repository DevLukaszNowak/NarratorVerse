import json
import os
import select
import subprocess
import sys
import wave
from functools import cache
from pathlib import Path
import numpy as np
import torch
from versetts.tokens import thirds

F0_REF = float(np.log(140.))


@cache
def spectrum():
    w = torch.load(Path(os.environ["VERSETTS_CLONE"]) / "mel.pt", map_location="cpu", weights_only=True)
    return w["head.istft.window"], w["feature_extractor.mel_spec.mel_scale.fb"]


def samples(path):
    with wave.open(str(path)) as f:
        assert (f.getframerate(), f.getnchannels(), f.getsampwidth()) == (24000, 1, 2)
        return np.frombuffer(f.readframes(f.getnframes()), "<i2")


def read_mel(path):
    window, bands = spectrum()
    x = torch.from_numpy(samples(path).copy())
    stft = torch.stft(x.float() / 32768, 1024, 256, window=window, return_complex=True)
    return (stft.abs().T @ bands).clamp_min(1e-7).log().unsqueeze(0)


def write(path, x):
    with wave.open(str(path), "wb") as w:
        w.setparams((1, 2, 24000, 0, "NONE", ""))
        w.writeframes(np.rint(np.clip(x, -1, 1) * 32767).astype("<i2").tobytes())


@cache
def praat():
    return subprocess.Popen([sys.executable, "-B", str(Path(__file__).parents[1] / "praat.py")], stdin=subprocess.PIPE, stdout=subprocess.PIPE)


def measured(path):
    program, data, head = praat(), b"", None
    try:
        program.stdin.write(json.dumps(str(path)).encode() + b"\n")
        program.stdin.flush()
        for _ in range(60):
            if not select.select([program.stdout], [], [], 1)[0]:
                continue
            part = os.read(program.stdout.fileno(), 1 << 20)
            if not part:
                break
            data += part
            if head is None and b"\n" in data:
                line, data = data.split(b"\n", 1)
                head = json.loads(line)
            if head and len(data) == head["size"]:
                return head, np.frombuffer(data, "<f8")
    except BrokenPipeError:
        pass
    program.kill()
    program.wait()
    praat.cache_clear()
    raise RuntimeError("Pomiar wysokości głosu nie działa. Napraw dodatek do tworzenia głosów w zakładce Modele.")


def pitch_energy(path, frames):
    head, found = measured(path)
    t = np.arange(frames) * 256 / 24000
    p = found[np.clip(np.rint((t - head["first"]) / head["step"]).astype(int), 0, len(found) - 1)].copy()
    p[(t < head["first"]) | (t > head["last"])] = 0
    x = np.pad(samples(path) / 32768, 384, mode="reflect")
    e = np.log(np.maximum(1e-5, (np.lib.stride_tricks.sliding_window_view(x, 768)[::256] ** 2).mean(1) ** .5))
    return p, e


def compact(dur, pitch, energy):
    voiced = pitch > 0
    t = np.arange(len(pitch))
    contour = np.interp(t, t[voiced], np.log(pitch[voiced])) - F0_REF
    starts, centers = thirds(dur)
    f0 = np.interp(centers, t, np.convolve(np.pad(contour, 1, mode="edge"), np.ones(3) / 3, "valid"))
    mean = lambda x: np.add.reduceat(x.astype(np.float64), starts) / dur
    return dict(f0=f0.astype(np.float32), voiced=mean(voiced).astype(np.float32), energy=mean(energy).astype(np.float32))
