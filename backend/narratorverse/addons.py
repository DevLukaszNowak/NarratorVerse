"""Optional engines and the voice training kit, downloaded from their sources on request."""
import json
from pathlib import Path

from game_optimization_linux.services.narrator_components import NarratorComponentArtifact, NarratorComponentDefinition

PIPER_ID = 'tts.piper'
VOIDEK_ID = 'tts.voidek'
CHATTERBOX_COMPONENT = 'tts.chatterbox'
VOICE_TRAINING_ID = 'tts.verse-training'
ASSETS = json.loads(Path(__file__).with_name('addons.json').read_text(encoding='utf-8'))
MAX_FILES, MAX_BYTES = 20_000, 1024 ** 3
SUMMARIES = {
    PIPER_ID: 'Lekki silnik dla głosów ONNX. Potrzebny do głosu Voidek i głosów, które zaimportujesz.',
    VOIDEK_ID: 'Polski głos dla silnika Piper.',
    CHATTERBOX_COMPONENT: 'Klonuje głos z krótkiego nagrania. Potrzebuje karty graficznej z Vulkan.',
    VOICE_TRAINING_ID: 'Potrzebne tylko do tworzenia własnych głosów VerseTTS z nagrania. Zawiera model Reverb '
                       'na licencji CC BY-NC 4.0. Utworzone tu głosy są tylko do użytku niekomercyjnego. '
                       'Gotowe głosy czytają bez tego dodatku.',
}


def _definition(component_id, key, name, version, license_id, attribution):
    artifacts = tuple(
        NarratorComponentArtifact(item['url'], item['sha256'], item['size'], item.get('target', ''), item.get('archive_format', ''),
                                  MAX_FILES, MAX_BYTES, tuple(item.get('archive_skip', ())), item.get('executable', False))
        for item in ASSETS[key])
    return NarratorComponentDefinition(
        component_id=component_id, kind='tts', name=name, version=version, license_id=license_id, attribution=attribution,
        download_size_bytes=sum(artifact.size_bytes for artifact in artifacts), artifacts=artifacts, install_ready=True)


def addon_definitions():
    return (
        _definition(VOICE_TRAINING_ID, 'voice_training', 'Tworzenie głosów VerseTTS', '1', 'Wiele licencji, w tym CC BY-NC 4.0',
                    'Reverb-TTS (Software Mansion), Higgs Audio 2 (Boson AI), Meta Llama 3, audio.cpp, PyTorch, ONNX, Praat/Parselmouth, '
                    'DeepFilterNet, Kim Vocal 2, 3D-Speaker, WeSpeaker, pyannote'),
        _definition(PIPER_ID, 'piper', 'Silnik Piper', '1.7.0', 'GPL-3.0-or-later', 'Open Home Foundation · Piper'),
        _definition(VOIDEK_ID, 'voidek', 'Głos Voidek (Piper)', 'e991-ca2ad0a', 'LicenseRef-Voidek-Model', 'DevVoidPL'),
        _definition(CHATTERBOX_COMPONENT, 'chatterbox', 'Chatterbox Multilingual V3', 'v3-q8_0-1', 'MIT',
                    'Resemble AI, chatterbox.cpp, ggml'),
    )


def describe_addons(rows):
    for row in rows:
        if row['component_id'] in SUMMARIES:
            row['summary'] = SUMMARIES[row['component_id']]
    return rows
