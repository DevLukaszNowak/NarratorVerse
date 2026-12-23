import json
import logging
import time
from datetime import datetime

EVENTS = {
    'session_started', 'session_stopped', 'session_paused', 'session_failed', 'engine_switched',
    'ocr_decision', 'dialogue_entered', 'dialogue_queued', 'dialogue_started', 'dialogue_merged',
    'dialogue_dropped', 'translation_input', 'translation_output', 'translation_bypassed',
    'stage_tts_model_ready', 'stage_tts_queued', 'stage_audio_queued', 'tts_provider_input', 'tts_pcm', 'tts_failed', 'tts_same_crop_repetition',
    'sink_submitted', 'playback_started', 'playback_first_processed_pcm', 'accepted_to_first_pcm',
    'sink_terminal', 'audio_dropped', 'sink_failure', 'playback_submission_failed', 'playback_gap',
}
FIELDS = {
    'session_id', 'generation', 'phrase_id', 'episode_id', 'accepted_text', 'reason', 'decision',
    'first_frame', 'frame_timestamp', 'recognized_at', 'accepted_at', 'ocr_ms', 'stabilization_ms',
    'queue_depth', 'merged_into_id', 'text_queue_wait_ms', 'cached', 'elapsed_ms', 'voice_id',
    'tts_queue_wait_ms', 'speech_rate', 'synthesis_total_ms', 'pcm_duration_ms', 'worker_reused',
    'audio_queue_wait_ms', 'recognized_to_speech_ms', 'accepted_to_speech_ms', 'first_frame_to_speech_ms',
    'accepted_to_first_pcm_ms', 'processed_ms', 'expected_ms', 'gap_count', 'gap_ms', 'cause',
    'model', 'duration_ms', 'worker_pid', 'result', 'qt_processed_frames', 'pcm_bytes_read', 'error_type', 'queue_age_ms',
}
DROPS = {'dialogue_dropped', 'audio_dropped', 'tts_failed', 'tts_same_crop_repetition',
         'playback_submission_failed', 'sink_failure'}


def record_timing(handler, engine, event, data):
    if event not in EVENTS or data.get('origin') == 'auxiliary':
        return
    if event == 'ocr_decision' and not data.get('accepted_text'):
        decision = data.get('decision', '')
        if decision.startswith('candidate_reset_') or (decision == 'rejected_low_confidence' and data.get('ocr_text')):
            event = 'ocr_rejected'
        elif data.get('reason') != 'recent_playback':
            return
    row = {k: v for k, v in data.items() if k in FIELDS}
    row.update(event=event, time=datetime.now().astimezone().isoformat(timespec='milliseconds'),
               monotonic=time.monotonic(), engine='piper' if engine.startswith('piper-') else engine)
    if event == 'ocr_rejected':
        row['candidate'] = data.get('ocr_text', '')[:160]
    if event == 'tts_provider_input':
        row['speech'] = data.get('text')
    if event == 'translation_output':
        row['translation'] = data.get('text')
    if event == 'playback_started':
        row['late'] = data['first_frame_to_speech_ms'] > 2000
    if event in DROPS or (event == 'ocr_decision' and not data.get('accepted_text')):
        row['outcome'] = 'skipped'
    if event == 'sink_terminal':
        row['outcome'] = 'completed' if data['result'] == 'completed' else 'interrupted'

    def write(entry):
        handler.handle(logging.LogRecord('ocr.audio', logging.INFO, '', 0, json.dumps(entry, ensure_ascii=False), (), None))

    write(row)
    for phrase in data.get('pending_dialogue_ids', ()):
        write(dict(row, event='dialogue_dropped', reason=event, phrase_id=phrase, outcome='skipped'))
    if data.get('active_phrase_id'):
        write(dict(row, event='work_cancelled', reason=event, phrase_id=data['active_phrase_id'], outcome='interrupted'))
