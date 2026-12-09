"""Standalone lifecycle controls; inference and recognition remain upstream."""
from dataclasses import replace
from game_optimization_linux.services.narrator_pipeline import NarratorPipeline
from .tts_router import OcrTtsProvider


class StandalonePipeline(NarratorPipeline):
    def start(self, settings):
        if settings.subtitle_language_mode.source_language == 'es':
            missing = self.missing_requirements(settings)
            if 'ocr' in missing and self.ocr_provider_for(settings.ocr_provider_id) is self.ocr_provider_for(''):
                raise RuntimeError('Zainstaluj w Modelach Tesseract hiszpański albo wybierz RapidOCR.')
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
        return super().start(settings)

    def pause_processing(self):
        """Discard pending work without closing the user's portal session."""
        with self._lock:
            cancel_tts = (
                self.tts.provider_id != 'pocket' or 'tts' in self._stage_kinds.values()
            )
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
            self._pending_frame_visual_decision = ''
            self._first_visible_frame_timestamp = None
            self._last_sampled_at = None
            self._roi_diagnostic = None
            self._roi_diagnostic_logged = False
            self._stabilizer.reset()
            self._text_gate.interrupt_observation()
            self._cancel_provider_work(cancel_tts=cancel_tts)
        self.audio.stop()
