"""Pitch, spectral envelope and speech activity at the ECAPA sample rate."""
from dataclasses import dataclass

import numpy as np
import parselmouth
from scipy import signal
import soundfile
import torch
import torchaudio

RATE = 16000
HOP = 160


class UnusableAudio(ValueError):
    pass


def read_reference(path):
    try:
        with soundfile.SoundFile(path) as wav:
            if (wav.format not in ('WAV', 'WAVEX')
                    or wav.subtype not in ('PCM_U8', 'PCM_16', 'PCM_24', 'PCM_32')
                    or wav.channels not in (1, 2) or not 8000 <= wav.samplerate <= 192000):
                raise UnusableAudio('Wybierz próbkę WAV PCM w mono lub stereo.')
            if not 3 <= wav.frames / wav.samplerate <= 20:
                raise UnusableAudio('Próbka WAV musi mieć od 3 do 20 sekund.')
            rate = wav.samplerate
            samples = wav.read(dtype='float32', always_2d=True)
            if samples.shape[0] != wav.frames:
                raise UnusableAudio('Plik WAV jest niekompletny.')
    except soundfile.LibsndfileError as error:
        raise UnusableAudio('Wybierz lokalny plik WAV PCM.') from error
    pcm = torch.from_numpy(samples.mean(axis=1)).unsqueeze(0)
    if rate != RATE:
        pcm = torchaudio.functional.resample(pcm, rate, RATE)
    return pcm, rate


@dataclass(frozen=True)
class Activity:
    start: int
    end: int
    nuclei: int

    @property
    def duration(self):
        return (self.end - self.start) / RATE

    @property
    def syllables_per_second(self):
        return self.nuclei / self.duration if self.nuclei >= 3 else None


class Acoustics:
    radius = 480
    n_fft = 1024
    pitch_floor = 55
    pitch_ceiling = 500

    def __init__(self):
        self.quantiles = torch.tensor([.2, .5, .8])
        self.offsets = torch.arange(-8, 9)
        self.samples = torch.arange(-self.radius, self.radius)
        self.window = torch.hann_window(self.radius * 2)
        edges_hz = 700 * torch.expm1(torch.linspace(np.log1p(220 / 700), np.log1p(6500 / 700), 24))
        self.upper_edges = edges_hz[2:].tolist()
        bins = torch.fft.rfftfreq(self.n_fft, 1 / RATE)
        lower, middle, upper = edges_hz[:-2, None], edges_hz[1:-1, None], edges_hz[2:, None]
        upward = (bins[None, :] - lower) / (middle - lower)
        downward = (upper - bins[None, :]) / (upper - middle)
        bands = torch.minimum(upward, downward).clamp_min(0)
        self.bands = bands / bands.sum(dim=1, keepdim=True)
        self.band_count = len(self.bands)
        self.speech_band = signal.butter(2, (250, 3500), fs=RATE, btype='bandpass', output='sos')

    def measure_pitch(self, pcm):
        measured = parselmouth.Sound(pcm.detach().double().numpy().reshape(-1), RATE).to_pitch_ac(
            time_step=.02, pitch_floor=self.pitch_floor, pitch_ceiling=self.pitch_ceiling,
            very_accurate=True,
        )
        return np.rint(measured.xs() * RATE).astype(np.int64), measured.selected_array['frequency'].copy()

    def features(self, pcm, measured):
        pcm = pcm.flatten()
        centres, pitch = measured
        margin = self.radius + int(np.ceil(RATE / self.pitch_floor)) // 2 + 6
        valid = (pitch > 0) & (centres >= margin) & (centres < pcm.numel() - margin)
        if valid.sum() < 12:
            raise UnusableAudio('W próbce jest za mało wyraźnej mowy. Wybierz inne nagranie.')
        centres = torch.from_numpy(centres[valid])
        frequencies = torch.as_tensor(pitch[valid], dtype=pcm.dtype)
        frame_indices = centres[:, None] + self.samples
        frames = pcm[frame_indices] * self.window
        powers = (torch.fft.rfft(frames, n=self.n_fft).abs().square() @ self.bands.T)[:, :self.band_count]
        relative_db = 10 * torch.log10(powers.clamp_min(powers.amax(dim=1, keepdim=True) * 1e-5).clamp_min(1e-9))
        envelope = relative_db - relative_db.mean(dim=1, keepdim=True)

        log_f0 = frequencies.log2()
        if pcm.requires_grad:
            lag = (RATE / frequencies).round().long()[:, None] + self.offsets
            first = pcm[frame_indices[:, None, :] - lag[:, :, None] // 2]
            second = pcm[frame_indices[:, None, :] + (lag[:, :, None] + 1) // 2]
            first = (first - first.mean(dim=-1, keepdim=True)) * self.window
            second = (second - second.mean(dim=-1, keepdim=True)) * self.window
            denominator = (first.square().sum(dim=-1) * second.square().sum(dim=-1) + 1e-12).sqrt()
            corr = (first * second).sum(dim=-1) / denominator
            period = (lag * torch.softmax(corr / .015, dim=-1)).sum(dim=-1)
            local_log_f0 = (RATE / period).log2()
            # Praat supplies the forward F0; local autocorrelation supplies its gradient.
            log_f0 = log_f0 + (local_log_f0 - local_log_f0.detach())
        return (12 * log_f0, envelope, float(valid.mean()))

    def stats(self, pitch, envelope):
        return torch.quantile(pitch, self.quantiles), envelope.mean(dim=0), envelope.std(dim=0)

    def activity(self, pcm, measured):
        samples = pcm.detach().numpy().reshape(-1)
        centres, pitch = measured
        voiced = centres[pitch > 0]
        if len(voiced) < 12:
            raise UnusableAudio('W próbce jest za mało wyraźnej mowy. Wybierz inne nagranie.')

        frames = samples[:len(samples) // HOP * HOP].reshape(-1, HOP)
        rms = np.sqrt(np.square(frames).mean(axis=1))
        active = np.flatnonzero(rms > max(.001, .035 * rms.max()))
        if not len(active):
            raise UnusableAudio('Nagranie jest zbyt ciche. Wybierz wyraźniejszą próbkę mowy.')
        # Bound energy-based edges near voiced speech so surrounding noise contributes less.
        start = max(int(active[0]) * HOP, int(voiced[0]) - RATE // 5, 0)
        end = min((int(active[-1]) + 1) * HOP, int(voiced[-1]) + RATE // 5, len(samples))
        if end - start < RATE:
            raise UnusableAudio('Nagranie ma za krótki fragment wyraźnej mowy.')

        speech = signal.sosfiltfilt(self.speech_band, samples[:frames.size]).reshape(-1, HOP)
        level = np.sqrt(np.square(speech).mean(axis=1))
        level = np.convolve(level, np.hanning(9) / 4, mode='same')
        voiced_level = level[(voiced // HOP).clip(0, len(level) - 1)]
        floor = max(.0001, .2 * np.percentile(voiced_level, 75))
        peaks, _ = signal.find_peaks(level, height=floor, prominence=.45 * floor, distance=9)
        distance = np.abs(peaks[:, None] * HOP - voiced).min(axis=1)
        nuclei = int(((distance <= 2 * HOP) & (peaks * HOP >= start) & (peaks * HOP < end)).sum())
        return Activity(start, end, nuclei)
