"""Pitch measured with Praat. Reads WAV paths from stdin, one per line. MIT license."""
import json
import sys
import parselmouth

for line in sys.stdin:
    pitch = parselmouth.Sound(json.loads(line)).to_pitch(time_step=.005, pitch_floor=65, pitch_ceiling=420)
    values = pitch.selected_array["frequency"].astype("<f8").tobytes()
    head = {"first": pitch.x1, "step": pitch.dx, "last": float(pitch.xs()[-1]), "size": len(values)}
    sys.stdout.buffer.write(json.dumps(head).encode() + b"\n" + values)
    sys.stdout.buffer.flush()
