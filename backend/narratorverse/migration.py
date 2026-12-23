"""Moves settings from releases that shipped other speech engines."""
import fcntl
import json
import logging
import os
import shutil
import time
from copy import deepcopy

from game_optimization_linux.services.narrator_persistence import _atomic_json_write
from .addons import CHATTERBOX_COMPONENT, PIPER_ID
from .chatterbox_tts import CHATTERBOX_ID
from .verse_tts import VERSE_ID

ENGINES_VERSION = 1
RETIRED = {'pocket': 'Pocket TTS', 'supertonic3-cpu': 'Supertonic 3', 'reverb': 'Reverb', 'f5-polish-multi3-v2': 'F5'}
RETIRED_DATA = ('supertonic3/*', 'narrator/pocket/*', 'narrator/components/tts.supertonic3', 'narrator/components/tts.supertonic3-match')
OWN_VOICES = ('supertonic3/voices', 'narrator/pocket/pocket-*')
QUICK = 'quick'
REMOVED_VOICE, BUILTIN_VOICE = '02', 'builtin'


def engine_component(engine):
    return CHATTERBOX_COMPONENT if engine == CHATTERBOX_ID else PIPER_ID


def available(engine, installed):
    return engine == VERSE_ID or engine not in RETIRED and engine_component(engine) in installed


def places(data):
    return {f"{profile['id']}/{section}": profile[section] for profile in data['profiles'] for section in ('settings', 'asr')
            if isinstance(profile.get(section), dict)}


def to_verse(values):
    values.update(tts_provider_id=VERSE_ID, verse_voice_id='')
    if isinstance(values.get('dual_voice'), dict):
        values['dual_voice']['enabled'] = False


def drop_removed_voice(values):
    changed = values.get('chatterbox_voice_id') == REMOVED_VOICE
    if changed:
        values['chatterbox_voice_id'] = BUILTIN_VOICE
    dual = values.get('dual_voice')
    for slot in ('female', 'male') if isinstance(dual, dict) else ():
        if dual.get(slot) == REMOVED_VOICE:
            dual[slot] = BUILTIN_VOICE
            changed = True
    return changed


def keep_original(path):
    copy = path.with_name(path.stem + '-przed-1.0' + path.suffix)
    if path.exists() and not copy.exists():
        part = copy.with_suffix('.part')
        shutil.copy2(path, part)
        os.replace(part, copy)


def set_aside(path):
    path.replace(path.with_name(f'{path.stem}-uszkodzony-{time.time_ns() // 1_000_000}{path.suffix}'))


def valid_profiles(data):
    return isinstance(data, dict) and isinstance(data.get('profiles'), list) and bool(data['profiles']) and all(
        isinstance(profile, dict) and isinstance(profile.get('id'), str) and isinstance(profile.get('settings'), dict)
        for profile in data['profiles'])


def read_profiles(path):
    if not path.exists():
        return None
    try:
        data = json.loads(path.read_text())
    except ValueError:
        data = None
    if valid_profiles(data):
        return data
    logging.error('Profiles are unreadable, starting with new ones')
    set_aside(path)
    return None


def read_quick(path):
    try:
        quick = json.loads(path.read_text())
        return quick if isinstance(quick, dict) else None
    except FileNotFoundError:
        return None
    except (OSError, ValueError):
        logging.exception('Quick reading settings are unreadable')
        return None


def migrate(config_dir, installed):
    """Runs before anything reads the settings. The old engines are written down first, so an interrupted run can finish later."""
    config_dir.mkdir(parents=True, exist_ok=True)
    with (config_dir / '.migration.lock').open('w') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        profiles_path, quick_path = config_dir / 'profiles.json', config_dir / 'quick-read.json'
        data = read_profiles(profiles_path)
        quick = read_quick(quick_path)
        moved_quick = quick is not None and not available(quick.get('tts_provider_id', ''), installed)
        if data is not None and data.get('version') == 1 and 'engines_version' not in data:
            keep_original(profiles_path)
            before = {}
            for place, values in places(data).items():
                if not available(values.get('tts_provider_id', ''), installed):
                    before[place] = {'engine': values.get('tts_provider_id', ''),
                                     'dual_voice': bool((values.get('dual_voice') or {}).get('enabled'))}
                    to_verse(values)
            if moved_quick:
                before[QUICK] = {'engine': quick.get('tts_provider_id', ''), 'dual_voice': False}
            data.update(engines_version=ENGINES_VERSION, engines_before=before)
            for values in places(data).values():
                drop_removed_voice(values)
            _atomic_json_write(profiles_path, data)
        elif data is not None:
            moved_quick = moved_quick and data.get('engines_before', {}).get(QUICK, {}).get('engine') == quick.get('tts_provider_id', '')
            voices = [drop_removed_voice(values) for values in places(data).values()]
            if any(voices):
                keep_original(profiles_path)
                _atomic_json_write(profiles_path, data)
        if moved_quick or quick is not None and quick.get('chatterbox_voice_id') == REMOVED_VOICE:
            keep_original(quick_path)
            drop_removed_voice(quick)
            if moved_quick:
                to_verse(quick)
            _atomic_json_write(quick_path, quick)


def restore(data, quick, ready):
    """Settings with the engines used before the update, for those whose voice is ready again."""
    data, quick = deepcopy(data), dict(quick)
    before = data.get('engines_before', {})
    targets = {**places(data), QUICK: quick}
    returned = False
    for place, previous in list(before.items()):
        engine, values = previous['engine'], targets.get(place)
        if engine in RETIRED:
            continue
        chosen = values is not None and (values.get('tts_provider_id') != VERSE_ID or values.get('verse_voice_id'))
        if values is None or chosen:
            del before[place]
            returned = True
        elif ready(engine, values):
            values['tts_provider_id'] = engine
            if previous.get('dual_voice') and isinstance(values.get('dual_voice'), dict):
                values['dual_voice']['enabled'] = True
            del before[place]
            returned = True
    return (data, quick) if returned else None


def moved_engines(data):
    engines = (previous['engine'] for previous in data.get('engines_before', {}).values())
    return sorted({RETIRED.get(engine) or ('Chatterbox' if engine == CHATTERBOX_ID else 'Piper') for engine in engines})


def retired_data(data_dir):
    voices = {path for pattern in OWN_VOICES for path in data_dir.glob(pattern)}
    return sorted({path for pattern in RETIRED_DATA for path in data_dir.glob(pattern)} - voices)


def remove_retired(data_dir):
    for path in retired_data(data_dir):
        if path.is_dir() and not path.is_symlink():
            shutil.rmtree(path)
        else:
            path.unlink()
