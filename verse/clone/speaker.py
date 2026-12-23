import numpy as np


def resample(x, a, b):
    n = -(-len(x) // a) * a
    s = np.fft.rfft(np.pad(x, (0, n - len(x))))
    m = n // a * b
    return np.fft.irfft(s[:m // 2 + 1] if m < n else np.pad(s, (0, m // 2 + 1 - len(s))), m) * m / n


def bank(n=80, size=512, rate=16000, low=20.):
    mel = lambda f: 1127 * np.log(1 + np.asarray(f) / 700)
    edges = np.linspace(mel(low), mel(rate / 2), n + 2)
    bins = mel(np.arange(size // 2) * rate / size)
    up, down = (bins - edges[:-2, None]) / np.diff(edges)[:-1, None], (edges[2:, None] - bins) / np.diff(edges)[1:, None]
    return np.pad(np.maximum(0, np.minimum(up, down)), ((0, 0), (0, 1)))


BANK, HAMMING = bank(), np.hamming(400)


def fbank(x):
    f = np.lib.stride_tricks.sliding_window_view(x, 400)[::160]
    f = f - f.mean(1, keepdims=True)
    f = np.concatenate((f[:, :1] * .03, f[:, 1:] - .97 * f[:, :-1]), 1) * HAMMING
    return np.log(np.maximum(np.abs(np.fft.rfft(f, 512)) ** 2 @ BANK.T, np.finfo(np.float32).eps)).astype(np.float32)


class Encoder:
    def __init__(self, path, threads=1):
        import onnxruntime as ort
        o = ort.SessionOptions()
        o.intra_op_num_threads, o.log_severity_level = threads, 3
        self.net = ort.InferenceSession(str(path), o, providers=["CPUExecutionProvider"])
        self.name = self.net.get_inputs()[0].name
        self.gain = 1. if self.net.get_modelmeta().custom_metadata_map.get("normalize_samples") == "1" else 32768.

    def __call__(self, x24):
        f = fbank(resample(np.asarray(x24, np.float64), 24000, 16000) * self.gain)
        e = self.net.run(None, {self.name: (f - f.mean(0))[None]})[0][0]
        return e / np.linalg.norm(e)
