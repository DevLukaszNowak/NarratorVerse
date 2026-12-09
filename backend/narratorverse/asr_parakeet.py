"""Parakeet TDT 0.6B v3 on onnxruntime: INT8 encoder and joint, greedy TDT decoding, CPU only."""
from pathlib import Path
import time

DURATIONS = (0, 1, 2, 3, 4)
MAX_SYMBOLS_PER_FRAME = 10
MIN_SAMPLES = 1600
STATE_SHAPE = (2, 1, 640)
PREPROCESSOR = 'nemo128.onnx'
ENCODER = 'encoder-model.int8.onnx'
DECODER = 'decoder_joint-model.int8.onnx'
VOCABULARY = 'vocab.txt'


def load_vocabulary(path):
    vocabulary = {}
    for line in Path(path).read_text(encoding='utf-8').splitlines():
        token, index = line.rsplit(' ', 1)
        vocabulary[int(index)] = token.replace('▁', ' ')
    return vocabulary


def greedy_tdt(joint, frames, blank, state):
    """joint(frame, previous_token, state) returns (token, duration, state_after_token)."""
    tokens, step, emitted, previous = [], 0, 0, blank
    while step < frames:
        token, duration, following = joint(step, previous, state)
        if token != blank:
            tokens.append(token)
            previous, state = token, following
            emitted += 1
        if duration > 0:
            step += duration
            emitted = 0
        elif token == blank or emitted >= MAX_SYMBOLS_PER_FRAME:
            step += 1
            emitted = 0
    return tokens


def join_pieces(pieces):
    words = []
    for piece in pieces:
        if piece.startswith(' ') or not words:
            words.append(piece.strip())
        else:
            words[-1] += piece
    return ' '.join(word for word in words if word)


class ParakeetModel:
    def __init__(self, directory, *, threads=4):
        import onnxruntime

        directory = Path(directory)
        options = onnxruntime.SessionOptions()
        options.intra_op_num_threads = threads
        options.inter_op_num_threads = 1

        def session(name):
            return onnxruntime.InferenceSession(str(directory / name), options,
                                                providers=['CPUExecutionProvider'])

        self.preprocessor = session(PREPROCESSOR)
        self.encoder = session(ENCODER)
        self.decoder = session(DECODER)
        self.vocabulary = load_vocabulary(directory / VOCABULARY)
        self.blank = len(self.vocabulary) - 1

    def tokens(self, samples):
        import numpy as np

        if len(samples) < MIN_SAMPLES:
            return []
        features, lengths = self.preprocessor.run(None, {
            'waveforms': samples[None], 'waveforms_lens': np.array([len(samples)], np.int64)})
        encoded, encoded_lengths = self.encoder.run(None, {'audio_signal': features, 'length': lengths})
        encoded = encoded[0]
        target_length = np.array([1], np.int32)

        def joint(step, previous, state):
            logits, _, first, second = self.decoder.run(None, {
                'encoder_outputs': encoded[None, :, step:step + 1],
                'targets': np.array([[previous]], np.int32), 'target_length': target_length,
                'input_states_1': state[0], 'input_states_2': state[1]})
            logits = logits.reshape(-1)
            token = int(np.argmax(logits[:self.blank + 1]))
            duration = DURATIONS[int(np.argmax(logits[self.blank + 1:]))]
            return token, duration, (first, second)

        state = (np.zeros(STATE_SHAPE, np.float32), np.zeros(STATE_SHAPE, np.float32))
        return greedy_tdt(joint, int(encoded_lengths[0]), self.blank, state)

    def decode_pcm(self, pcm):
        import numpy as np

        start = time.monotonic()
        samples = np.frombuffer(pcm, dtype='<i2').astype(np.float32) / 32768
        text = join_pieces(self.vocabulary[token] for token in self.tokens(samples))
        return text, (time.monotonic() - start) * 1000
