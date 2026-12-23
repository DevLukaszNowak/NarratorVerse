import json
import os
import queue
import struct
import sys
import threading
import time


def main():
    out = os.fdopen(os.dup(1), "wb", buffering=0)
    os.dup2(2, 1)
    settings = json.loads(sys.argv[1])
    jobs, state = queue.SimpleQueue(), {"cancelled": -1}

    def send(kind, key, data=b""):
        packet = memoryview(struct.pack("!cII", kind, key, len(data)) + data)
        while packet:
            packet = packet[out.write(packet):]

    def read():
        for line in sys.stdin.buffer:
            job = json.loads(line)
            if "cancel" in job:
                state["cancelled"] = max(state["cancelled"], job["cancel"])
            else:
                jobs.put(job)
        os._exit(0)
    threading.Thread(target=read, daemon=True).start()
    started = time.perf_counter()
    try:
        os.nice(settings.get("nice", 0))
        from versetts.engine import Engine
        from versetts.repair import repair
        engine = Engine(settings.get("model"), settings.get("threads", 1), settings.get("user"), settings.get("gain", 5.5))
        for _ in engine.stream("Dzień dobry, lektor jest gotowy."):
            pass
    except Exception as error:
        send(b"E", 0, f"{type(error).__name__}: {error}".encode()[:1200])
        return 1
    known = lambda word: bool(engine.front.lexicon.get(word) or engine.front.english.get(word) or word in engine.front.own)
    send(b"R", 0, json.dumps({"load_ms": (time.perf_counter() - started) * 1000}).encode())
    while True:
        job = jobs.get()
        key, stop = job["id"], lambda: state["cancelled"] >= job["id"]
        try:
            for block in engine.pcm(repair(job["text"], known), job.get("tempo", 1.), stop):
                send(b"P", key, block)
            send(b"D", key)
        except BrokenPipeError:
            return 0
        except Exception as error:
            send(b"E", key, f"{type(error).__name__}: {error}".encode()[:1200])


if __name__ == "__main__":
    sys.exit(main())
