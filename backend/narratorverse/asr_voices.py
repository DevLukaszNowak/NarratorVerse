"""Local voice classification for one ASR fragment of 16 kHz mono PCM."""

SLOTS = ('female', 'male')


def voice_options(value):
    if not isinstance(value, dict):
        raise ValueError('Nieprawidłowe ustawienia lektora dwugłosowego.')
    enabled = value.get('enabled', False)
    default = value.get('default', 'male')
    voices = {slot: value.get(slot, '') for slot in SLOTS}
    if (type(enabled) is not bool or default not in SLOTS
            or any(not isinstance(voice, str) or len(voice) > 128
                   or any(char in voice for char in '\r\n\0') for voice in voices.values())):
        raise ValueError('Nieprawidłowe ustawienia lektora dwugłosowego.')
    return {'enabled': enabled, 'default': default, **voices}


class VoiceClassifier:
    def __init__(self, path):
        import numpy as np
        import onnxruntime as ort

        self.np = np
        options = ort.SessionOptions()
        options.intra_op_num_threads = 1
        options.inter_op_num_threads = 1
        self.segmentation = ort.InferenceSession(str(path / 'overlap.onnx'), sess_options=options,
                                                 providers=['CPUExecutionProvider'])
        self.gender = ort.InferenceSession(str(path / 'gender.onnx'), sess_options=options,
                                           providers=['CPUExecutionProvider'])
        # Match the model card's librosa MFCC settings, including Slaney normalization.
        self.window = np.hanning(513)[:-1]
        log_step = np.log(6.4) / 27
        upper_mel = 15 + np.log(8) / log_step
        mel_edges = np.linspace(0, upper_mel, 82)
        hz = np.where(mel_edges < 15, mel_edges * (200 / 3), 1000 * np.exp(log_step * (mel_edges - 15)))
        ramps = hz[:, None] - np.fft.rfftfreq(512, 1 / 16000)
        widths = np.diff(hz)
        triangles = np.maximum(0, np.minimum(-ramps[:-2] / widths[:-1, None], ramps[2:] / widths[1:, None]))
        self.mel_bank = triangles * (2 / (hz[2:] - hz[:-2]))[:, None]
        self.dct = np.cos((np.pi / 80) * (np.arange(80) + .5) * np.arange(40)[:, None]) * np.sqrt(2 / 80)
        self.dct[0] /= np.sqrt(2)

    def _mfcc(self, speech):
        np = self.np
        frames = np.lib.stride_tricks.sliding_window_view(np.pad(speech[:48000], 256), 512)[::160]
        power = np.abs(np.fft.rfft(frames * self.window, axis=1)) ** 2
        mel_power = np.einsum('mf,tf->mt', self.mel_bank, power)
        db = 10 * np.log10(np.maximum(1e-10, mel_power))
        coefficients = np.einsum('cm,mt->ct', self.dct, np.maximum(db, db.max() - 80))
        normalized = (coefficients - coefficients.mean(axis=1, keepdims=True)) / (
            coefficients.std(axis=1, keepdims=True) + 1e-8)
        return normalized[None, :, :].astype(np.float32)

    def choose(self, pcm):
        np = self.np
        waveform = np.frombuffer(pcm, dtype='<i2').astype(np.float32) / 32768
        if waveform.size < 11200:
            return None, 'short'
        logits = self.segmentation.run(['logits'], {'input_values': waveform[None, None, :]})[0][0]
        if not np.isfinite(logits).all():
            return None, 'uncertain'
        if np.count_nonzero(np.exp(logits[:, 4:]).sum(axis=1) >= .45) >= 4:
            return None, 'overlap'
        classes = logits.argmax(axis=1)
        single = (classes >= 1) & (classes <= 3)
        if not single.any():
            return None, 'no_speech'
        speakers = np.bincount(classes[single], minlength=4)[1:]
        if np.count_nonzero(speakers >= 7) > 1:
            return None, 'multiple_speakers'
        frames = np.flatnonzero(classes == speakers.argmax() + 1)
        if frames.size < 36:
            return None, 'short'
        # Pyannote frames advance by 270 samples with a 991-sample receptive field.
        speech = waveform[frames[0] * 270 : frames[-1] * 270 + 991]
        margin = float(self.gender.run(['logits'], {'mfcc': self._mfcc(speech)})[0][0, 0])
        if not np.isfinite(margin) or abs(margin) < 1.4:
            return None, 'uncertain'
        return ('female' if margin > 0 else 'male'), 'classified'
