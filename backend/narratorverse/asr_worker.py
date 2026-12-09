"""Isolated CPU speech recognition child with capture of one application stream."""
import argparse
import asyncio
from contextlib import aclosing
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict
import importlib.util
import json
import math
import os
import shutil
import signal
from pathlib import Path
import sys
from threading import Thread, Lock
import time

# Direct file entrypoint uses the independent venv; never app runtime PYTHONPATH.
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from narratorverse.asr_segments import CoverageSegmenter, PRESETS
from narratorverse.asr_parakeet import ParakeetModel
from narratorverse.audio_capture import PulseAudioDiscovery, capture_pcm, group_streams
from narratorverse.asr_process import ASR_ENGINES, ASR_SOURCE_LANGUAGES, is_own_stream


OUTPUT_LOCK = Lock()


def emit(row):
    with OUTPUT_LOCK:
        print(json.dumps(row, ensure_ascii=False), flush=True)


def own_pids():
    result = {str(os.getpid()), str(os.getppid())}
    # Reject the calling backend and known ancestors even without application metadata.
    pid = os.getppid()
    for _ in range(8):
        try:
            status = Path(f'/proc/{pid}/status').read_text()
            pid = int(next(line.split()[1] for line in status.splitlines() if line.startswith('PPid:')))
            if pid <= 1: break
            result.add(str(pid))
        except (OSError, StopIteration, ValueError):
            break
    return result


def selectable(discovery):
    pids = own_pids()
    return [stream for stream in discovery.list_streams() if stream.serial and not is_own_stream(stream, pids)]


def resolve_selection(discovery, selection):
    if not isinstance(selection, dict) or selection.get('capture_kind', 'application') != 'application':
        raise RuntimeError('Wybierz strumień konkretnej aplikacji do rozpoznawania mowy.')
    # Opaque IDs are scoped to discovery. Compare complete original identity on
    # this fresh process; never trust a recycled numeric stream index alone.
    fields = ('stream_index','client_id','server_identity','serial','pid','application_name',
              'application_binary','application_id','sink_index')
    matches = [s for s in selectable(discovery) if all(getattr(s,k) == selection.get(k) for k in fields)]
    if len(matches) != 1:
        raise RuntimeError('Wybrany strumień zniknął lub zmienił tożsamość. Odśwież listę.')
    return matches[0]


def silero_vad_path():
    """Pinned Silero VAD file of the shared runtime, found without importing faster-whisper or CTranslate2."""
    spec = importlib.util.find_spec('faster_whisper')
    path = Path(next(iter(spec.submodule_search_locations or ())), 'assets', 'silero_vad_v6.onnx') if spec else None
    if path is None or not path.is_file():
        raise RuntimeError('Brak pliku wykrywania mowy (Silero VAD) we wspólnym środowisku ASR.')
    return path


class CausalVad:
    def __init__(self):
        import numpy as np
        import onnxruntime
        # Same session as faster_whisper.vad.SileroVADModel, so speech detection stays unchanged.
        options = onnxruntime.SessionOptions()
        options.inter_op_num_threads = 1
        options.intra_op_num_threads = 1
        options.enable_cpu_mem_arena = False
        options.log_severity_level = 4
        self.np = np
        self.session = onnxruntime.InferenceSession(str(silero_vad_path()), providers=['CPUExecutionProvider'],
                                                    sess_options=options)
        self.h = np.zeros((1,1,128), dtype=np.float32)
        self.c = np.zeros((1,1,128), dtype=np.float32)
        self.context = np.zeros((1,64), dtype=np.float32)

    def feed(self, pcm):
        np = self.np
        block = np.frombuffer(pcm, dtype='<i2').astype(np.float32).reshape(1,512) / 32768
        value, self.h, self.c = self.session.run(None, {
            'input': np.concatenate([self.context, block], axis=1), 'h':self.h, 'c':self.c})
        self.context = block[:,-64:].copy()
        return float(value.reshape(-1)[0])


def decode(model, pcm, *, language='en'):
    if isinstance(model, ParakeetModel):
        return model.decode_pcm(pcm)
    import numpy as np
    start = time.monotonic()
    segments, _ = model.transcribe(np.frombuffer(pcm,dtype='<i2').astype(np.float32)/32768,
        language=language, task='transcribe', beam_size=5, temperature=0,
        condition_on_previous_text=False, word_timestamps=False, vad_filter=False)
    text = ' '.join(s.text.strip() for s in segments)
    return text, (time.monotonic()-start)*1000


async def recognize(source, model, preset, output=emit, *, language='en', diagnostics=False, choose_voice=None):
    vad = CausalVad()
    segmenter = CoverageSegmenter(preset)
    pending = asyncio.Queue(maxsize=2)
    origin = None
    received = 0
    frame_buffer = bytearray()
    segment_buffer = bytearray()
    position = 0
    sequence = 0
    vad_ms = 0.
    voice_speech_samples = 0
    collect_started = None
    voice_pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix='asr-voice') if choose_voice else None

    def diagnostic(event, **fields):
        if diagnostics:
            try:
                output(dict(kind='diagnostic',event=event,observed_mono=time.monotonic(),**fields))
            except Exception:
                pass

    def timed_decode(row, pcm):
        diagnostic('decode_started',id=row['id'])
        try:
            return decode(model, pcm, language=language)
        finally:
            diagnostic('decode_done',id=row['id'])

    def enqueue(row):
        nonlocal sequence, segment_buffer, vad_ms, collect_started, voice_speech_samples
        sequence += 1
        ready = time.monotonic()
        length = (row['end_sample']-row['start_sample'])*2
        pcm = bytes(segment_buffer[:length])
        del segment_buffer[:length]
        if len(pcm) != length:
            raise RuntimeError('Niekompletny fragment PCM')
        payload = {**row,'id':sequence,'ready_mono':ready,
            'collect_started_mono':collect_started,'collect_wall_ms':(ready-collect_started)*1000,
            'audio_end_mono_estimate':origin+row['end_sample']/16000,
            'speech_end_mono_estimate':origin+row['speech_end_sample']/16000
                if row['speech_end_sample'] is not None else None,
            'collect_ms':length/32,'vad_compute_ms':vad_ms,
            'timing_warning':'Audio timeline anchored to first received block; Pulse buffering and speech end are estimates.'}
        if diagnostics:
            payload['segment_start_mono_estimate']=origin+row['start_sample']/16000
            diagnostic('segment_closed',**payload)
        vad_ms = 0.
        collect_started = ready
        try:
            pending.put_nowait((payload, pcm, voice_speech_samples))
        except asyncio.QueueFull as error:
            raise RuntimeError('Kolejka rozpoznawania mowy pełna (2 fragmenty). Zatrzymano zamiast gubić audio.') from error
        voice_speech_samples = 0

    async def produce():
        nonlocal origin, received, position, vad_ms, collect_started, voice_speech_samples
        async with aclosing(source):
            collect_started=time.monotonic()
            async for block in source:
                if not block or len(block)%2:
                    raise ValueError('Nieprawidłowe PCM capture')
                diagnostic('capture_received',start_sample=received,end_sample=received+len(block)//2,
                           pcm_bytes=len(block),basis='ASR receipt after capture iterator delivery, not device timestamp')
                if origin is None:
                    origin = time.monotonic()-len(block)/32000
                    output({'kind':'state','state':'listening','capture_origin_mono_estimate':origin})
                    diagnostic('segment_opened',id=sequence+1,start_sample=0)
                received += len(block)//2
                frame_buffer.extend(block)
                segment_buffer.extend(block)
                while len(frame_buffer)>=1024:
                    frame = bytes(frame_buffer[:1024]); del frame_buffer[:1024]
                    start = time.monotonic()
                    probability = vad.feed(frame)
                    vad_ms += (time.monotonic()-start)*1000
                    if voice_pool is not None and probability >= .5:
                        voice_speech_samples += 512
                    position += 512
                    for row in segmenter.feed(probability,position):
                        enqueue(row)
                        diagnostic('segment_opened',id=sequence+1,start_sample=row['end_sample'])
        for row in segmenter.flush(received): enqueue(row)
        await pending.put(None)

    async def consume():
        running_voice = None
        while True:
            item = await pending.get()
            if item is None: return
            row, pcm, speech_samples = item
            wait = (time.monotonic()-row['ready_mono'])*1000
            if wait>10000:
                raise RuntimeError('Kolejka rozpoznawania mowy przekroczyła 10 sekund; zatrzymano sesję.')
            voice = None
            enough_speech = speech_samples >= 5120
            if voice_pool is not None and enough_speech and (running_voice is None or running_voice.done()):
                running_voice = voice = voice_pool.submit(choose_voice, pcm)
            asr_started=time.monotonic()
            if diagnostics:
                text,compute = await asyncio.to_thread(timed_decode,row,pcm)
            else:
                text,compute = await asyncio.to_thread(decode, model, pcm, language=language)
            asr_done = time.monotonic()
            if voice_pool is not None:
                slot, reason = None, 'insufficient_speech'
                if enough_speech:
                    reason = 'busy' if voice is None else 'late'
                if voice is not None and voice.done():
                    try:
                        slot, reason = voice.result()
                    except Exception:
                        reason = 'unavailable'
                row.update(voice_slot=slot, voice_reason=reason)
            output({**row,'kind':'transcript','text':text,'asr_compute_ms':compute,
                    'asr_queue_ms':wait,'asr_started_mono':asr_started,'asr_done_mono':asr_done})

    tasks = [asyncio.create_task(produce()),asyncio.create_task(consume())]
    try:
        await asyncio.gather(*tasks)
    finally:
        for task in tasks: task.cancel()
        if voice_pool is not None:
            voice_pool.shutdown(wait=False, cancel_futures=True)
        await asyncio.gather(*tasks,return_exceptions=True)


async def run(args, selection):
    discovery = PulseAudioDiscovery()
    selected = await asyncio.to_thread(resolve_selection,discovery,selection)
    loop = asyncio.get_running_loop()
    owner = asyncio.current_task()
    for sig in (signal.SIGTERM,signal.SIGINT):loop.add_signal_handler(sig,owner.cancel)
    def control():
        os.read(sys.stdin.fileno(),1)  # No buffered lock held at interpreter exit.
        if not loop.is_closed():loop.call_soon_threadsafe(owner.cancel)
    Thread(target=control,daemon=True,name='asr-parent-watch').start()
    emit({'kind':'state','state':'loading'})
    start = time.monotonic()
    async def load_voice():
        from narratorverse.asr_voices import VoiceClassifier
        try:
            classifier = await asyncio.to_thread(VoiceClassifier, args.voice_model)
            return classifier.choose
        except Exception as error:
            if args.diagnostics:
                emit({'kind':'diagnostic','event':'voice_unavailable','message':str(error)})
            return None

    if args.engine == 'parakeet':
        loading_model = asyncio.to_thread(ParakeetModel, args.model, threads=4)
    else:
        from faster_whisper import WhisperModel
        loading_model = asyncio.to_thread(WhisperModel,str(args.model),device='cpu',compute_type='int8',
                                          cpu_threads=4,num_workers=1,local_files_only=True)
    if args.voice_model is None:
        model, choose_voice = await loading_model, None
    else:
        model, choose_voice = await asyncio.gather(loading_model, load_voice())
    emit({'kind':'state','state':'ready','model_load_ms':(time.monotonic()-start)*1000,
          'device':'cpu','compute_type':'int8','engine':args.engine,
          'model':'parakeet-tdt-0.6b-v3' if args.engine == 'parakeet' else 'small','preset':args.preset,
          'voice_selection_ready':choose_voice is not None})
    await recognize(capture_pcm(discovery,selected.stream_id),model,args.preset, language=args.language,
                    diagnostics=args.diagnostics, choose_voice=choose_voice)


def probe_runtime():
    """Shared part used by both engines first, then the Whisper engine. Raises with the reason."""
    missing = [name for name in ('pactl', 'parec') if not shutil.which(name)]
    if missing:
        raise RuntimeError('Brak narzędzi przechwytywania dźwięku: ' + ', '.join(missing))
    if not math.isfinite(CausalVad().feed(bytes(1024))):
        raise RuntimeError('Wykrywanie mowy zwróciło niepoprawny wynik.')
    import ctranslate2
    from faster_whisper import WhisperModel

    if WhisperModel is None or 'int8' not in ctranslate2.get_supported_compute_types('cpu'):
        raise RuntimeError('CTranslate2 nie obsługuje obliczeń int8 na tym procesorze.')


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--model',type=Path)
    parser.add_argument('--runtime',type=Path)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument('--list',action='store_true')
    mode.add_argument('--probe',action='store_true')
    parser.add_argument('--preset',choices=tuple(PRESETS),default='quick')
    parser.add_argument('--language', choices=ASR_SOURCE_LANGUAGES, default='en')
    parser.add_argument('--engine', choices=ASR_ENGINES, default='whisper')
    parser.add_argument('--diagnostics',action='store_true')
    parser.add_argument('--voice-model', type=Path)
    args = parser.parse_args()
    if args.runtime is not None:
        sys.path.insert(1, str(args.runtime))
    if args.probe:
        try:
            probe_runtime()
        except Exception as error:
            emit({'ready': False, 'error': f'{type(error).__name__}: {error}'[:600]})
            raise SystemExit(1)
        emit({'ready': True})
        return
    if args.list:
        emit([asdict(app) for app in group_streams(selectable(PulseAudioDiscovery()))])
        return
    try:
        if args.model is None:
            raise RuntimeError('Brak modelu rozpoznawania mowy.')
        line = sys.stdin.buffer.readline(16385)
        if len(line)>16384: raise ValueError('Zbyt duży wybór audio')
        selection = json.loads(line)
        asyncio.run(run(args,selection))
    except asyncio.CancelledError:
        pass
    except Exception as error:
        emit({'kind':'error','message':str(error)})
        raise SystemExit(1)


if __name__ == '__main__':
    main()
