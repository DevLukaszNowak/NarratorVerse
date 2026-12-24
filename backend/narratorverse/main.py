"""Qt backend event loop, managed via JSON stdin/stdout, without QML/game hooks."""
from __future__ import annotations
import json
import hashlib
import locale
import logging
from logging.handlers import RotatingFileHandler
import math
import os
from pathlib import Path
import signal
import sys
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, replace
from itertools import count
from threading import Thread, Event
import time

from PySide6.QtCore import QObject, QTimer, Signal, Qt
from PySide6.QtGui import QGuiApplication
from game_optimization_linux import config
from game_optimization_linux.models.narrator import NormalizedRect, PcmAudio
from game_optimization_linux.services.narrator_audio import QtNarratorAudioOutput
from game_optimization_linux.services.narrator_capture import PortalScreenCaptureProvider
from game_optimization_linux.services.narrator_portal import QtPortalScreenCastBackend
from game_optimization_linux.services.narrator_ocr import TesseractOcrProvider
from game_optimization_linux.services.narrator_rapidocr import RapidOcrProvider
from game_optimization_linux.services.narrator_translation import (
    ARGOS_SPANISH_COMPONENT_ID, ArgosCTranslate2TranslationProvider,
)
from game_optimization_linux.services.narrator_tts import PiperPolishTtsProvider, piper_voice_metadata
from .pipeline import StandalonePipeline
from game_optimization_linux.services.narrator_persistence import CaptureGrantRepository
from game_optimization_linux.services.narrator_region import encode_region_preview
from .profiles import Profiles
from .protocol import Writer, decode, MAX_FRAME
from .addons import CHATTERBOX_COMPONENT, PIPER_ID, VOICE_TRAINING_ID, VOIDEK_ID, addon_definitions, describe_addons
from .components import ComponentManager
from .migration import migrate, moved_engines, remove_retired, restore, retired_data
from .verse_ocr.provider import VerseOcrProvider
from .verse_tts import VerseTtsProvider, VERSE_ID
from .verse_voice import VerseVoice
from .ocr_log import record_timing
from .usage_monitor import UsageMonitor
from .chatterbox_tts import (CHATTERBOX_ID, CHATTERBOX_PERFORMANCE_MODES, CHATTERBOX_DEVICE_MODES, ChatterboxTtsProvider,
                            performance_diagnostics_enabled, performance_event, validate_voice_name)
from .tts_router import OcrTtsProvider
from game_optimization_linux.services.narrator_components import DEFAULT_NARRATOR_COMPONENTS
from .seed import seed
from .quick_read import QuickRead, validate_options
from . import filechooser
from .runtime_checks import native_runtimes, tesseract_runtime
from .audio_balance import AudioBalance, list_targets, normalize_speech
from .experiments import ExperimentOptions, DialogueTrace
from .asr_panel import AsrPanel
from .asr_assets import (ASR_ENGINE_MODELS, ASR_MODEL_ID, ASR_PARAKEET_ID, ASR_RUNTIME_ID, ASR_VOICE_MODEL_ID,
                         asr_component_definitions, describe_asr_rows)
from .asr_process import asr_runtime_status, legacy_asr_requested, list_applications

_PLAYBACK_TIMINGS = ('accepted_to_speech_ms', 'recognized_to_speech_ms', 'frame_to_speech_ms', 'audio_queue_wait_ms')
_DROP_REASONS = {
    'dialogue_dropped': frozenset({'queue_overflow', 'stale_queue', 'previous_audio_failed', 'tts_unavailable',
                                   'translation_failed', 'translation_empty', 'tts_text_empty',
                                   'same_crop_repetition', 'tts_failed', 'playback_submission_failed'}),
    'audio_dropped': frozenset({'queue_overflow', 'capture_paused'}),
    'audio_failed': frozenset({'unsupported_format', 'no_output_device', 'format_not_supported',
                               'buffer_open_failed', 'refill_stalled', 'backend_error'}),
    'audio_truncated': frozenset({'ended_early'}),
    'ocr_rejected': frozenset({'recent_playback'}),
}
_RENAMED_DROPS = {'tts_same_crop_repetition': 'same_crop_repetition', 'tts_failed': 'tts_failed',
                  'playback_submission_failed': 'playback_submission_failed'}
_ACCEPT_REASONS = frozenset({'new_episode_consensus', 'progressive_suffix'})
_ERROR_TYPES = frozenset({'RuntimeError', 'ValueError', 'OSError', 'TimeoutError', 'BrokenPipeError', 'ConnectionError'})
_FUNNEL_KEYS = ('observations', 'rejectedEmpty', 'rejectedLowConfidence', 'rejectedNoStrongLine',
                'rejectedDespiteStrongLine', 'rejectedDuplicate', 'candidateStarted', 'candidateAbandoned',
                'candidateReplacedDissimilar', 'accepted', 'ttsSubmitted', 'playedToCompletion',
                'supersededInAudioQueue')
_REJECTION_KEYS = ('empty', 'noise', 'low_confidence', 'min_alphabetic', 'digit_ratio', 'symbol_ratio',
                   'isolated_fragments', 'alphanumeric_noise', 'alphabetic_noise', 'unstable', 'duplicate',
                   'recent_playback')


def _identifier(value):
    return value if type(value) is int and value >= 0 else None


def _counts(values, names):
    values = values if isinstance(values, dict) else {}
    return {name: values[name] for name in names if _identifier(values.get(name)) is not None}


def _code(value, allowed):
    return value if isinstance(value, str) and value in allowed else 'other'


def ocr_performance_event(event, data):
    ids = {name: data[name] for name in ('phrase_id', 'episode_id', 'merged_into_id')
           if _identifier(data.get(name)) is not None}
    if event == 'playback_started':
        timings = {key: data.get(key) for key in _PLAYBACK_TIMINGS}
        return 'ocr_playback', {**{key: value if type(value) in (int, float) else None
                                   for key, value in timings.items()}, **ids}
    if event == 'session_stopped':
        return 'ocr_funnel', {'funnel': _counts(data.get('funnel'), _FUNNEL_KEYS),
                              'rejections': _counts(data.get('ocr_rejections'), _REJECTION_KEYS)}
    if event == 'dialogue_merged':
        return 'ocr_merged', ids
    if event == 'ocr_decision':
        if data.get('decision') == 'accepted' and _code(data.get('reason'), _ACCEPT_REASONS) != 'other':
            return 'ocr_accepted', {'reason': data['reason'], **ids}
        if data.get('decision') != 'rejected_recent_repeat':
            return None
        stage, reason = 'ocr_rejected', 'recent_playback'
    elif event in _RENAMED_DROPS:
        stage, reason = 'dialogue_dropped', _RENAMED_DROPS[event]
    elif event == 'dialogue_dropped':
        stage, reason = event, data.get('reason')
    elif data.get('origin') != 'dialogue':
        return None
    elif event == 'audio_dropped' and _code(data.get('reason'), _DROP_REASONS['audio_dropped']) != 'other':
        stage, reason = event, data['reason']
    elif event == 'sink_failure':
        stage, reason = 'audio_failed', data.get('cause')
    elif event == 'sink_terminal' and data.get('cause') == 'ended_early':
        stage, reason = 'audio_truncated', 'ended_early'
    else:
        return None
    fields = {'stage': stage, 'reason': _code(reason, _DROP_REASONS[stage]), **ids}
    if 'error_type' in data:
        fields['error_type'] = _code(data['error_type'], _ERROR_TYPES)
    age = data.get('queue_age_ms')
    if type(age) is int and age >= 0 or type(age) is float and math.isfinite(age) and age >= 0:
        fields['queue_age_ms'] = round(age, 1)
    return 'ocr_drop', fields



class NoGameRequirement:
    def is_active(self, _profile_id): return True

class CaptureGate:
    """Keep portal open while editing/paused; never expose uncropped web capture."""
    def __init__(self, provider):
        self.provider, self.reading, self.frame = provider, False, None
        self.epoch = 0
    def __getattr__(self, name): return getattr(self.provider, name)
    def start(self, request, *, frame_callback, state_callback):
        self.frame = None
        self.epoch += 1
        epoch = self.epoch
        def receive(frame):
            if epoch != self.epoch: return
            self.frame = frame
            if self.reading: frame_callback(frame)
        def state_changed(state, message):
            if epoch == self.epoch: state_callback(state, message)
        self.provider.start(request, frame_callback=receive, state_callback=state_changed)
    def stop(self):
        self.epoch += 1
        self.reading = False
        self.frame = None
        self.provider.stop()

class AuxiliaryAudio:
    def __init__(self, gate):
        self.gate = gate

    def __getattr__(self, name):
        return getattr(self.gate, name)

    def play(self, pcm, **kwargs):
        self.gate.play_output(pcm, **kwargs)


class AudioGate:
    def __init__(self, audio, capture, balance=None, *, dropped=None):
        self.audio, self.capture, self.balance = audio, capture, balance
        self.dropped = dropped
        self.auxiliary = AuxiliaryAudio(self)
        self.normalize = False
        self.record_pcm = None
        self.tokens = count(1)

    def __getattr__(self, name):
        return getattr(self.audio, name)

    def play(self, pcm, **kwargs):
        if self.capture.reading:
            pcm = normalize_speech(pcm) if self.normalize and kwargs.get("stream") is None else pcm
            if self.record_pcm:
                self.record_pcm(pcm, kwargs['request_id'])
            self.play_output(pcm, **kwargs)
        elif self.dropped is not None:
            try:
                self.dropped(kwargs['request_id'])
            except Exception:
                logging.getLogger(__name__).exception('Dialogue drop diagnostic failed')

    def play_output(self, pcm, **kwargs):
        if self.balance is not None:
            epoch, token = self.balance.epoch, next(self.tokens)
            completed, failed = kwargs['completed_callback'], kwargs['error_callback']
            terminal = kwargs.get('terminal_callback')
            first_pcm = kwargs.get('first_pcm_callback')
            released = False

            def on_first_pcm():
                if not released and self.balance.epoch == epoch and kwargs['volume'] > 0 and (kwargs.get('stream') is not None or any(pcm.samples)):
                    self.balance.started(epoch, token, request_id=kwargs['request_id'])
                    self.balance.tick(True)
                if first_pcm is not None:
                    first_pcm()

            def release():
                nonlocal released
                if not released:
                    released = True
                    if self.balance.epoch == epoch:
                        self.balance.finished(epoch, token)
                        self.balance.tick(True)

            def on_terminal():
                release()
                if terminal is not None:
                    terminal()

            def on_complete():
                release()
                completed()

            def on_error(message):
                release()
                if self.balance.epoch == epoch:
                    self.balance.reset()
                    self.balance.tick(False)
                failed(message)

            kwargs = {**kwargs, 'first_pcm_callback': on_first_pcm,
                      'completed_callback': on_complete, 'error_callback': on_error,
                      'terminal_callback': on_terminal}
        self.audio.play(pcm, **kwargs)

    def stop(self):
        if self.balance is not None:
            self.balance.reset()
            self.balance.tick(False)
        self.audio.stop()


def create_dialogue_trace(options, *, asr_diagnostics=False):
    if not options.trace_path:return None
    try:
        return DialogueTrace(options.trace_path,run_id=options.run_id)
    except OSError:
        if not asr_diagnostics:raise
        logging.getLogger(__name__).exception('ASR diagnostics unavailable; processing continues without trace')
        return None


RETIRED_ID = 'tts.retired'


def retired_row(paths):
    if not paths:
        return []
    size = sum(file.stat().st_size for path in paths for file in (path, *path.rglob('*')) if file.is_file() and not file.is_symlink())
    return [{'component_id': RETIRED_ID, 'name': 'Pliki wycofanych silników', 'state': 'available', 'installed': True, 'managed': True,
             'installable': False, 'origin': 'local', 'verified': False, 'summary': 'Modele Pocket TTS i Supertonic 3. '
             'Program już ich nie używa. Możesz je usunąć, żeby odzyskać miejsce. Własne głosy z tych silników zostaną na dysku.', 'message': '', 'version': '', 'license_id': '',
             'attribution': '', 'download_size_bytes': None, 'installed_size_bytes': size}]


def create_audio_timing_log():
    if os.environ.get('NARRATORVERSE_AUDIO_TIMINGS') != '1':
        return None
    data = Path(os.environ.get('XDG_DATA_HOME') or Path.home() / '.local/share')
    path = data / 'narratorverse/diagnostics/ocr-tts.jsonl'
    try:
        path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        return RotatingFileHandler(path, maxBytes=2_000_000, backupCount=2, encoding='utf-8')
    except OSError:
        logging.warning('Nie można otworzyć dziennika czasów audio %s', path)
        return None


class Backend(QObject):
    request = Signal(object)
    completed = Signal(object)
    def __init__(self, app, writer):
        super().__init__()
        self.app, self.writer = app, writer
        self.audio_timing_log = create_audio_timing_log()
        self.usage_monitor = None
        self.experiments = ExperimentOptions.from_environment()
        asr_diagnostics=os.environ.get('NARRATORVERSE_ASR_DIAGNOSTICS')=='1'
        self.trace = create_dialogue_trace(self.experiments,asr_diagnostics=asr_diagnostics)
        if asr_diagnostics and self.trace:
            try:
                paths=[Path(__file__),Path(__file__).with_name('asr_panel.py'),Path(__file__).with_name('asr_worker.py')]
                self.trace.emit('asr_diagnostic_runtime',pid=os.getpid(),
                                sources={str(p):hashlib.sha256(p.read_bytes()).hexdigest() for p in paths})
            except OSError:
                logging.getLogger(__name__).exception('ASR runtime fingerprint unavailable')
        self.pool = ThreadPoolExecutor(max_workers=3, thread_name_prefix='narratorverse-adapter')
        seed()
        migrate(config.CONFIG_DIR, {path.parent.name for path in config.NARRATOR_COMPONENTS_DIR.glob('*/component.json')})
        self.profiles = Profiles()
        self.capture = CaptureGate(PortalScreenCaptureProvider(QtPortalScreenCastBackend()))
        self.ocr = TesseractOcrProvider()
        self.rapid = RapidOcrProvider()
        self.verse_ocr = VerseOcrProvider()
        engines = [self.verse_ocr, self.ocr, self.rapid] if self.verse_ocr.available else [self.ocr, self.rapid]
        self.argos = ArgosCTranslate2TranslationProvider(
            spanish_component_path=config.NARRATOR_COMPONENTS_DIR / ARGOS_SPANISH_COMPONENT_ID,
        )
        self.translator = self.argos
        if self.experiments.translation == 'quickmt':
            from .quickmt import QuickMTTranslationProvider
            directory = self.experiments.quickmt_dir or config.DATA_DIR / 'experiments/quickmt-en-pl'
            self.translator = QuickMTTranslationProvider(directory)
        self.tts = PiperPolishTtsProvider()
        self.chatterbox = ChatterboxTtsProvider(config.NARRATOR_COMPONENTS_DIR / CHATTERBOX_COMPONENT,
            custom_dir=config.DATA_DIR / 'chatterbox-voices')
        mode = self.profiles.data.get('chatterbox_performance', 'quality')
        if mode in CHATTERBOX_PERFORMANCE_MODES:
            self.chatterbox.set_performance_mode(mode)
        device = self.profiles.data.get('chatterbox_device', 'gpu')
        if device in CHATTERBOX_DEVICE_MODES:
            self.chatterbox.set_device_mode(device)
        self.verse = VerseTtsProvider(voices=config.DATA_DIR / 'verse-voices')
        self.verse_voice = VerseVoice(config.DATA_DIR / 'verse-voices', config.NARRATOR_COMPONENTS_DIR, filechooser.choose_recording,
                                      changed=lambda: self.completed.emit({'after': 'verse_voice'}))
        self.ocr_tts = OcrTtsProvider(self.tts, self.chatterbox, self.verse)
        self.balance = AudioBalance(config.STATE_DIR)
        self.audio = AudioGate(QtNarratorAudioOutput(
            diagnostic=self.record_ocr_event,
            diagnostic_context=lambda: dict(self.pipeline.diagnostic_context(),
                origin='dialogue' if self.capture.reading else 'auxiliary')), self.capture, self.balance,
            dropped=lambda request_id: self.record_ocr_event(
                'audio_dropped', phrase_id=request_id, reason='capture_paused', origin='dialogue',
                **self.pipeline.diagnostic_context()))

        if self.trace and os.environ.get('NARRATORVERSE_OCR_WAV') == '1':
            self.audio.record_pcm = lambda pcm, request: self.trace.emit(
                'ocr_wav', pcm=pcm.samples, channels=pcm.channels, sample_rate=pcm.sample_rate,
                phrase_id=request, **self.pipeline.diagnostic_context())
        self.quick = QuickRead(self.ocr_tts, self.audio.auxiliary, self.emit)
        self.asr_panel = AsrPanel(self.translator, self.ocr_tts, self.audio.auxiliary, self.emit,
                                 diagnostic=self.trace.emit if asr_diagnostics and self.trace else None)
        self.voice_job = False
        self.voice_job_generation = None
        self.voice_preview_provider = None
        self.voice_cancelled = Event()
        self.components_refreshing = False
        self.chatterbox_refreshing = False
        self.region_confirmed = False
        self.region_required = False
        self.pipeline = StandalonePipeline(self.capture, engines[0], self.translator, self.ocr_tts, self.audio, NoGameRequirement(), ocr_providers=engines[1:],
            exact_cooldown=self.experiments.exact_cooldown,
            diagnostic=self.record_ocr_event,
            bypass_translation_cache=self.experiments.bypass_translation_cache)
        self.manager = ComponentManager(definitions=(*DEFAULT_NARRATOR_COMPONENTS,
            *addon_definitions(), *asr_component_definitions()), progress=lambda size,total:
            self.emit('download', {'bytes': size, 'total': total, 'component': self.component_job,
                                   'status': self.manager.download_status}))
        self.component_job = ''
        self.component_action = ''
        self.component_list = []
        self.preview_pending = False
        self.preview_future = None
        self.closed = False
        self.voice_generation = 0
        self.preview_generation = 0
        self.request.connect(self.handle, Qt.ConnectionType.QueuedConnection)
        self.completed.connect(self.finish_job, Qt.ConnectionType.QueuedConnection)
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.tick)
        self.timer.start(150)
        self.apply_ocr()
        self.refresh_components(check_chatterbox=True)

    def record_ocr_event(self, event, **data):
        timing_log = getattr(self, 'audio_timing_log', None)
        if timing_log is not None:
            record_timing(timing_log, self.ocr_tts.provider_id, event, data)
        if self.ocr_tts.provider_id == CHATTERBOX_ID and performance_diagnostics_enabled():
            measured = ocr_performance_event(event, data)
            if measured is not None:
                kind, fields = measured
                if _identifier(data.get('generation')) is not None:
                    fields['generation'] = data['generation']
                performance_event(kind, mode=self.chatterbox.performance_mode,
                                  device=getattr(self.chatterbox, 'device_mode', 'gpu'), **fields)
        if self.trace:
            self.trace.emit(event, **data)

    def emit(self, event, data):
        self.writer.send({'event': event, 'data': data})

    def async_job(self, request_id, fn, after=None, generation=None):
        future = self.pool.submit(fn)
        def done(f):
            try: result = {'id': request_id, 'result': f.result(), 'after': after}
            except Exception as error:
                logging.exception('Background operation failed')
                result = {'id': request_id, 'error': str(error), 'after': after}
            result['generation'] = generation
            self.completed.emit(result)
        future.add_done_callback(done)

    def finish_job(self, result):
        after = result.pop('after', None)
        generation = result.pop('generation', None)
        if after == 'voice' and generation == self.voice_generation and 'error' in result:
            self.voice_job = False
            self.voice_job_generation = None
            self.voice_preview_provider = None
        stale = self.closed or (after == 'voice' and generation != self.voice_generation) or (after == 'preview' and generation != self.preview_generation)
        if stale:
            if result.get('id') is not None:
                if after == 'voice' and not self.closed:
                    self.writer.send({'id': result['id'], 'result': False})
                else:
                    self.writer.send({'id': result['id'], 'error': 'Operacja anulowana'})
            return
        if after == 'verse_voice':
            self.emit('profiles', self.view())
            self.emit('session', self.session())
            return
        if after == 'components':
            component = self.component_job
            self.component_job = ''
            self.component_action = ''
            if 'error' in result: self.manager.failures[component] = result['error']
            else:
                self.manager.failures.pop(component, None)
            self.refresh_components(check_chatterbox=component == CHATTERBOX_COMPONENT)
        if after in ('component_status', 'chatterbox_status'):
            if after == 'chatterbox_status':
                self.chatterbox_refreshing = False
            else:
                self.components_refreshing = False
            if 'result' in result:
                if after == 'component_status':
                    self.component_list = result['result']
                    self.restore_engines()
                self.describe_chatterbox()
                self.emit('components', self.component_list)
                self.emit('profiles', self.view())
        if after == 'preview': self.preview_future = None
        if after == 'voice' and 'result' in result:
            pcm, volume = result.pop('result')
            def finished(message=None):
                if generation != self.voice_generation: return
                self.voice_job = False
                self.voice_job_generation = None
                self.voice_preview_provider = None
                self.emit('voice_preview', {'state': 'error' if message else 'finished'})
                if message: self.emit('error', {'message': message})
            self.audio.auxiliary.play(pcm, volume=volume, request_id=0,
                started_callback=lambda *_: self.emit('voice_preview', {'state': 'playing'}),
                completed_callback=finished, error_callback=finished)
            result['result'] = True
        if after == 'verse_removed':
            after = 'voices'
            if removed := result.get('result'):
                self.verse_voice.forget(removed)
                try:
                    self.profiles.forget_verse_voice(removed)
                    if self.quick.options.get('verse_voice_id') == removed:
                        self.quick.save({'verse_voice_id': ''})
                except (OSError, RuntimeError):
                    logging.exception('Removed voice is still selected in a profile')
        if after == 'voices':
            self.voice_job = False
            self.emit('profiles', self.view())
        if after == 'preview' and 'result' in result:
            self.emit('preview', result['result'])
        elif result.get('id') is not None: self.writer.send(result)
        elif 'error' in result: self.emit('error', {'message': result['error']})

    def view(self):
        def piper_entry(voice):
            row = {**asdict(voice), 'installed': False}
            if voice.custom:
                row.pop('language')
            try:
                model, configuration = self.tts._voice_paths(voice)
                language, gender = piper_voice_metadata(configuration)
                if language:
                    row['language'] = language
                if gender:
                    row['gender'] = gender
                if self.tts.voice_available(voice.voice_id) and model.stat().st_size:
                    row['installed'] = voice.custom or any(c['component_id'] == voice.component_id and c.get('installed')
                                                            for c in self.component_list)
            except (OSError, ValueError):
                pass
            return row
        voices = [piper_entry(voice) for voice in self.tts.voices]
        chatterbox_component, chatterbox_issue = self.chatterbox.component_issue
        engines = [
            {'id': VERSE_ID, 'name': 'VerseTTS', 'description': 'Wbudowany silnik. Naturalny głos, angielskie imiona i nazwy, 1 wątek procesora.',
             'voices': self.verse.voices(), 'clone_available': self.verse_voice.available,
             'clone_component': next((c for c in (VOICE_TRAINING_ID, ASR_RUNTIME_ID, ASR_MODEL_ID) if not any(
                 row['component_id'] == c and row.get('installed') for row in self.component_list)), ''),
             'voice_key': 'verse_voice_id', 'default_voice': self.verse.default_voice_id,
             'ready': self.verse.available, 'component': '',
             'message': '' if self.verse.available else 'Brak plików VerseTTS w tej paczce.'},
            {'id': '', 'name': 'Piper', 'description': 'Dodatek. Najmniejsze wymagania, własne głosy ONNX.',
             'voices': voices, 'voice_key': 'voice_id', 'ready': self.tts.available, 'default_voice': self.tts.default_voice_id,
             'component': PIPER_ID if not self.tts._runtime_available() else VOIDEK_ID,
             'message': '' if self.tts._runtime_available() else 'Pobierz Piper w zakładce Modele.'},
            {'id': CHATTERBOX_ID, 'name': 'Chatterbox', 'description': 'Dodatek. Klonuje głos z krótkiego nagrania, używa karty graficznej.',
             'voices': [{**voice, 'language': 'pl'} for voice in self.chatterbox.voice_choices],
             'voice_key': 'chatterbox_voice_id', 'default_voice': 'builtin', 'ready': not chatterbox_issue,
             'device_mode': getattr(self.chatterbox, 'device_mode', 'gpu'),
             'performance_mode': getattr(self.chatterbox, 'performance_mode', 'quality'),
             'component': chatterbox_component, 'message': chatterbox_issue},
        ]
        asr_options = self.profiles.asr_options()
        return {**self.profiles.data, 'engines_moved': moved_engines(self.profiles.data), 'voices': voices, 'engines': engines, 'ocr_engine': self.pipeline.default_ocr_provider_id, 'asr_options': asr_options,
                'asr_components': [] if legacy_asr_requested() else
                    [ASR_RUNTIME_ID, ASR_ENGINE_MODELS[asr_options['asr_engine']]],
                'paths': {'config': str(config.CONFIG_DIR), 'data': str(config.DATA_DIR), 'cache': str(config.CACHE_DIR), 'state': str(config.STATE_DIR)}}

    def refresh_components(self, *, check_chatterbox=False):
        if self.components_refreshing or self.component_job: return
        self.components_refreshing = True
        def refresh():
            asr_ready, asr_problem = asr_runtime_status()
            native = native_runtimes()
            tesseract = tesseract_runtime(self.ocr.executable)
            runtime = {'capture.portal-pipewire': self.capture.capabilities().available,
                       'audio.qt-pcm': self.audio.available,
                       'ocr.english-local': tesseract and self.ocr.language_available('en'),
                       'ocr.polish-local': tesseract and self.ocr.language_available('pl'),
                       'ocr.spanish-local': tesseract and self.ocr.language_available('es'),
                       'ocr.rapidocr-local': native['rapidocr'] and self.rapid.available,
                       'translation.opus-en-pl': native['translation'] and self.argos.available,
                       ARGOS_SPANISH_COMPONENT_ID: native['translation'] and self.argos.spanish_model_available,
                       'tts.voidek': True,
                       PIPER_ID: True, CHATTERBOX_COMPONENT: True, VOICE_TRAINING_ID: True,
                       ASR_RUNTIME_ID: asr_ready, ASR_MODEL_ID: True, ASR_PARAKEET_ID: True,
                       ASR_VOICE_MODEL_ID: True}
            problems = {ASR_RUNTIME_ID: asr_problem}
            rows = describe_asr_rows([self.manager.verified_status(c.component_id, runtime.get(c.component_id, False),
                                                                   runtime_problem=problems.get(c.component_id, ''))
                                      for c in self.manager.list_components()], asr_ready)
            return describe_addons(rows) + retired_row(retired_data(config.DATA_DIR))
        self.async_job(None, refresh, 'component_status')
        if check_chatterbox and not self.chatterbox_refreshing:
            self.chatterbox_refreshing = True
            self.async_job(None, self.chatterbox.refresh_status, 'chatterbox_status')

    def describe_chatterbox(self):
        for row in self.component_list:
            if row['component_id'] == CHATTERBOX_COMPONENT and row.get('installed') and (issue := self.chatterbox.component_issue[1]):
                row.update(state='unsupported', message=issue)

    def previous_voice_ready(self, engine, values):
        installed = {row['component_id'] for row in self.component_list if row.get('installed')}
        if engine == CHATTERBOX_ID:
            return CHATTERBOX_COMPONENT in installed
        voice = next((v for v in self.tts.voices if v.voice_id == (values.get('voice_id') or self.tts.default_voice_id)), None)
        return PIPER_ID in installed and voice is not None and (voice.custom or voice.component_id in installed)

    def restore_engines(self):
        if self.pipeline.active or self.quick.busy or self.asr_panel.busy:
            return
        restored = restore(self.profiles.data, self.quick.options, self.previous_voice_ready)
        if restored:
            profiles, quick = restored
            if quick != self.quick.options:
                self.quick.save(quick)
            self.profiles.commit(profiles)
            self.emit('profiles', self.view())

    def apply_ocr(self):
        options = self.profiles.selected()['ocr']
        mode = options.get('mode', 'automatic')
        if mode not in ('automatic', 'classic'): raise ValueError('Unknown OCR mode')
        self.ocr.set_settings_mode(mode)

    def stop(self):
        self.cancel_voice_preview()
        self.preview_generation += 1
        self.preview_future = None
        self.capture.reading = False
        self.preview_pending = False
        self.pipeline.stop()
        self.chatterbox.cancel()
        self.verse.cancel()
        self.capture.stop()
        self.audio.stop()
        self.region_confirmed = False
        self.region_required = False

    def cancel_voice_preview(self):
        self.voice_generation += 1
        if self.voice_job_generation is not None:
            self.voice_job = False
            self.voice_job_generation = None
            provider, self.voice_preview_provider = self.voice_preview_provider, None
            if provider is not None:
                provider.cancel()
            self.audio.stop()

    def preview_voice(self, request_id, params):
        if self.pipeline.active or self.quick.busy or self.asr_panel.busy or self.component_job or self.voice_job:
            raise RuntimeError('Zatrzymaj bieżące czytanie, żeby posłuchać głosu.')
        mode = params.get('mode', 'ocr')
        settings = self.profiles.settings()
        if mode == 'ocr':
            options = settings.to_dict()
        elif mode == 'quick':
            options = validate_options({**self.quick.options, **(params.get('options') or {})})
        elif mode == 'asr':
            options = validate_options({**self.profiles.asr_options(), **(params.get('options') or {})})
        else:
            raise ValueError('Nieznany tryb odsłuchu.')
        provider, voice = self.ocr_tts.speech_selection(options)
        self.ocr_tts.require_voice(provider, voice)
        arguments = {'language': 'pl', 'voice_id': voice, 'speech_rate': options['speech_rate']}
        if provider is self.tts:
            arguments.update((key, options[key]) for key in ('noise_scale', 'noise_w_scale')
                             if options.get(key) is not None)
        if getattr(provider, 'supports_request_epochs', False) is True:
            arguments['expected_epoch'] = provider.request_epoch()
        self.balance.configure(settings)
        self.voice_job = True
        self.voice_preview_provider = provider
        self.voice_job_generation = self.voice_generation
        text = params.get('text') or 'Wieczorem wróciliśmy do domu nad rzeką.'

        def render():
            pcm = provider.synthesize(text, **arguments)
            if mode == 'ocr' and provider is self.tts and settings.normalize_narrator:
                pcm = normalize_speech(pcm)
            return pcm, options['volume']

        self.async_job(request_id, render, 'voice', self.voice_generation)

    def handle(self, request):
        request_id = request.get('id')
        try:
            method, p = request['method'], request.get('params', {})
            if (getattr(self, 'asr_panel', None) is not None and self.asr_panel.busy
                    and method in ('start','change_source','read','stop','pause','preview','quick_read','quick_settings',
                                   'voice_preview','voice_import','voice_remove','component',
                                   'profile_create','profile_select','profile_delete','profile_rename',
                                   'settings','reset','ocr_options','region')):
                raise RuntimeError('Najpierw zatrzymaj eksperymentalny ASR')
            if self.quick.busy and method in ('start','change_source','read','pause','stop','preview','region','profile_create','profile_select','profile_delete'):
                raise RuntimeError('Najpierw zatrzymaj Szybki odczyt. Sesja przechwytywania pozostaje bez zmian.')
            result = True
            if method == 'status':
                result = {'profiles': self.view(), 'components': self.component_list, 'session': self.session(), 'quick_read': self.quick.snapshot(), 'asr': self.asr_panel.snapshot()}
            elif method == 'asr_sources':
                self.async_job(request_id, list_applications); return
            elif method == 'asr_start':
                if self.pipeline.active or self.quick.busy or self.component_job or self.voice_job:
                    raise RuntimeError('Przed rozpoczęciem zakończ inne czytanie lub instalację komponentu.')
                options = self.profiles.asr_options()
                result = self.asr_panel.start(p['selection'], p.get('preset', options['preset']),
                                              p.get('tts_enabled', options['tts_enabled']), options)
                self.balance.configure(self.profiles.settings())
            elif method == 'asr_stop': result = self.asr_panel.stop()
            elif method == 'asr_tts':
                result = self.asr_panel.set_tts(p['enabled'])
                self.profiles.update_asr({'tts_enabled': p['enabled']})
            elif method == 'asr_settings':
                if self.asr_panel.busy or self.voice_job:
                    raise RuntimeError('Zatrzymaj czytanie przed zmianą ustawień.')
                self.ocr_tts.provider_for(p['values'].get('tts_provider_id', ''))
                result = self.profiles.update_asr(p['values'])
            elif method == 'quick_settings': result = self.quick.save(p['values'])
            elif method == 'audio_targets':
                self.async_job(request_id, list_targets); return
            elif method == 'quick_read':
                if self.voice_job: raise RuntimeError('Poczekaj na zakończenie odsłuchu lub importu głosu.')
                result = self.quick.start(p.get('text'), p.get('options', {}), live_reading=self.capture.reading, component_job=bool(self.component_job))
                self.balance.configure(self.profiles.settings())
            elif method == 'quick_stop': result = self.quick.stop()
            elif method == 'profile_create':
                self.stop(); result = self.profiles.create(p['name']); self.apply_ocr()
            elif method == 'profile_select':
                self.stop(); self.profiles.select(p['id']); self.apply_ocr()
            elif method == 'profile_rename':
                self.profiles.rename(p['name'])
            elif method == 'profile_delete':
                if len(self.profiles.data['profiles']) <= 1: raise ValueError('Zachowaj przynajmniej jeden profil')
                self.stop()
                key = self.profiles.selected()['id']
                self.profiles.delete()
                CaptureGrantRepository().save_token(key, '')
                self.apply_ocr()
            elif method == 'settings':
                if getattr(self, 'voice_job', False): raise RuntimeError('Najpierw zakończ import lub zatrzymaj odsłuch')
                if self.pipeline.active:
                    values = p['values']
                    if (self.capture.reading or not self.region_confirmed or self.quick.busy
                            or set(p) != {'values'} or not {'tts_provider_id'} <= set(values) <= {'tts_provider_id', 'verse_voice_id'}
                            or values['tts_provider_id'] not in ('', VERSE_ID)
                            or self.ocr_tts.active not in (self.tts, self.verse)):
                        raise RuntimeError('Wstrzymaj czytanie, aby zmienić silnik, lub zakończ sesję.')
                    self.pipeline.switch_voice(self.profiles, values)
                    self.writer.send({'id': request_id, 'result': True})
                    self.emit('profiles', self.view())
                    return
                mode = p.get('ocr_mode', self.profiles.selected()['ocr'].get('mode', 'automatic'))
                if mode not in ('automatic', 'classic'): raise ValueError('Unknown OCR mode')
                values = p['values']
                if values.get('tts_provider_id', '') not in ('', PiperPolishTtsProvider.provider_id, CHATTERBOX_ID, VERSE_ID):
                    raise ValueError('Nieznany silnik mowy')
                self.profiles.update(values, ocr_mode=mode)
                if getattr(self, 'ocr_tts', None) is not None:
                    self.ocr_tts.cancel()
                    if self.ocr_tts.active is not self.verse and self.profiles.settings().tts_provider_id != VERSE_ID:
                        self.verse.release()
                self.apply_ocr()
            elif method == 'ocr_options':
                if self.pipeline.active: raise RuntimeError('Zatrzymaj sesję przed zmianą OCR')
                mode = p['mode']
                if mode not in ('automatic','classic'): raise ValueError('Unknown OCR mode')
                self.profiles.update({}, ocr_mode=mode); self.apply_ocr()
            elif method == 'reset':
                if getattr(self, 'voice_job', False): raise RuntimeError('Najpierw zakończ import lub zatrzymaj odsłuch')
                if self.pipeline.active: raise RuntimeError('Zatrzymaj sesję przed resetem')
                self.profiles.reset(p['section']); self.apply_ocr()
            elif method in ('start', 'change_source'):
                if getattr(self, 'voice_job', False): raise RuntimeError('Najpierw zakończ import lub zatrzymaj odsłuch')
                if self.quick.busy: raise RuntimeError('Najpierw zatrzymaj Szybki odczyt')
                if self.component_job: raise RuntimeError('Zaczekaj na zakończenie operacji komponentu')
                self.stop()
                self.region_required = True
                if method == 'change_source': CaptureGrantRepository().save_token(self.profiles.selected()['id'], '')
                if self.experiments.translation == 'quickmt' and not self.translator.available:
                    raise RuntimeError(self.translator.status_message)
                settings = self.experiments.session_settings(self.profiles.settings(), self.translator.provider_id)
                self.pipeline.start(settings)
                self.preview_pending = True
            elif method == 'read':
                if self.quick.busy: raise RuntimeError('Najpierw zatrzymaj Szybki odczyt')
                if not self.pipeline.active or self.capture.frame is None: raise RuntimeError('Najpierw wybierz źródło i zaczekaj na klatkę')
                if not self.region_confirmed: raise RuntimeError('Najpierw potwierdź obszar napisów w podglądzie')
                audio_settings = self.profiles.settings()
                self.balance.configure(audio_settings)
                self.audio.normalize = audio_settings.normalize_narrator and audio_settings.tts_provider_id not in (CHATTERBOX_ID, VERSE_ID)
                self.pipeline.prepare_translation()
                self.pipeline.resume_processing()
                self.capture.reading = True
            elif method == 'pause':
                self.voice_generation += 1
                self.capture.reading = False
                self.pipeline.pause_processing()
            elif method == 'stop': self.stop()
            elif method == 'preview':
                self.capture.reading = False
                self.pipeline.pause_processing()
                self.preview_generation += 1
                self.preview_future = None
                self.preview_pending = True
            elif method == 'region':
                rect = NormalizedRect(**p['rect'])
                self.capture.reading = False
                self.pipeline.pause_processing()
                self.preview_generation += 1
                self.preview_future = None
                self.profiles.update({'subtitle_region': rect.to_dict()})
                self.pipeline.forget_subtitle()
                self.pipeline.region_watch.reset()
                self.region_confirmed = True
                self.region_required = False
                if self.pipeline.active:
                    # Region is immutable in settings; replace atomically without restarting portal/models.
                    with self.pipeline._lock:
                        self.pipeline._settings = replace(self.pipeline._settings, subtitle_region=rect, subtitle_region_source='saved')
                        self.pipeline._stabilizer.reset()
                        self.pipeline._presence.reset()
                self.preview_pending = False
            elif method == 'components_refresh': self.refresh_components(check_chatterbox=True)
            elif method == 'component_cancel': self.manager.cancelled.set()
            elif method == 'component':
                if self.quick.busy or self.voice_job or self.components_refreshing: raise RuntimeError('Poczekaj na zakończenie odczytu, importu lub sprawdzania komponentów')
                if self.component_job: raise RuntimeError('Inna operacja komponentu jest w toku')
                if self.pipeline.active: raise RuntimeError('Zatrzymaj lektora przed zmianą komponentów')
                if self.verse_voice.busy: raise RuntimeError('Najpierw zakończ lub przerwij tworzenie głosu VerseTTS')
                component, action = p['component'], p['action']
                if component == CHATTERBOX_COMPONENT:
                    self.chatterbox.cancel()
                elif component in (PIPER_ID, 'tts.voidek'):
                    self.tts.cancel()
                self.component_job = component
                self.component_action = action
                self.manager.cancelled.clear()
                self.emit('session', self.session())
                def work():
                    if component == RETIRED_ID:
                        if action != 'remove':
                            raise ValueError('Nieznana operacja komponentu')
                        remove_retired(config.DATA_DIR)
                        return True
                    if action in ('install','repair'):
                        bundled = config.BUNDLED_NARRATOR_COMPONENTS_DIR
                        definition = self.manager._definition(component)
                        if definition.pinned_files:
                            self.manager.install_local(component, {item.target_relative_path: bundled / component / item.target_relative_path for item in definition.pinned_files})
                            (self.manager.root / component / '.narratorverse-origin').write_text('bundled\n')
                            return True
                        self.manager.install(component)
                        (self.manager.root / component / '.narratorverse-origin').write_text('downloaded\n')
                        return True
                    if action == 'verify': return self.manager.verify_installed(component)
                    if action == 'remove': return self.manager.remove(component)
                    raise ValueError('Unknown component action')
                self.async_job(request_id, work, 'components'); return
            elif method == 'voice_import':
                if self.pipeline.active or self.component_job or self.quick.busy or self.voice_job: raise RuntimeError('Zatrzymaj lektora, Szybki odczyt i operacje komponentów')
                engine = p.get('engine', '')
                importer_options = {}
                if engine == CHATTERBOX_ID:
                    if p.get('rights_confirmed') is not True:
                        raise ValueError('Potwierdź, że masz prawo wykorzystać nagranie do utworzenia głosu.')
                    importer_options['name'] = validate_voice_name(p.get('name'))
                    importer = filechooser.import_chatterbox_from_chooser
                else:
                    importer = filechooser.import_from_chooser
                provider = self.ocr_tts.provider_for(engine)
                self.voice_job = True
                self.voice_cancelled.clear()
                self.async_job(request_id, lambda: importer(provider, self.voice_cancelled, **importer_options), 'voices')
                return
            elif method == 'voice_remove':
                if self.pipeline.active or self.component_job or self.quick.busy or self.voice_job: raise RuntimeError('Zatrzymaj lektora, Szybki odczyt i operacje komponentów')
                provider = self.ocr_tts.provider_for(p.get('engine', ''))
                self.voice_job = True
                self.async_job(request_id, lambda: provider.remove_custom_voice(p['id']) and p['id'],
                               'verse_removed' if provider is self.verse else 'voices'); return
            elif method == 'verse_voice_start':
                if self.pipeline.active or self.quick.busy or self.asr_panel.busy or self.component_job or self.components_refreshing or self.voice_job:
                    raise RuntimeError('Zakończ czytanie lub operację komponentu, aby utworzyć głos.')
                if p.get('rights_confirmed') is not True:
                    raise ValueError('Potwierdź, że masz prawo wykorzystać nagranie do utworzenia głosu.')
                result = self.verse_voice.start(validate_voice_name(p.get('name')))
                self.emit('session', self.session())
            elif method == 'verse_voice_learn':
                if self.component_job: raise RuntimeError('Zaczekaj na zakończenie operacji komponentu')
                self.verse_voice.learn()
                self.emit('session', self.session())
            elif method == 'verse_voice_cancel': result = self.verse_voice.cancel()
            elif method == 'verse_voice_discard':
                self.verse_voice.discard()
                self.emit('session', self.session())
            elif method == 'verse_voice_listen':
                if self.pipeline.active or self.quick.busy or self.asr_panel.busy or self.component_job or self.voice_job:
                    raise RuntimeError('Zatrzymaj bieżące czytanie, żeby posłuchać próbki.')
                which = p.get('which')
                self.balance.configure(self.profiles.settings())
                self.voice_job, self.voice_preview_provider = True, None
                self.voice_job_generation = self.voice_generation
                self.async_job(request_id, lambda: (PcmAudio(self.verse_voice.sample(which), 24000, 1), .85), 'voice', self.voice_generation)
                return
            elif method in ('chatterbox_performance', 'chatterbox_device'):
                if self.pipeline.active or self.quick.busy or self.asr_panel.busy or self.component_job or self.voice_job:
                    raise RuntimeError('Zatrzymaj bieżące czytanie przed zmianą trybu Chatterboxa.')
                mode = p.get('mode')
                if method == 'chatterbox_device':
                    choices, current = CHATTERBOX_DEVICE_MODES, self.chatterbox.device_mode
                    apply_mode = self.chatterbox.set_device_mode
                else:
                    choices, current = CHATTERBOX_PERFORMANCE_MODES, self.chatterbox.performance_mode
                    apply_mode = self.chatterbox.set_performance_mode
                if mode not in choices:
                    raise ValueError('Nieznany tryb Chatterboxa.')
                if mode != current:
                    self.profiles.commit({**self.profiles.data, method: mode})
                    self.voice_job = True
                    self.async_job(request_id, lambda: apply_mode(mode), 'voices')
                    self.emit('session', self.session())
                    return
                self.emit('profiles', self.view())
            elif method == 'voice_preview':
                self.preview_voice(request_id, p); return
            elif method == 'voice_preview_stop': self.cancel_voice_preview()
            elif method == 'shutdown':
                self.shutdown(); return
            else: raise ValueError('Unknown method: ' + method)
            self.writer.send({'id': request_id, 'result': result})
            if method.startswith('profile_') or method in ('settings','asr_settings','asr_tts','reset','ocr_options','region'):
                self.emit('profiles', self.view())
        except Exception as error:
            logging.exception('Request failed')
            self.writer.send({'id': request_id, 'error': str(error)})

    def session(self):
        snap = asdict(self.pipeline.snapshot)
        snap['audio_balance'] = self.balance.snapshot()
        state = snap.get('capture_state')
        failed = state in ('error', 'source_lost', 'permission_denied', 'restore_failed', 'unavailable', 'cancelled') or snap.get('status') == 'error'
        if failed: ui_state = 'failed'
        elif not self.pipeline.active: ui_state = 'empty'
        elif not self.capture.frame: ui_state = 'selecting_source' if state in ('permission_required', 'selecting_source') else 'starting'
        elif self.capture.reading: ui_state = 'reading'
        elif not self.region_confirmed: ui_state = 'selecting_region'
        else: ui_state = 'paused'
        return {'snapshot': snap, 'ui_state': ui_state, 'region_confirmed': self.region_confirmed, 'region_cut': self.pipeline.region_watch.side, 'reading': self.capture.reading and not failed, 'active': self.pipeline.active, 'has_frame': self.capture.frame is not None and not failed, 'source': self.profiles.settings().capture_source, 'frames': self.capture.frames_received, 'variant': self.capture.negotiated_variant, 'restarts': self.capture.restarts, 'component_job': self.component_job, 'component_action': getattr(self, 'component_action', ''), 'components_refreshing': self.components_refreshing, 'voice_job': self.voice_job, 'voice_preview_job': self.voice_job_generation is not None, 'verse_voice': self.verse_voice.view()}

    def tick(self):
        found, self.pipeline.language_found = self.pipeline.language_found, None
        if found:
            self.profiles.remember_language(*found)
        if (self.pipeline.snapshot.capture_state in ('source_lost', 'error', 'permission_denied', 'cancelled', 'restore_failed', 'unavailable')
                or self.pipeline.snapshot.status == 'error'):
            if self.capture.reading:
                self.capture.reading = False
                self.pipeline.pause_processing()
            self.region_confirmed = False
        self.balance.tick(self.capture.reading or self.quick.busy or self.asr_panel.busy
                          or self.voice_job_generation is not None)
        self.verse_voice.hold(self.capture.reading or self.quick.busy or self.asr_panel.busy or self.voice_job_generation is not None)
        for event in self.pipeline.drain_events(): self.emit('narrator', asdict(event))
        self.emit('session', self.session())
        self.emit('components', self.component_list)
        if self.preview_pending and self.capture.frame and not self.preview_future:
            self.preview_pending = False
            frame = self.capture.frame
            self.preview_future = True
            self.async_job(None, lambda: encode_region_preview(frame).to_dict(), 'preview', self.preview_generation)

    def watch_usage(self):
        if self.audio_timing_log is not None:
            self.usage_monitor = UsageMonitor(Path(self.audio_timing_log.baseFilename).with_name('usage.jsonl'), self.usage_state)
            self.usage_monitor.start()

    def usage_state(self):
        return 'import' if self.voice_job else 'reading' if self.pipeline.active else 'idle'

    def shutdown(self):
        if self.closed: return
        self.closed = True
        self.timer.stop()
        self.manager.cancelled.set()
        self.voice_cancelled.set()
        self.verse_voice.close()
        self.stop()
        self.balance.close()
        self.asr_panel.shutdown()
        self.quick.shutdown()
        self.pipeline.shutdown()
        self.audio.audio._stop_all()
        for provider in (self.verse_ocr, self.ocr, self.rapid, self.translator, self.tts, self.chatterbox): provider.close()
        self.verse.release()
        if self.argos is not self.translator: self.argos.close()
        self.capture.close()
        self.pool.shutdown(wait=False, cancel_futures=True)
        if self.trace: self.trace.close()
        if getattr(self, 'audio_timing_log', None): self.audio_timing_log.close()
        if self.usage_monitor: self.usage_monitor.stop()
        self.app.quit()

def main():
    # Native libraries printing to fd 1 cannot corrupt the protocol.
    protocol_stream = os.fdopen(os.dup(sys.stdout.fileno()), 'w', buffering=1)
    os.dup2(sys.stderr.fileno(), sys.stdout.fileno())
    sys.stdout = sys.stderr
    logging.basicConfig(stream=sys.stderr, level=logging.INFO, format='%(asctime)s %(levelname)s %(name)s %(message)s')
    for p in (config.CONFIG_DIR, config.STATE_DIR, config.CACHE_DIR, config.DATA_DIR):
        p.mkdir(parents=True, exist_ok=True, mode=0o700)
    app = QGuiApplication(['NarratorVerse-backend'])
    locale.setlocale(locale.LC_NUMERIC, 'C')  # onnxruntime loaded with a decimal comma returns garbage without an error
    app.setApplicationName(config.APP_NAME)
    app.setOrganizationDomain(config.APP_ID)
    app.setDesktopFileName(config.APP_ID)
    backend = Backend(app, Writer(protocol_stream))
    def read():
        try:
            while True:
                line = sys.stdin.buffer.readline(MAX_FRAME + 1)
                if not line: break
                try: backend.request.emit(decode(line))
                except Exception as error: backend.emit('error', {'message': str(error)})
        finally: backend.request.emit({'method': 'shutdown'})
    Thread(target=read, daemon=True, name='narratorverse-ipc').start()
    signal.signal(signal.SIGTERM, lambda *_: backend.request.emit({'method': 'shutdown'}))
    signal.signal(signal.SIGINT, lambda *_: backend.request.emit({'method': 'shutdown'}))
    app.aboutToQuit.connect(backend.shutdown)
    backend.watch_usage()
    backend.emit('ready', {'version': config.APP_VERSION})
    app.exec()

if __name__ == '__main__': main()
