"""Reads subtitles by following every line on the screen from its first to its last frame."""
from dataclasses import replace

from game_optimization_linux.models.narrator import NarratorSessionStatus, NormalizedRect
from game_optimization_linux.services.narrator_pipeline import _AcceptedSubtitleTiming, _is_latin_letter, crop_frame
from game_optimization_linux.services.narrator_repetitions import shorten_repetitions

from .provider import VerseOcrProvider
from .tracker import SubtitleTracker

MARGIN = .15
WAITING = frozenset((NarratorSessionStatus.STARTING, NarratorSessionStatus.OCR, NarratorSessionStatus.TRANSLATING))


def joined(text, rest):
    """A continuation repeats the last word when it was still being typed."""
    start, _, last = text.rpartition(' ')
    first = rest.partition(' ')[0]
    return f'{start} {rest}'.strip() if len(first) > len(last) and first.casefold().startswith(last.casefold()) else f'{text} {rest}'


class FollowingSubtitles:
    _tracker = None
    _shown_id = 0
    _utterance = ''
    _early = None
    _steps = 0

    def _choose_tracker(self):
        self._tracker = SubtitleTracker() if isinstance(self.ocr, VerseOcrProvider) else None
        self._drop_early()

    def _pause_tracker(self):
        """Lines that were cut off before they could be heard are new again after the break."""
        self._drop_early()
        if self._tracker is not None:
            unheard = (self._narration_busy or self._narration_queue or self._tts_queue_depth() or self._audio_queue_depth()
                       or self._snapshot.audio_status in ('waiting', 'speaking'))
            renewed = self._tracker.renewed()
            self._tracker = SubtitleTracker() if unheard else renewed

    def _crop(self, frame, region):
        return super()._crop(frame, region) if self._tracker is None or not self._steps else crop_frame(frame, self._wider(region))

    def _wider(self, region):
        margin = MARGIN * self._steps
        left = max(0., region.x - margin)
        return NormalizedRect(left, region.y, min(1., region.x + region.width + margin) - left, region.height)

    def _widen(self, width):
        """A line runs past the picture, so the next one shows more of the screen."""
        region = self._settings.subtitle_region
        before = self._wider(region)
        self._steps += 1
        self._pending_frame = None
        self._tracker.shift((before.x - self._wider(region).x) / before.width * width)

    def _span(self, width):
        """The part of the picture inside the region, and which of its sides hide the rest of the screen."""
        region = self._settings.subtitle_region
        wider, right = self._wider(region), region.x + region.width
        return ((region.x - wider.x) / wider.width * width, (right - wider.x) / wider.width * width,
                wider.x > .001, wider.x + wider.width < .999)

    def _observed_frame(self, frame, settings):
        return super()._observed_frame(frame, settings) if self._tracker is None else (frame, 'followed', None)

    def _frame_for_ocr(self, frame, settings):
        return super()._frame_for_ocr(frame, settings) if self._tracker is None else (frame, 'followed', None)

    def _too_soon(self, frame, settings):
        return super()._too_soon(frame, settings) and not (self._tracker is not None and self._tracker.confirming)

    def _capture_rate(self, settings):
        return settings.capture_sampling_hz * (1 if self._tracker is None else 2)

    def _translate(self, phrase, language):
        early, self._early = self._early, None
        if early is None:
            return super()._translate(phrase, language)
        key, future = early
        failed = future.cancelled() or future.done() and future.exception() is not None
        if key == self._translation_key(phrase, language) and not failed:
            return future
        future.cancel()
        return super()._translate(phrase, language)

    def _translation_key(self, text, language):
        settings = self._settings
        return (text, self._generation, language, settings.translation_profile_id,
                self.translator.provider_id)

    def _cancel_provider_work(self, **kept):
        self._drop_early()
        super()._cancel_provider_work(**kept)

    def _drop_early(self):
        early, self._early = self._early, None
        if early is not None:
            early[1].cancel()

    def _translate_early(self, text):
        """The translation starts while the next frame is still confirming the words."""
        settings = self._settings
        language = settings.subtitle_language_mode.source_language
        text = shorten_repetitions(text) if settings.shorten_repetitions else text
        if (not text or language == 'pl' or self._polish_watch.expects(text) or self._narration_busy or self._bypass_translation_cache
                or self._early is not None and (self._early[0][0] == text or not self._early[1].done())
                or self.cache.get(text, provider_id=self.translator.provider_id, profile_id=settings.translation_profile_id,
                                  source_language=language) is not None):
            return
        self._early = self._translation_key(text, language), super()._translate(text, language)

    def _follow(self, frame):
        self._request_id += 1
        self._request_active = True
        generation, request_id = self._generation, self._request_id
        self._snapshot = replace(self._snapshot, ocr_status='processing', ocr_execution_count=self._snapshot.ocr_execution_count + 1,
                                 ocr_roi_width=frame.width, ocr_roi_height=frame.height)
        self._ocr_future = future = self._executor.submit(self.ocr.follow, self._tracker, frame, self._span(frame.width))
        future.add_done_callback(lambda done: self._followed(done, generation, request_id, frame))

    def _followed(self, future, generation, request_id, frame):
        with self._lock:
            if self._settings is None or generation != self._generation or request_id != self._request_id or future is not self._ocr_future:
                return
            self._ocr_future = None
            try:
                glance = future.result()
            except Exception as error:
                self._recoverable_error(f'OCR failed: {error}')
            else:
                if glance.cut:
                    self._widen(frame.width)
                self._snapshot = replace(self._snapshot, ocr_status='ready', ocr_ms=glance.elapsed_ms, ocr_backend=self.ocr.provider_id)
                self._tracker.unclaimed = False
                if glance.phrase is not None:
                    self._enter_phrase(glance, request_id, frame)
                else:
                    self._translate_early(glance.guess)
                    if self._snapshot.status in WAITING and not self._narration_busy:
                        self._emit(NarratorSessionStatus.LISTENING)
            self._finish_ocr_request()

    def _enter_phrase(self, glance, request_id, frame):
        phrase, now = glance.phrase, self._clock()
        text, previous = phrase.text, self._shown_id
        if phrase.continuation:
            self._utterance = joined(self._utterance, text)
        else:
            self._shown_id += 1
            self._utterance = text
        reason = 'progressive_suffix' if phrase.continuation else 'new_episode_consensus'
        self._trace('ocr_decision', phrase_id=request_id, frame_timestamp=frame.timestamp_monotonic, recognized_at=now,
                    raw_text='\n'.join(phrase.lines), confidence=phrase.confidence, visual_decision='followed',
                    accepted_text=text, decision='accepted', reason=reason, previous_episode_id=previous, episode_id=self._shown_id)
        self._snapshot = replace(self._snapshot, last_detected_text=text, last_accepted_ocr_text=text, last_raw_ocr_text=text,
                                 last_filtered_ocr_text=text, last_normalized_ocr_text=text, last_ocr_rejection_reason='',
                                 ocr_confidence=phrase.confidence, last_detected_at_monotonic=now,
                                 total_capture_to_text_ms=max(0., (now - frame.timestamp_monotonic) * 1000))
        dropped = ('no_latin_text' if not any(map(_is_latin_letter, text))
                   else '' if self.full_narration_available(self._settings) else 'tts_unavailable')
        if dropped:
            self._trace('dialogue_dropped', phrase_id=request_id, reason=dropped, episode_id=self._shown_id)
            self._emit(NarratorSessionStatus.LISTENING, detected_text=text)
            return
        self._heard(text)
        several = len(phrase.lines) > 1
        timing = _AcceptedSubtitleTiming(
            first_visible_frame_timestamp=phrase.first, frame_timestamp=frame.timestamp_monotonic, accepted_at=now,
            frame_acquisition_ms=self._snapshot.frame_acquisition_ms or 0., roi_preparation_ms=self._snapshot.capture_ms or 0.,
            ocr_preprocessing_ms=0., ocr_ms=glance.elapsed_ms, stabilization_dedup_ms=0., recognized_at=now,
            episode_id=self._shown_id, is_continuation=phrase.continuation, has_line_breaks=several,
            speech_layout='\n'.join(phrase.lines) if several else '', previous_episode_id=previous)
        self._enter_dialogue(text, timing, request_id, episode_text=self._utterance, appended_line=several)
