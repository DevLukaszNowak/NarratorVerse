"""Standalone lifecycle controls; inference and recognition remain upstream."""
from dataclasses import replace
from game_optimization_linux.models.narrator import NarratorSubtitleLanguageMode
from game_optimization_linux.services.narrator_pipeline import NarratorPipeline, PhraseDeduplicator, SubtitleTextGate
from game_optimization_linux.services.narrator_ocr import TesseractOcrProvider
from .language_watch import LanguageWatch, PolishWatch
from .region_watch import NEEDED_LINES, RegionWatch
from .tts_router import OcrTtsProvider
from .verse_ocr.following import FollowingSubtitles

SUBTITLE_MEMORY_SECONDS = 3.0


class StandalonePipeline(FollowingSubtitles, NarratorPipeline):
    _paused_at = None

    def __init__(self, *args, **options):
        super().__init__(*args, **options)
        self.region_watch = RegionWatch()
        self._language_watch = self._ocr_frame = self.language_found = None

    def submit_frame(self, frame):
        super().submit_frame(frame)
        with self._lock:
            settings, busy = self._settings, self._request_active
            if settings is None or busy or frame.session_id != self._session_id:
                return
            text = self._text_gate.canonical_text if self._tracker is None else self._tracker.text
        self.region_watch.observe(frame, settings.subtitle_region, text, self._clock())

    def start(self, settings):
        if settings.subtitle_language_mode.source_language == 'es' and not settings.subtitle_language_auto:
            missing = self.missing_requirements(settings)
            if 'ocr' in missing and isinstance(self.ocr_provider_for(settings.ocr_provider_id), TesseractOcrProvider):
                raise RuntimeError('Zainstaluj w Modelach Tesseract hiszpański albo wybierz VerseOCR.')
            if 'translation' in missing:
                raise RuntimeError('Do hiszpańskiego zainstaluj w Modelach tłumaczenia ES→EN i EN→PL.')
        if isinstance(self.tts, OcrTtsProvider):
            provider, voice = self.tts.speech_selection(settings)
            if provider is not self.tts.piper:
                self.tts.require_voice(provider, voice)
                settings = replace(settings, voice_id=voice,
                                   noise_scale=None, noise_w_scale=None,
                                   normalize_narrator=False)
            self.tts.select(provider.provider_id)
        self.region_watch.reset()
        self._language_watch = self.language_found = None
        if settings.subtitle_language_auto:
            languages = self._usable_languages(settings)
            if languages and settings.subtitle_language_mode.source_language not in languages:
                settings = replace(settings, subtitle_language_mode=languages[next(iter(languages))])
            self._language_watch = LanguageWatch(settings.subtitle_language_mode.source_language, languages)
        return super().start(settings)

    def _usable_languages(self, settings):
        return {mode.source_language: mode for mode in NarratorSubtitleLanguageMode
                if not {'ocr', 'translation'} & set(self.missing_requirements(replace(settings, subtitle_language_mode=mode)))}

    def _start_ocr(self, frame, **details):
        if self._tracker is not None:
            self._follow(frame)
            return
        self._ocr_frame = frame
        super()._start_ocr(frame, **details)

    def _ocr_finished(self, future, *, generation, request_id, mask=None, **details):
        with self._lock:
            current = (self._language_watch is not None and self._settings is not None and future is self._ocr_future
                       and generation == self._generation and request_id == self._request_id)
            if current and not future.cancelled() and future.exception() is None:
                language = self._language_watch.heard(future.result().text)
                if language:
                    self._ocr_future = None
                    self._change_language(self._language_watch.available[language])
                    self._start_ocr(self._ocr_frame, stabilization_ms=details['stabilization_ms'], visual_decision='language_changed', mask=mask)
                    return
        super()._ocr_finished(future, generation=generation, request_id=request_id, mask=mask, **details)

    def _heard(self, text):
        language = self._language_watch.heard(text) if self._language_watch is not None else ''
        if language:
            self._change_language(self._language_watch.available[language])

    def _enter_dialogue(self, phrase, timing, request_id, *, episode_text, appended_line):
        mode = self._settings.subtitle_language_mode
        if mode is not NarratorSubtitleLanguageMode.POLISH and self._polish_watch.heard(episode_text):
            mode = NarratorSubtitleLanguageMode.POLISH
            self._drop_early()
        super()._enter_dialogue(phrase, replace(timing, language_mode=mode), request_id, episode_text=episode_text, appended_line=appended_line)

    def _change_language(self, mode):
        self._drop_early()
        self._settings = replace(self._settings, subtitle_language_mode=mode)
        self.language_found = self._settings.game_key, mode.value
        self._reset_reading()
        self._last_reading = None
        self._first_visible_frame_timestamp = None
        self._trace('language_switched', language=mode.source_language)
        self.prepare_translation()

    def _reset_reading(self):
        language = self._settings.subtitle_language_mode.source_language
        self._text_gate = SubtitleTextGate(min_confidence=self._settings.ocr_min_confidence, source_language=language)
        self._deduplicator = PhraseDeduplicator(exact_cooldown=self._exact_cooldown, source_language=language)
        self._last_single_word_playback = None

    def _prepare_session(self, settings):
        super()._prepare_session(settings)
        self._choose_tracker()
        self._steps = 0
        self._polish_watch = PolishWatch()
        self.region_watch.sides = tuple(NEEDED_LINES) if self._tracker is None else ('above', 'below')

    def switch_voice(self, profiles, values):
        settings = replace(profiles.settings(), **values)
        provider, voice = self.tts.speech_selection(settings)
        self.tts.require_voice(provider, voice)
        is_piper = provider is self.tts.piper
        with self._lock:
            updated = replace(self._settings, tts_provider_id=provider.provider_id, voice_id=voice,
                              noise_scale=settings.noise_scale if is_piper else None,
                              noise_w_scale=settings.noise_w_scale if is_piper else None,
                              normalize_narrator=is_piper and settings.normalize_narrator)
            profiles.update(values)
            self.tts.select(provider.provider_id)
            self._settings = updated
            self._reset_reading()
            self._trace('engine_switched', voice_id=voice)
            self._prepare_voice(updated)

    def resume_processing(self):
        """After a longer break the same words on screen are a new line."""
        with self._lock:
            if self._paused_at is not None and self._clock() - self._paused_at > SUBTITLE_MEMORY_SECONDS:
                self.forget_subtitle()
            self._paused_at = None

    def forget_subtitle(self):
        with self._lock:
            self._text_gate.end_episode()
            self._deduplicator.end_episode()
            self._choose_tracker()
            self._steps = 0
            self._polish_watch = PolishWatch()

    def pause_processing(self):
        """Discard pending work without closing the user's portal session."""
        with self._lock:
            self._pause_tracker()
            self._paused_at = self._clock()
            keep = []
            if 'translation' not in self._stage_kinds.values():
                keep.append(self.translator)
            if self._ocr_future is None:
                keep.append(self.ocr)
            self._trace('session_paused',
                        active_phrase_id=self._work_id if self._narration_busy else None,
                        pending_dialogue_ids=[item[2] for item in self._narration_queue])
            self._adaptive_rate.reset()
            self._narration_queue.clear()
            self._narration_busy = False
            self._text_frame_digests.clear()
            self._empty_ocr_since = None
            self._empty_ocr_digest = None
            self._snapshot = replace(
                self._snapshot,
                effective_speech_rate=self._settings.speech_rate if self._settings else 1.0,
            )
            self._request_id = max(self._request_id, self._work_id) + 1
            self._work_id = self._request_id
            self._audio_request_floor = self._request_id
            self._latest_audio_request_id = 0
            self._last_submitted_episode = None
            self._recent_playback.clear()
            ocr = self._ocr_future
            self._ocr_future = None
            if ocr is not None: ocr.cancel()
            for future in tuple(self._stage_futures): future.cancel()
            self._stage_futures.clear()
            self._stage_kinds.clear()
            self._request_active = False
            self._pending_frame = None
            self._pending_frame_stabilization_ms = 0.0
            self._first_visible_frame_timestamp = None
            self._last_sampled_at = None
            self._roi_diagnostic = None
            self._roi_diagnostic_logged = False
            self._stabilizer.reset()
            self._presence.reset()
            self._last_reading = None
            self._text_gate.interrupt_observation()
            self._cancel_provider_work(keep=tuple(keep))
        self.audio.stop()
