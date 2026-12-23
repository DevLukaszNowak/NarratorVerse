"""Named profiles with stable identities, not window titles or process IDs."""
import json
from copy import deepcopy
from dataclasses import replace
from uuid import uuid4
from game_optimization_linux.config import CONFIG_DIR
from game_optimization_linux.models.narrator import CAPTURE_DEFAULT_HZ, NarratorGameSettings
from game_optimization_linux.services.narrator_persistence import _atomic_json_write
from .audio_balance import validate_target
from .asr_segments import PRESETS
from .asr_voices import voice_options
from .asr_process import asr_engine, asr_source_language
from .migration import ENGINES_VERSION
from .verse_tts import VERSE_ID


ASR_VOICE_FIELDS = ('tts_provider_id', 'voice_id', 'chatterbox_voice_id', 'verse_voice_id',
                    'speech_rate', 'adaptive_speech_rate', 'adaptive_max_boost', 'shorten_repetitions', 'volume',
                    'noise_scale', 'noise_w_scale', 'translation_profile_id')


def asr_options(game_key, values):
    settings = NarratorGameSettings.from_dict(
        {'adaptive_speech_rate': False, **values, 'game_key': game_key}, expected_game_key=game_key)
    preset = values.get('preset', 'quick')
    enabled = values.get('tts_enabled', True)
    if preset not in PRESETS or type(enabled) is not bool:
        raise ValueError('Sprawdź ustawienia rozpoznawania i czytania.')
    return {key: getattr(settings, key) for key in ASR_VOICE_FIELDS} | {
        'preset': preset, 'tts_enabled': enabled,
        'source_language': asr_source_language(values.get('source_language', 'en')),
        'asr_engine': asr_engine(values.get('asr_engine', 'whisper')),
        'dual_voice': voice_options(values.get('dual_voice', {}))}

class Profiles:
    def __init__(self, path=CONFIG_DIR / 'profiles.json'):
        self.path = path
        if path.exists():
            self.data = json.loads(path.read_text())
            if self.data.get('version') != 1:
                raise ValueError('Unsupported profile schema')
            migrated = False
            if self.data.get('sampling_default') != CAPTURE_DEFAULT_HZ:
                for profile in self.data.get('profiles', []):
                    if profile.get('settings', {}).get('capture_sampling_hz') == 6.0:
                        profile['settings']['capture_sampling_hz'] = CAPTURE_DEFAULT_HZ
                self.data['sampling_default'] = CAPTURE_DEFAULT_HZ
                migrated = True
            if self.data.get('chatterbox_device', 'gpu') != 'gpu':
                self.data['chatterbox_device'] = 'gpu'
                migrated = True
            if self.data.get('chatterbox_performance') == 'economy':
                self.data['chatterbox_performance'] = 'economy-fast'
                migrated = True
            for profile in self.data.get('profiles', []):
                settings = profile.get('settings', {})
                if 'asr' not in profile:
                    previous = {key: settings[key] for key in ('voice_id', 'speech_rate', 'volume', 'translation_profile_id') if key in settings}
                    profile['asr'] = asr_options(profile['id'], {**previous, 'tts_provider_id': VERSE_ID})
                    migrated = True
            if migrated:
                self.persist()
        else:
            self.data = {'version': 1, 'engines_version': ENGINES_VERSION, 'sampling_default': CAPTURE_DEFAULT_HZ, 'selected': '', 'profiles': []}
            self.create('Domyślny')

    def persist(self):
        _atomic_json_write(self.path, self.data)

    def commit(self, data):
        # A failed write must not make status/events report unsaved data as saved.
        _atomic_json_write(self.path, data)
        self.data = data

    def forget_verse_voice(self, voice_id):
        """Profile usuniętego głosu wracają do lektora wbudowanego."""
        data = json.loads(json.dumps(self.data))
        changed = False
        for profile in data['profiles']:
            for values in (profile.get('settings', {}), profile.get('asr', {})):
                if values.get('verse_voice_id') == voice_id:
                    values['verse_voice_id'] = ''
                    changed = True
        if changed:
            self.commit(data)

    def remember_language(self, key, mode):
        data = deepcopy(self.data)
        for profile in data['profiles']:
            if profile['id'] == key and profile['settings'].get('subtitle_language_auto'):
                profile['settings']['subtitle_language_mode'] = mode
                self.commit(data)

    def selected(self):
        return self.get(self.data['selected'])

    def get(self, key):
        return next(p for p in self.data['profiles'] if p['id'] == key)

    def settings(self):
        p = self.selected()
        settings = NarratorGameSettings.from_dict(p['settings'], expected_game_key=p['id'])
        return replace(settings, audio_balance_target=validate_target(settings.audio_balance_target))

    def asr_options(self):
        profile = self.selected()
        return asr_options(profile['id'], profile['asr'])

    def update_asr(self, values):
        profile = self.selected()
        options = asr_options(profile['id'], {**self.asr_options(), **values})
        data = deepcopy(self.data)
        next(item for item in data['profiles'] if item['id'] == profile['id'])['asr'] = options
        self.commit(data)
        return options

    def create(self, name):
        name = self.validate_name(name)
        key = 'local-' + uuid4().hex[:24]
        settings = replace(NarratorGameSettings.default(key), enabled=True, subtitle_language_auto=True, tts_provider_id=VERSE_ID)
        data = deepcopy(self.data)
        data['profiles'].append({'id': key, 'name': name, 'settings': settings.to_dict(), 'ocr': {'mode': 'automatic'},
                                 'asr': asr_options(key, {'tts_provider_id': VERSE_ID})})
        data['selected'] = key
        self.commit(data)
        return key

    @staticmethod
    def validate_name(name):
        if not isinstance(name, str) or not name.strip() or len(name) > 100 or any(c in name for c in '\r\n\0'):
            raise ValueError('Podaj nazwę profilu (1–100 znaków)')
        return name.strip()

    def select(self, key):
        self.get(key)
        self.commit({**self.data, 'selected': key})

    def rename(self, name):
        name = self.validate_name(name)
        data = deepcopy(self.data)
        next(p for p in data['profiles'] if p['id'] == data['selected'])['name'] = name
        self.commit(data)

    def delete(self):
        if len(self.data['profiles']) <= 1:
            raise ValueError('Zachowaj przynajmniej jeden profil')
        remaining = [p for p in self.data['profiles'] if p['id'] != self.data['selected']]
        self.commit({**self.data, 'profiles': remaining, 'selected': remaining[0]['id']})

    def update(self, values, *, ocr_mode=None):
        if ocr_mode is not None and ocr_mode not in ('automatic', 'classic'):
            raise ValueError('Unknown OCR mode')
        p = self.selected()
        raw = {**p['settings'], **values, 'game_key': p['id'], 'enabled': True}
        validated = NarratorGameSettings.from_dict(raw, expected_game_key=p['id'])
        validated = replace(validated, audio_balance_target=validate_target(validated.audio_balance_target))
        data = deepcopy(self.data)
        candidate = next(item for item in data['profiles'] if item['id'] == p['id'])
        candidate['settings'] = validated.to_dict()
        if ocr_mode is not None: candidate['ocr'] = {'mode': ocr_mode}
        self.commit(data)

    def reset(self, section):
        defaults = replace(NarratorGameSettings.default(self.selected()['id']), enabled=True, subtitle_language_auto=True, tts_provider_id=VERSE_ID).to_dict()
        fields = {'recognition': ('ocr_provider_id','capture_sampling_hz','visual_change_threshold','stabilization_ms','ocr_min_confidence','duplicate_cooldown_ms','repeat_guard_enabled','repeat_guard_ms'), 'voice': ('tts_provider_id','chatterbox_voice_id','verse_voice_id','voice_id','speech_rate','adaptive_speech_rate','adaptive_max_boost','shorten_repetitions','volume','noise_scale','noise_w_scale','read_speaker_names','translation_profile_id','subtitle_language_mode','subtitle_language_auto'), 'audio': ('audio_balance_enabled','audio_balance_target','audio_balance_db','normalize_narrator'), 'region': ('subtitle_region',)}
        if section == 'profile':
            self.update(defaults, ocr_mode='automatic')
        elif section in fields:
            self.update({k: defaults[k] for k in fields[section]},
                        ocr_mode='automatic' if section == 'recognition' else None)
        else:
            raise ValueError('Unknown reset section')
