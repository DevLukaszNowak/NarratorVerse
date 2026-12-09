"""Private stdin/stdout protocol of the resident Pocket CPU worker."""
import json
import struct
import sys
from pathlib import Path
from tempfile import TemporaryDirectory


def prepare_reference(source, destination):
    import math
    import wave
    import numpy as np
    from scipy.signal import resample_poly

    with wave.open(str(source), 'rb') as wav:
        rate, channels, width = wav.getframerate(), wav.getnchannels(), wav.getsampwidth()
        raw = wav.readframes(min(wav.getnframes(), rate * 10))
    if width == 1:
        samples = (np.frombuffer(raw, dtype=np.uint8).astype(np.float32) - 128) / 128
    elif width == 3:
        packed = np.frombuffer(raw, dtype=np.uint8).reshape(-1, 3).astype(np.int32)
        values = packed[:, 0] | (packed[:, 1] << 8) | (packed[:, 2] << 16)
        samples = ((values ^ 0x800000) - 0x800000).astype(np.float32) / 8388608
    elif width in (2, 4):
        samples = np.frombuffer(raw, dtype=f'<i{width}').astype(np.float32) / (2 ** (width * 8 - 1))
    else:
        raise ValueError('Nieobsługiwana szerokość PCM.')
    samples = samples.reshape(-1, channels).mean(axis=1)
    if rate != 24000:
        divisor = math.gcd(rate, 24000)
        samples = resample_poly(samples, 24000 // divisor, rate // divisor)
    pcm = np.clip(np.rint(samples * 32768), -32768, 32767).astype('<i2')
    with wave.open(str(destination), 'wb') as wav:
        wav.setparams((1, 2, 24000, 0, 'NONE', ''))
        wav.writeframes(pcm.tobytes())


def emit(kind, payload=b''):
    out = sys.stdout.buffer
    out.write(struct.pack('!cI', kind, len(payload)))
    out.write(payload)
    out.flush()


def main():
    import numpy as np
    import torch
    from pocket_tts import TTSModel

    torch.set_num_threads(2)
    torch.backends.quantized.engine = 'qnnpack'
    model = TTSModel.load_model(config=sys.argv[1], temp=0.3, quantize=True, eos_threshold=-1.0)
    if len(sys.argv) > 2 and sys.argv[2] == '--import-wav':
        from pocket_tts.models.model_state import export_model_state
        with TemporaryDirectory(prefix='pocket-reference-') as directory:
            reference = Path(directory) / 'reference.wav'
            prepare_reference(Path(sys.argv[3]), reference)
            state = model.get_state_for_audio_prompt(reference)
        export_model_state(state, Path(sys.argv[4]))
        return
    voice = state = None
    for line in sys.stdin.buffer:
        request = json.loads(line)
        if request['voice'] != voice:
            state = model.get_state_for_audio_prompt(Path(request['voice']))
            voice = request['voice']
        if request['text']:
            for chunk in model.generate_audio_stream(state, request['text']):
                pcm = np.clip(chunk.detach().numpy().reshape(-1) * 32767, -32767, 32767).astype('<i2')
                if pcm.size:
                    emit(b'P', pcm.tobytes())
        emit(b'D')


if __name__ == '__main__':
    try:
        main()
    except Exception as error:
        print(type(error).__name__ + ': ' + str(error), file=sys.stderr, flush=True)
        emit(b'E', (type(error).__name__ + ': ' + str(error)).encode()[:1200])
        sys.exit(1)
