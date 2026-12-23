import subprocess
from tempfile import TemporaryDirectory
import numpy as np
from versetts.clone import RATE, load, resample

HOP = 1024


def session(path, threads=4):
    import onnxruntime as ort
    o = ort.SessionOptions()
    o.intra_op_num_threads, o.log_severity_level = threads, 3
    o.enable_cpu_mem_arena = o.enable_mem_pattern = False
    return ort.InferenceSession(str(path), o, providers=["CPUExecutionProvider"])


def overlap(frames, hop, window, length):
    total, weight = np.zeros(length), np.zeros(length)
    for t, frame in enumerate(frames):
        total[t * hop:t * hop + len(window)] += frame * window
        weight[t * hop:t * hop + len(window)] += window ** 2
    return total / np.maximum(weight, 1e-8)


def vocals(x, model, size=7680, gain=1.009, threads=4):
    net = session(model, threads)
    name, (_, _, bins, steps) = net.get_inputs()[0].name, net.get_inputs()[0].shape
    y = resample(x, RATE, 44100)
    window, chunk, trim = np.hanning(size + 1)[:-1], HOP * (steps - 1), size // 2
    step = chunk - 2 * trim
    padded = np.concatenate((np.zeros(trim), y, np.zeros(step - len(y) % step + trim)))
    out = []
    for a in range(0, len(padded) - 2 * trim, step):
        part = padded[a:a + chunk]
        part = np.pad(np.pad(part, (0, chunk - len(part))), trim, mode="reflect")
        z = np.fft.rfft(np.lib.stride_tricks.sliding_window_view(part, size)[::HOP] * window)[:, :bins].T
        r = net.run(None, {name: np.stack((z.real, z.imag, z.real, z.imag))[None].astype(np.float32)})[0][0]
        full = np.zeros((size // 2 + 1, steps), complex)
        full[:bins] = ((r[0] + r[2]) + 1j * (r[1] + r[3])) / 2
        out.append(overlap(np.fft.irfft(full.T, size), HOP, window, chunk + size)[2 * trim:2 * trim + step])
    return resample(np.concatenate(out)[:len(y)] * gain, 44100, RATE)[:len(x)]


def denoised(x, program, limit=18, ffmpeg="ffmpeg"):
    from clone.sound import write
    with TemporaryDirectory() as folder:
        gain = .5 / max(np.abs(x).max(), 1e-6)
        write(f"{folder}/a.wav", x * gain)
        subprocess.run([ffmpeg, "-nostdin", "-loglevel", "error", "-i", f"{folder}/a.wav", "-ar", "48000", f"{folder}/b.wav"], check=True)
        subprocess.run([str(program), "-D", "-a", str(limit), "-o", f"{folder}/o", f"{folder}/b.wav"], check=True, capture_output=True)
        y = load(f"{folder}/o/b.wav") / gain
    return np.pad(y, (0, max(0, len(x) - len(y))))[:len(x)]


def dry(x, size=768, hop=192, delay=3, taps=20, turns=3):
    window, padded = np.hanning(size + 1)[:-1], np.pad(x, (size, size + hop))
    y = np.fft.rfft(np.lib.stride_tricks.sliding_window_view(padded, size)[::hop] * window).T
    z, (bins, steps) = y.copy(), y.shape
    past = np.zeros((bins, taps, steps), complex)
    for k in range(taps):
        past[:, k, delay + k:] = y[:, :steps - delay - k]
    for _ in range(turns):
        power = np.abs(z) ** 2
        power = np.maximum((power + np.roll(power, 1, 1) + np.roll(power, -1, 1)) / 3, 1e-3 * power.mean(1, keepdims=True) + 1e-10)
        left = past / power[:, None]
        square, cross = left @ past.conj().transpose(0, 2, 1), left @ y.conj()[:, :, None]
        square += (1e-5 * np.trace(square, axis1=1, axis2=2).real[:, None, None] + 1e-9) * np.eye(taps)
        z = y - (np.linalg.solve(square, cross).conj().transpose(0, 2, 1) @ past)[:, 0]
    return overlap(np.fft.irfft(z.T, size), hop, window, len(padded) + size)[size:size + len(x)]
