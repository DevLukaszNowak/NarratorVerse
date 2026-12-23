import argparse
import json
import resource
import statistics
import sys
import time
import wave

from versetts.engine import Engine
from versetts.repair import repair

RATE = 24000
SAMPLES = (
    'Stój!',
    'Nie mamy na to czasu.',
    'Wracaj do obozu, zanim zrobi się ciemno.',
    'Podobno Michael Townley wrócił do Los Santos i szuka dawnych wspólników.',
    'Strażnik otworzył bramę, rozejrzał się po dziedzińcu i zapytał, dokąd jedziemy o tej porze.',
    'W 1987 roku mieszkało tu 12 450 osób, a dziś zostało ich niecałe trzysta.',
    'Jeśli chcesz przeżyć, musisz znaleźć schronienie, rozpalić ogień i nie odzywać się do nikogo, kogo nie znasz.',
)


def speak(engine, text, tempo):
    known = lambda word: bool(engine.front.lexicon.get(word) or engine.front.english.get(word) or word in engine.front.own)
    start, first, sound = time.perf_counter(), None, bytearray()
    for block in engine.pcm(repair(text, known), tempo):
        first = first or time.perf_counter() - start
        sound += block
    spent, seconds = time.perf_counter() - start, len(sound) / 2 / RATE
    return bytes(sound), {'pierwszy_dzwiek_ms': round((first or spent) * 1000, 1), 'synteza_s': round(spent, 3), 'dzwiek_s': round(seconds, 3),
                          'rtf': round(spent / seconds, 4) if seconds else None}


def save(path, sound):
    with wave.open(path, 'wb') as out:
        out.setnchannels(1)
        out.setsampwidth(2)
        out.setframerate(RATE)
        out.writeframes(sound)


def bench(engine, rounds, tempo, load, threads):
    rows = [{'tekst': text, **speak(engine, text, tempo)[1]} for _ in range(rounds) for text in SAMPLES]
    late = sorted(row['pierwszy_dzwiek_ms'] for row in rows)
    print(json.dumps({
        'watki': threads, 'zdania': len(rows), 'wczytanie_s': round(load, 2),
        'pierwszy_dzwiek_ms': {'mediana': statistics.median(late), 'p95': late[min(len(late) - 1, int(len(late) * .95))], 'najwiecej': late[-1]},
        'rtf': round(sum(row['synteza_s'] for row in rows) / sum(row['dzwiek_s'] for row in rows), 4),
        'ram_mb': resource.getrusage(resource.RUSAGE_SELF).ru_maxrss // 1024, 'pomiary': rows}, ensure_ascii=False, indent=1))


def main():
    parser = argparse.ArgumentParser(prog='versetts', description='VerseTTS, polska synteza mowy na procesorze.')
    parser.add_argument('text', nargs='*', help='tekst do przeczytania; bez niego program czyta standardowe wejście')
    parser.add_argument('-o', '--output', default='versetts.wav', help='plik WAV, 24 kHz mono (domyślnie versetts.wav)')
    parser.add_argument('--voice', help='katalog własnego głosu')
    parser.add_argument('--tempo', type=float, default=1., help='tempo mowy, od 0.5 do 2')
    parser.add_argument('--threads', type=int, default=1, help='wątki procesora (domyślnie 1)')
    parser.add_argument('--bench', type=int, metavar='POWTÓRZENIA', help='zmierz szybkość na stałym zestawie zdań i wypisz JSON')
    options = parser.parse_args()
    if not .5 <= options.tempo <= 2 or options.threads < 1:
        parser.error('tempo musi być w zakresie 0.5–2, a wątków co najmniej 1')
    start = time.perf_counter()
    engine = Engine(options.voice, options.threads)
    speak(engine, 'Dzień dobry.', 1.)
    load = time.perf_counter() - start
    if options.bench:
        bench(engine, options.bench, options.tempo, load, options.threads)
        return
    text = ' '.join(options.text) or sys.stdin.read()
    if not text.strip():
        parser.error('brak tekstu')
    sound, facts = speak(engine, text.strip(), options.tempo)
    save(options.output, sound)
    print(json.dumps({'plik': options.output, **facts}, ensure_ascii=False), file=sys.stderr)


main()
