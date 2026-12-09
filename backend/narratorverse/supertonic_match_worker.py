"""One-shot CPU fit of a Supertonic 3 style from a reference WAV."""
from contextlib import redirect_stdout
import ctypes
from dataclasses import dataclass
from importlib.util import module_from_spec, spec_from_file_location
import json
import os
from pathlib import Path
import signal
from statistics import fmean, median
import sys
import traceback


PRESET_NAMES = tuple(f'{group}{index}' for group in ('M', 'F') for index in range(1, 6))
TRAINING_TEXTS = (
    'Jutro wyruszamy wcześnie.',
    'Za mostem skręć w prawo.',
    'Wszystko już przygotowane.',
    'Kto zostawił otwarte drzwi?',
    'Sprawdź, czy droga jest wolna.',
    'Po chwili wróciła cisza.',
)
VALIDATION_TEXTS = (
    'Na parapecie leży niebieska koperta.',
    'Po deszczu wyszło słońce.',
)
STEPS = 24
TEMPO_STEPS = 80
TEMPO_MIN = .84
TEMPO_MAX = 1.16


class MatchError(Exception):
    pass


VOICE_BASES = {'auto': ('M', 'F'), 'male': ('M',), 'female': ('F',)}
PITCH_QUANTILES = (.2, .5, .8)
PITCH_WEIGHTS = (.2, .6, .2)
PITCH_WINDOW = 7.
PITCH_JUMP = 9.
OCTAVE = 12.
PITCH_UNIT = 2.
SPECTRUM_UNIT = 1.5
ACOUSTIC_TOLERANCE = 1.
PITCH_TOLERANCE = 1.5
PITCH_VOTE_MARGIN = 2.
PITCH_OVERRIDE_MARGIN = 4.
SPECTRUM_VOTE_RATIO = .15
RELIABLE_PITCH = .5
EMBEDDING_WEIGHT = .05
OCTAVE_RADIUS = 3.
OCTAVE_SUPPORT = .25
SPECTRUM_STRONG_RATIO = .35
BAND_HEADROOM = .45
RANK_MARGIN = .005
MEDIAN_SLACK = .75
CHECKPOINT_PITCH = .5
CHECKPOINT_SPECTRUM = .25


@dataclass(frozen=True)
class PitchProfile:
    quantiles: tuple
    reliability: float
    core_share: float = 1.
    octave_share: float = 0.
    octave_direction: float = 0.


@dataclass(frozen=True)
class Checkpoint:
    rank: float
    median_error: float
    pitch: float
    spectrum: float
    voiced: float


@dataclass(frozen=True)
class AcousticTarget:
    pitch: PitchProfile
    envelope_mean: tuple
    envelope_std: tuple


@dataclass(frozen=True)
class PresetMeasure:
    name: str
    pitch: PitchProfile
    envelope_mean: tuple
    envelope_std: tuple
    similarity: float
    voiced: float


@dataclass(frozen=True)
class AcousticScore:
    measure: PresetMeasure
    pitch: float
    spectrum: float
    acoustic: float


def quantile(ordered, q):
    position = (len(ordered) - 1) * q
    low = int(position)
    high = min(low + 1, len(ordered) - 1)
    return ordered[low] + (ordered[high] - ordered[low]) * (position - low)


def pitch_profile(frames):
    values = [float(value) for value in frames]
    if not values:
        raise ValueError('No voiced frames')
    ordered = sorted(values)
    first, best = 0, (0, 0)
    for last, value in enumerate(ordered):
        while value - ordered[first] > PITCH_WINDOW:
            first += 1
        if last - first > best[1] - best[0]:
            best = first, last
    centre = quantile(ordered[best[0]:best[1] + 1], .5)
    core = [value for value in ordered if abs(value - centre) <= PITCH_WINDOW]
    above = sum(abs(value - centre - OCTAVE) <= OCTAVE_RADIUS for value in values)
    below = sum(abs(value - centre + OCTAVE) <= OCTAVE_RADIUS for value in values)
    octave_count, direction = max((above, OCTAVE), (below, -OCTAVE))
    count = len(values)
    other = 1 - (len(core) + octave_count) / count
    # Octave jumps are described by the octave mode, not counted as unreliable pitch.
    jumps = sum(abs(b - a) > PITCH_JUMP and abs(abs(b - a) - OCTAVE) > OCTAVE_RADIUS
                for a, b in zip(values, values[1:])) / max(1, count - 1)
    reliability = min(1., count / 60) * max(0., 1 - 2.5 * max(other, jumps))
    return PitchProfile(tuple(quantile(core, q) for q in PITCH_QUANTILES), reliability,
                        len(core) / count, octave_count / count, direction if octave_count else 0.)


def pitch_distance(target, candidate, shift=0.):
    return sum(weight * abs(c - t - shift) for weight, t, c in zip(PITCH_WEIGHTS, target, candidate))


def mode_distance(pitch, candidate):
    direct = pitch_distance(pitch.quantiles, candidate)
    if not pitch.octave_share:
        return direct
    octave = pitch_distance(pitch.quantiles, candidate, pitch.octave_direction)
    return (pitch.core_share * direct + pitch.octave_share * octave) / (pitch.core_share + pitch.octave_share)


def envelope_distance(target, mean, std):
    return (fmean(abs(a - b) for a, b in zip(target.envelope_mean, mean))
            + .3 * fmean(abs(a - b) for a, b in zip(target.envelope_std, std)))


def spectral_distance(target, measure):
    return envelope_distance(target, measure.envelope_mean, measure.envelope_std)


def acoustic_score(target, measure):
    pitch = mode_distance(target.pitch, measure.pitch.quantiles)
    spectrum = spectral_distance(target, measure)
    acoustic = (.5 + .5 * target.pitch.reliability) * pitch / PITCH_UNIT + spectrum / SPECTRUM_UNIT
    return AcousticScore(measure, pitch, spectrum, acoustic)


def octave_shift(target, measure):
    pitch = target.pitch
    if pitch.octave_share < OCTAVE_SUPPORT:
        return 0.
    direct = pitch_distance(pitch.quantiles, measure.pitch.quantiles)
    shifted = pitch_distance(pitch.quantiles, measure.pitch.quantiles, pitch.octave_direction)
    return pitch.octave_direction if shifted + 3 < direct else 0.


def acoustic_group(target, scores):
    best = {}
    for group in 'MF':
        members = [score for score in scores if score.measure.name[0] == group]
        if not members:
            return None, 'one-group'
        best[group] = min(s.pitch for s in members), min(s.spectrum for s in members)
    (male_pitch, male_spectrum), (female_pitch, female_spectrum) = best['M'], best['F']
    pitch = target.pitch
    pitch_margin = abs(male_pitch - female_pitch)
    spectrum_margin = abs(male_spectrum - female_spectrum)
    widest = max(male_spectrum, female_spectrum)
    pitch_vote = spectrum_vote = None
    if pitch.reliability >= RELIABLE_PITCH and pitch_margin >= PITCH_VOTE_MARGIN:
        pitch_vote = 'M' if male_pitch < female_pitch else 'F'
    if widest > 0 and spectrum_margin >= SPECTRUM_VOTE_RATIO * widest:
        spectrum_vote = 'M' if male_spectrum < female_spectrum else 'F'
    if pitch_vote and spectrum_vote in (None, pitch_vote):
        return pitch_vote, 'pitch'
    if (pitch_vote and spectrum_vote and pitch.octave_share >= OCTAVE_SUPPORT
            and spectrum_margin >= SPECTRUM_STRONG_RATIO * widest):
        return spectrum_vote, 'spectrum-over-octave'
    if pitch_vote and pitch.reliability >= .8 and pitch_margin >= PITCH_OVERRIDE_MARGIN:
        return pitch_vote, 'pitch-over-spectrum'
    if pitch_vote is None and spectrum_vote:
        return spectrum_vote, 'spectrum'
    return None, 'conflict' if pitch_vote else 'ambiguous'


def usable_bands(upper_edges, rate):
    return sum(edge <= BAND_HEADROOM * rate for edge in upper_edges)


def smooth_l1(values, targets, beta):
    return fmean(.5 * d * d / beta if d < beta else d - .5 * beta
                 for d in (abs(v - t) for v, t in zip(values, targets)))


def checkpoint_metrics(target, target_pitch, rows):
    ranks, medians, pitches, spectra, voiced = [], [], [], [], []
    for similarity, pitch, mean, std, fraction in rows:
        loss = smooth_l1(mean, target.envelope_mean, 3.) + .3 * smooth_l1(std, target.envelope_std, 3.)
        ranks.append(similarity - .035 * fmean(abs(p - t) for p, t in zip(pitch, target_pitch)) - .02 * loss)
        medians.append(abs(pitch[1] - target_pitch[1]))
        pitches.append(pitch_distance(target_pitch, pitch))
        spectra.append(envelope_distance(target, mean, std))
        voiced.append(fraction)
    return Checkpoint(fmean(ranks), fmean(medians), fmean(pitches), fmean(spectra), min(voiced))


def accept_checkpoint(initial, candidate, best_rank):
    return (candidate.rank > best_rank + RANK_MARGIN
            and candidate.median_error <= initial.median_error + MEDIAN_SLACK
            and candidate.pitch <= initial.pitch + CHECKPOINT_PITCH
            and candidate.spectrum <= initial.spectrum + CHECKPOINT_SPECTRUM
            and candidate.voiced >= .8 * initial.voiced)


def rank_presets(target, measures, voice_base='auto'):
    candidates = [m for m in measures if m.name[0] in VOICE_BASES[voice_base]]
    if not candidates:
        raise MatchError('Supertonic 3 nie znalazł głosu startowego dla tego nagrania.')
    clearest = max(m.voiced for m in candidates)
    scores = [acoustic_score(target, m) for m in candidates if m.voiced >= .6 * clearest]
    considered = [score.measure for score in scores]
    group, reason = None, 'base'
    if voice_base == 'auto':
        # Speaker embeddings rank presets only inside the acoustic gate.
        group, reason = acoustic_group(target, scores)
        if group is None:
            group = min(scores, key=lambda s: (s.acoustic, s.measure.name)).measure.name[0]
        scores = [s for s in scores if s.measure.name[0] == group]
    closest = min(s.acoustic for s in scores)
    gated = [s for s in scores if s.acoustic <= closest + ACOUSTIC_TOLERANCE]
    if target.pitch.reliability >= RELIABLE_PITCH:
        nearest = min(s.pitch for s in gated)
        gated = [s for s in gated if s.pitch <= nearest + PITCH_TOLERANCE]
    chosen = max(gated, key=lambda s: (s.measure.similarity - EMBEDDING_WEIGHT * s.acoustic, -s.acoustic))
    favourite = max(considered, key=lambda m: m.similarity)
    return chosen.measure, {
        'preset': chosen.measure.name, 'group': group or chosen.measure.name[0], 'reason': reason,
        'pitch_reliability': round(target.pitch.reliability, 3),
        'octave_share': round(target.pitch.octave_share, 3),
        'reference_f0_hz': [round(2 ** (q / 12), 1) for q in target.pitch.quantiles],
        'preset_f0_hz': [round(2 ** (q / 12), 1) for q in chosen.measure.pitch.quantiles],
        'embedding_conflict': favourite.name[0] != chosen.measure.name[0],
        'octave_shift': octave_shift(target, chosen.measure),
    }


def guard_parent():
    expected = os.environ.get('NARRATORVERSE_MATCH_PARENT')
    if expected is not None:
        pid = int(expected)
        libc = ctypes.CDLL(None, use_errno=True)
        if os.getppid() != pid:
            raise MatchError('Przerwano dopasowanie głosu Supertonic 3.')
        if libc.prctl(1, signal.SIGTERM, 0, 0, 0) != 0:
            raise OSError(ctypes.get_errno(), 'PR_SET_PDEATHSIG')
        if os.getppid() != pid:
            raise MatchError('Przerwano dopasowanie głosu Supertonic 3.')


def load_sdk(runtime):
    # Load the SDK package alone. Native imports must come from the match component.
    spec = spec_from_file_location('supertonic', runtime / 'supertonic' / '__init__.py')
    package = module_from_spec(spec)
    sys.modules[spec.name] = package
    spec.loader.exec_module(package)


def request_paths(request):
    if not isinstance(request, dict):
        raise MatchError('Nieprawidłowe dane do dopasowania głosu Supertonic 3.')
    wav, onnx, presets = (request.get(key) for key in ('wav', 'onnx', 'presets'))
    transcript = request.get('transcript')
    if (not all(isinstance(value, str) and Path(value).is_absolute() for value in (wav, onnx, presets))
            or (transcript is not None and (not isinstance(transcript, str) or len(transcript) > 1000))):
        raise MatchError('Nieprawidłowe dane do dopasowania głosu Supertonic 3.')
    voice_base = request.get('base', 'auto')
    if not isinstance(voice_base, str) or voice_base not in VOICE_BASES:
        raise MatchError('Nieprawidłowe dane do dopasowania głosu Supertonic 3.')
    return wav, Path(onnx), Path(presets), transcript.strip() if transcript else None, voice_base


class AcousticObjective:
    def __init__(self, acoustics, speaker, reference, measured, activity):
        import torch
        from torch.nn.functional import normalize
        from supertonic_match_acoustics import RATE, UnusableAudio

        self.acoustics = acoustics
        self.speaker = speaker
        frames, envelope, _ = acoustics.features(reference, measured)
        _, self.target_mean, self.target_std = acoustics.stats(frames, envelope)
        self.target = AcousticTarget(pitch_profile(frames.tolist()),
                                     tuple(self.target_mean.tolist()), tuple(self.target_std.tolist()))
        self.target_pitch = torch.tensor(self.target.pitch.quantiles, dtype=frames.dtype)
        centres, pitch = measured
        voiced = centres[pitch > 0]
        sample_count = activity.end - activity.start
        count = (sample_count + 5 * RATE - 1) // (5 * RATE)
        embeddings = []
        for index in range(count):
            first = activity.start + index * sample_count // count
            last = activity.start + (index + 1) * sample_count // count
            if ((first <= voiced) & (voiced < last)).sum() >= 12:
                embeddings.append(speaker.embed(reference[:, first:last]))
        if not embeddings:
            raise UnusableAudio('W próbce jest za mało wyraźnej mowy. Wybierz inne nagranie.')
        self.target_speaker = normalize(torch.stack(embeddings).mean(dim=0), dim=0)

    def measure(self, pcm, measured=None):
        if measured is None:
            measured = self.acoustics.measure_pitch(pcm)
        pitch, envelope, voiced = self.acoustics.features(pcm, measured)
        return *self.acoustics.stats(pitch, envelope), voiced

    def preset_measure(self, name, pcm):
        import torch

        frames, envelope, voiced = self.acoustics.features(pcm, self.acoustics.measure_pitch(pcm))
        similarity = torch.dot(self.target_speaker, self.speaker.embed(pcm)).item()
        return PresetMeasure(name, pitch_profile(frames.tolist()), tuple(envelope.mean(dim=0).tolist()),
                             tuple(envelope.std(dim=0).tolist()), similarity, voiced)

    def align_pitch(self, shift):
        self.target_pitch = self.target_pitch + shift

    def losses(self, pcm):
        import torch
        from torch.nn.functional import smooth_l1_loss

        pitch, envelope_mean, envelope_std, voiced = self.measure(pcm)
        similarity = torch.dot(self.target_speaker, self.speaker.embed(pcm))
        pitch_loss = smooth_l1_loss(pitch, self.target_pitch, beta=1.)
        spectrum_loss = (smooth_l1_loss(envelope_mean, self.target_mean, beta=3.)
                         + .3 * smooth_l1_loss(envelope_std, self.target_std, beta=3.))
        return 1 - similarity, pitch_loss, spectrum_loss, pitch, voiced


def read_preset(path):
    import torch

    profile = json.loads(path.read_text(encoding='utf-8'))
    ttl = torch.tensor(profile['style_ttl']['data'], dtype=torch.float32)
    dp = torch.tensor(profile['style_dp']['data'], dtype=torch.float32)
    if (ttl.shape != (1, 50, 256) or dp.shape != (1, 8, 16)
            or not torch.isfinite(ttl).all() or not torch.isfinite(dp).all()
            or (ttl.norm(dim=-1) <= 0).any()):
        raise RuntimeError(f'Invalid preset: {path.name}')
    return profile, ttl, dp


def choose_preset(synthesis, objective, presets, progress, voice_base='auto'):
    import torch
    from torch.nn.functional import normalize
    from supertonic_match_acoustics import UnusableAudio

    names = [name for name in PRESET_NAMES if name[0] in VOICE_BASES[voice_base]]
    styles, measures = {}, []
    with torch.no_grad():
        for index, name in enumerate(names, 1):
            profile, ttl, dp = read_preset(presets / f'{name}.json')
            base = normalize(ttl, dim=-1)
            pcm = synthesis.generate(base, synthesis.prepare(TRAINING_TEXTS[0], dp, 101))
            try:
                measures.append(objective.preset_measure(name, pcm))
                styles[name] = profile, base, dp
            except UnusableAudio:
                pass
            progress('selecting', index, len(names))
    if not measures:
        raise MatchError('Supertonic 3 nie znalazł głosu startowego dla tego nagrania.')
    chosen, details = rank_presets(objective.target, measures, voice_base)
    print(f'Preset selection: {json.dumps(details)}', file=sys.stderr)
    objective.align_pitch(details['octave_shift'])
    return styles[chosen.name]


def calibrate(synthesis, objective, base, items, progress):
    import torch
    from supertonic_match_acoustics import UnusableAudio

    norms = []
    for index, item in enumerate(items, 1):
        try:
            style = base.clone().requires_grad_()
            speaker, _, spectrum, pitch, _ = objective.losses(synthesis.generate(style, item))
            terms = (speaker, pitch.mean(), spectrum)
            weights = []
            for term_index, term in enumerate(terms, 1):
                gradient, = torch.autograd.grad(term, style, retain_graph=term_index < len(terms))
                tangent = gradient - (gradient * base).sum(dim=-1, keepdim=True) * base
                weights.append(tangent.norm().item())
            norms.append(weights)
        except UnusableAudio:
            pass
        progress('calibrating', index, len(items))

    if not norms:
        raise MatchError('Nie udało się zmierzyć wysokości głosu podczas dopasowania.')
    speaker, pitch, spectrum = (median(values) for values in zip(*norms))
    if not all(1e-8 < value < float('inf') for value in (speaker, pitch, spectrum)):
        raise MatchError('Nie udało się ustalić parametrów dopasowania barwy.')
    return .5 * speaker / pitch, .2 * speaker / spectrum


def score(synthesis, objective, style, validation):
    import torch
    from supertonic_match_acoustics import UnusableAudio

    rows = []
    with torch.no_grad():
        for item in validation:
            pcm = synthesis.generate(style, item)
            try:
                pitch, envelope_mean, envelope_std, voiced = objective.measure(pcm)
            except UnusableAudio:
                return None
            similarity = torch.dot(objective.target_speaker, objective.speaker.embed(pcm)).item()
            rows.append((similarity, tuple(pitch.tolist()), tuple(envelope_mean.tolist()),
                         tuple(envelope_std.tolist()), voiced))
    return checkpoint_metrics(objective.target, objective.target_pitch.tolist(), rows)


def fit_timbre(synthesis, objective, base, dp, progress):
    import torch
    from torch.nn.functional import normalize
    from supertonic_match_acoustics import UnusableAudio

    validation = [synthesis.prepare(text, dp, seed) for text, seed in zip(VALIDATION_TEXTS, (101, 193))]
    initial = score(synthesis, objective, base, validation)
    if initial is None:
        raise MatchError('Supertonic 3 nie uzyskał wyraźnej mowy w próbach dopasowania.')
    calibration = [synthesis.prepare(TRAINING_TEXTS[index], dp, seed) for index, seed in ((0, 12), (4, 59))]
    pitch_weight, spectral_weight = calibrate(synthesis, objective, base, calibration, progress)
    pitch_weight *= .5 + .5 * objective.target.pitch.reliability
    style = torch.nn.Parameter(base.clone())
    optimizer = torch.optim.Adam([style], lr=.001, betas=(.9, .99))
    best_rank = initial.rank
    best_style = None
    for step in range(STEPS):
        text = TRAINING_TEXTS[step % len(TRAINING_TEXTS)]
        seed = (12, 59, 113, 179)[step // len(TRAINING_TEXTS)]
        item = synthesis.prepare(text, dp, seed)
        optimizer.param_groups[0]['lr'] = .001 * min(1., (step + 1) / 4) * (1 - .5 * step / STEPS)
        optimizer.zero_grad(set_to_none=True)
        try:
            speaker, pitch, spectrum, _, _ = objective.losses(synthesis.generate(style, item))
        except UnusableAudio as error:
            raise MatchError('W trakcie dopasowania głos stracił wyraźną wysokość.') from error
        objective_value = speaker + pitch_weight * pitch + spectral_weight * spectrum
        objective_value = objective_value + .05 * (1 - (style * base).sum(dim=-1).mean())
        objective_value.backward()
        with torch.no_grad():
            gradient = style.grad
            if not torch.isfinite(gradient).all() or gradient.norm() <= 0:
                raise MatchError('Nie udało się poprawnie dopasować barwy z tego nagrania.')
            gradient.sub_((style * gradient).sum(dim=-1, keepdim=True) * style)
            torch.nn.utils.clip_grad_norm_([style], 1.)
        optimizer.step()
        with torch.no_grad():
            style.copy_(normalize(style, dim=-1))
        if (step + 1) % 8 == 0:
            result = score(synthesis, objective, style, validation)
            if result is not None and accept_checkpoint(initial, result, best_rank):
                best_rank = result.rank
                best_style = style.detach().clone()
            print(f'Checkpoint {step + 1}: {result}', file=sys.stderr)
        progress('fitting', step + 1, STEPS)
    if best_style is None:
        print('Checkpoint: none accepted, keeping the selected preset', file=sys.stderr)
        return base.detach().clone()
    return best_style


def tempo_ratio(synthesis, acoustics, activity, style, dp):
    import torch
    from supertonic_match_acoustics import UnusableAudio

    reference_rate = activity.syllables_per_second
    if reference_rate is None:
        return 1.
    estimations = []
    with torch.no_grad():
        for text, seed in zip(VALIDATION_TEXTS, (101, 193)):
            pcm = synthesis.generate(style, synthesis.prepare(text, dp, seed))
            try:
                rate = acoustics.activity(pcm, acoustics.measure_pitch(pcm)).syllables_per_second
            except UnusableAudio:
                continue
            if rate is not None:
                estimations.append(rate)
    return min(1., median(estimations) / reference_rate) if len(estimations) == 2 else 1.


def bound_tempo(synthesis, tokens, start, candidate):
    import numpy as np
    import torch

    ids, mask = tokens
    session = synthesis.duration_session()
    count = len(ids)

    def predict(dp):
        return session.run(None, {
            'text_ids': ids.numpy(), 'text_mask': mask.numpy(),
            'style_dp': np.repeat(dp.detach().numpy(), count, axis=0),
        })[0].ravel()

    original = predict(start)
    if not np.isfinite(original).all() or (original <= 0).any():
        return start

    def acceptable(style):
        ratios = predict(style) / original
        return bool(np.all((TEMPO_MIN <= ratios) & (ratios <= TEMPO_MAX)))

    with torch.no_grad():
        if acceptable(candidate):
            return candidate
        lo, hi = 0., 1.
        for _ in range(15):
            fraction = (lo + hi) / 2
            if acceptable(torch.lerp(start, candidate, fraction)):
                lo = fraction
            else:
                hi = fraction
        return torch.lerp(start, candidate, lo)


def fit_tempo(synthesis, acoustics, activity, style, start, transcript, progress):
    import torch

    if transcript:
        texts = [transcript]
    else:
        texts = [*TRAINING_TEXTS, *VALIDATION_TEXTS]
        ratio = tempo_ratio(synthesis, acoustics, activity, style, start)
        if ratio >= .98:
            progress('tempo', 1, 1)
            return start

    tokens = synthesis.encode(texts)
    with torch.no_grad():
        prediction = synthesis.duration(tokens, start)
        ratio = activity.duration / prediction.item() if transcript else ratio
        target = prediction * max(TEMPO_MIN, min(TEMPO_MAX, ratio))

    candidate = torch.nn.Parameter(start.clone())
    optimizer = torch.optim.Adam([candidate], lr=.005)
    for step in range(1, TEMPO_STEPS + 1):
        optimizer.zero_grad(set_to_none=True)
        predicted = synthesis.duration(tokens, candidate)
        objective = (predicted.log() - target.log()).square().mean() + (candidate - start).square().mean()
        objective.backward()
        optimizer.step()
        if step % 5 == 0 and step < TEMPO_STEPS:
            progress('tempo', step, TEMPO_STEPS)
    probes = synthesis.encode(list(dict.fromkeys([*texts, *TRAINING_TEXTS, *VALIDATION_TEXTS])))
    fitted = bound_tempo(synthesis, probes, start, candidate.detach())
    progress('tempo', TEMPO_STEPS, TEMPO_STEPS)
    return fitted


def run(component, runtime, request, progress):
    wav, onnx, presets, transcript, voice_base = request_paths(request)
    os.environ['HF_HUB_OFFLINE'] = '1'
    os.environ['PYTHONNOUSERSITE'] = '1'
    os.environ['CUDA_VISIBLE_DEVICES'] = ''
    sys.path.extend((str(component), str(Path(__file__).parent)))
    load_sdk(runtime)

    import torch
    from supertonic_match_acoustics import Acoustics, UnusableAudio, read_reference
    from supertonic_match_models import Speaker, Synthesis

    torch.set_num_threads(2)
    torch.set_num_interop_threads(1)
    torch.backends.nnpack.set_flags(False)
    torch.manual_seed(2026)
    acoustics = Acoustics()
    try:
        pcm, rate = read_reference(wav)
        acoustics.band_count = usable_bands(acoustics.upper_edges, rate)
        measured = acoustics.measure_pitch(pcm)
        activity = acoustics.activity(pcm, measured)
        with torch.no_grad():
            objective = AcousticObjective(acoustics, Speaker(component / 'ecapa'), pcm, measured, activity)
    except UnusableAudio as error:
        raise MatchError(str(error)) from error

    synthesis = Synthesis(onnx)
    profile, ttl, dp = choose_preset(synthesis, objective, presets, progress, voice_base)
    ttl = fit_timbre(synthesis, objective, ttl, dp, progress)
    dp = fit_tempo(synthesis, acoustics, activity, ttl, dp, transcript, progress)
    return {'style_ttl': dict(profile['style_ttl'], data=ttl.tolist()),
            'style_dp': dict(profile['style_dp'], data=dp.tolist())}


def main():
    sys.stdout.flush()
    with os.fdopen(os.dup(sys.stdout.fileno()), 'w', encoding='utf-8') as protocol:
        os.dup2(sys.stderr.fileno(), sys.stdout.fileno())

        def send(frame):
            print(json.dumps(frame, ensure_ascii=False, allow_nan=False, separators=(',', ':')),
                  file=protocol, flush=True)

        def progress(stage, done, total):
            send({'stage': stage, 'done': done, 'total': total})

        try:
            with redirect_stdout(sys.stderr):
                guard_parent()
                if len(sys.argv) != 3:
                    raise MatchError('Brakuje komponentów dopasowania głosu Supertonic 3.')
                component, runtime = map(Path, sys.argv[1:])
                try:
                    request = json.load(sys.stdin)
                except (ValueError, RecursionError) as error:
                    raise MatchError('Nieprawidłowe dane do dopasowania głosu Supertonic 3.') from error
                result = run(component, runtime, request, progress)
                send({'style': result})
        except MatchError as error:
            send({'error': str(error)})
            return 1
        except Exception:
            traceback.print_exc(file=sys.stderr)
            send({'error': 'Supertonic 3 nie mógł dopasować głosu. Sprawdź nagranie i zainstalowane komponenty.'})
            return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())
