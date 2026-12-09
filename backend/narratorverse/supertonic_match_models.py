"""Frozen Supertonic 3 graphs and the local ECAPA objective."""

# The ONNX conversion is adapted from supertonic3-voice-clone (utils/model.py),
# https://github.com/saurabhv749/supertonic3-voice-clone
# Copyright (c) 2026 Saurabh Verma
#
# Permission is hereby granted, free of charge, to any person obtaining a copy
# of this software and associated documentation files (the "Software"), to deal
# in the Software without restriction, including without limitation the rights
# to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
# copies of the Software, and to permit persons to whom the Software is
# furnished to do so, subject to the following conditions:
#
# The above copyright notice and this permission notice shall be included in all
# copies or substantial portions of the Software.
#
# THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
# IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
# FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
# AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
# LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
# OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
# SOFTWARE.

import json
from dataclasses import dataclass
from math import ceil

import numpy as np
import onnx
from onnx import shape_inference
import onnx2torch
from onnxruntime import InferenceSession, SessionOptions
import onnxslim
from speechbrain.inference.speaker import EncoderClassifier
from speechbrain.utils.fetching import FetchConfig, LocalStrategy
from supertonic.core import UnicodeProcessor
import torch
from torch.nn.functional import normalize
import torchaudio

from supertonic_match_acoustics import RATE

SYNTHESIS_STEPS = 8


def load_torch_model(path):
    model = onnxslim.slim(str(path))
    for opset in model.opset_import:
        if opset.domain in ('', 'ai.onnx'):
            opset.version = 17
    for node in model.graph.node:
        if node.op_type == 'Clip':
            while node.input and not node.input[-1]:
                del node.input[-1]

    def infer_in_memory(graph):
        if isinstance(graph, str):
            graph = onnx.load(graph)
        try:
            return shape_inference.infer_shapes(graph)
        except (RuntimeError, ValueError):
            return graph

    original = onnx2torch.converter.safe_shape_inference
    try:
        onnx2torch.converter.safe_shape_inference = infer_in_memory
        converted = onnx2torch.convert(model)
    finally:
        onnx2torch.converter.safe_shape_inference = original
    return converted.eval().requires_grad_(False)


@dataclass(frozen=True)
class Utterance:
    ids: torch.Tensor
    mask: torch.Tensor
    latent: torch.Tensor
    latent_mask: torch.Tensor


class Synthesis:
    def __init__(self, path):
        self.path = path
        cfg = json.loads((path / 'tts.json').read_text(encoding='utf-8'))
        sample_rate = cfg['ae']['sample_rate']
        if sample_rate != 44100:
            raise RuntimeError('Unexpected synthesis sample rate')
        compression = cfg['ttl']['chunk_compress_factor']
        self.sample_rate = sample_rate
        self.chunk_size = cfg['ae']['base_chunk_size'] * compression
        self.channels = cfg['ttl']['latent_dim'] * compression
        self.resample = torchaudio.transforms.Resample(sample_rate, RATE)
        self.tokenize = UnicodeProcessor(path / 'unicode_indexer.json')
        self.total_step = torch.tensor([SYNTHESIS_STEPS], dtype=torch.float32)
        self.steps = [torch.tensor([step], dtype=torch.float32) for step in range(SYNTHESIS_STEPS)]
        self.dp = load_torch_model(path / 'duration_predictor.onnx')
        self.text_encoder = load_torch_model(path / 'text_encoder.onnx')
        self.vector_estimator = load_torch_model(path / 'vector_estimator.onnx')
        self.vocoder = load_torch_model(path / 'vocoder.onnx')

    def encode(self, texts):
        ids, mask = self.tokenize(texts, 'pl')
        return torch.from_numpy(ids), torch.from_numpy(mask)

    def duration(self, tokens, style_dp):
        ids, mask = tokens
        values = self.dp(ids, style_dp.expand(len(ids), -1, -1), mask).flatten()
        if not bool(torch.isfinite(values).all() and (values > 0).all()):
            raise RuntimeError('Invalid duration prediction')
        return values

    def duration_session(self):
        options = SessionOptions()
        options.intra_op_num_threads = options.inter_op_num_threads = 1
        return InferenceSession(str(self.path / 'duration_predictor.onnx'), sess_options=options,
                                providers=['CPUExecutionProvider'])

    @torch.no_grad()
    def prepare(self, text, style_dp, seed):
        ids, mask = self.encode([text])
        samples = int(self.duration((ids, mask), style_dp).item() * self.sample_rate)
        frames = (samples + self.chunk_size - 1) // self.chunk_size
        if not 0 < frames <= ceil(10 * self.sample_rate / self.chunk_size):
            raise RuntimeError('Unexpected number of synthesis frames')
        noise = np.random.RandomState(seed).standard_normal((1, self.channels, frames)).astype('float32')
        return Utterance(ids, mask, torch.from_numpy(noise), torch.ones((1, 1, frames)))

    def generate(self, style, item):
        embedded = self.text_encoder(item.ids, style, item.mask)
        latent = item.latent
        for current in self.steps:
            latent = self.vector_estimator(
                latent, embedded, style, item.latent_mask, item.mask, current, self.total_step,
            )
        return self.resample(self.vocoder(latent))


class Speaker:
    def __init__(self, checkpoint):
        files = ('hyperparams.yaml', 'embedding_model.ckpt', 'classifier.ckpt',
                 'mean_var_norm_emb.ckpt', 'label_encoder.txt')
        if not all((checkpoint / name).is_file() for name in files):
            raise RuntimeError('Incomplete ECAPA model')
        self.encoder = EncoderClassifier.from_hparams(
            source=str(checkpoint),
            local_strategy=LocalStrategy.NO_LINK,
            fetch_config=FetchConfig(allow_network=False),
            overrides={'pretrained_path': str(checkpoint)},
            run_opts={'device': 'cpu'},
        ).eval().requires_grad_(False)

    def embed(self, pcm):
        return normalize(self.encoder.encode_batch(pcm).reshape(-1), dim=0)
