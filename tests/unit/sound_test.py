"""The music the game plays against the disc's own tracks.

    py -3 tests/unit/sound_test.py [--exe PATH] [--wav FILE]

Plays the opening, the title, the menus and the start of a race without a window, records the sound and looks for each two seconds of
it in the disc's audio tracks. Where a track is found, it must go on sample for sample at the console's speed, at a
steady level: a hole, a slip or a repeat of the drive or of the mixer shows as a jump of the position. The rest of the
sound (the effects, the voices) stays over the music as a residue: this says nothing of how right they are, for no
reference exists; the level and the clipping are given for a person to judge.
Exit code 0 when music is found and never slips.
"""
import argparse
import os
import pathlib
import re
import subprocess
import sys
import tempfile
import wave

import numpy as np

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tests"))
from release import CUE, exe                                        # noqa: E402

SCRIPT = "800:START,806:,1150:START,1156:,1300:A,1306:,1450:A,1456:,1600:A,1606:,1750:A,1756:,1900:A,1906:,2010:START,2016:,2400:LEFT,2440:,2500:RIGHT,2560:,2700:A,2730:"
RATE, DOWN = 44100, 6
CHUNK = 2 * RATE


def tracks():
    """(number, stereo samples) of each audio track; the frames of INDEX 01 count the pregap not in the file."""
    cue = CUE.read_text()
    data = np.memmap(CUE.with_name("disc.bin"), dtype="<i2", mode="r")
    found = re.findall(r"TRACK (\d+) (\S+)(.*?)(?=TRACK|\Z)", cue, re.S)
    at = []
    for n, kind, rest in found:
        m, s, f = map(int, re.search(r"INDEX 01 (\d+):(\d+):(\d+)", rest).groups())
        at.append((int(n), kind, ((m * 60 + s) * 75 + f) * 1176))
    for (n, kind, a), b in zip(at, [x[2] for x in at[1:]] + [len(data)]):
        if kind == "AUDIO": yield n, data[a:b]


def small(x):
    """Mono, a sixth of the rate, no mean."""
    m = x[: len(x) // 2 * 2].reshape(-1, 2).mean(1, dtype=np.float32)
    m = m[: len(m) // DOWN * DOWN].reshape(-1, DOWN).mean(1)
    return m - m.mean()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", type=pathlib.Path, default=exe())
    ap.add_argument("--wav", type=pathlib.Path)
    a = ap.parse_args()
    with tempfile.TemporaryDirectory() as tmp:
        path = a.wav or pathlib.Path(tmp) / "sound.wav"
        if not a.wav:
            env = dict(os.environ, PATH=os.environ.get("SSS_MINGW", r"C:\msys64\mingw64") + r"\bin;" + os.environ["PATH"])
            subprocess.run([a.exe, "--cue", CUE, "--headless", "--vblanks", "3900", "--input", SCRIPT, "--save", "-",
                            "--settings", "-", "--out", tmp, "--wav", path], env=env, check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        with wave.open(str(path)) as w:
            assert (w.getframerate(), w.getnchannels(), w.getsampwidth()) == (RATE, 2, 2), w.getparams()
            sound = np.frombuffer(w.readframes(w.getnframes()), "<i2")
    discs = list(tracks())
    size = 1 << int(np.ceil(np.log2(max(len(t) for _, t in discs) // 2 // DOWN + CHUNK // DOWN)))
    spectra = [(n, np.fft.rfft(small(t), size).astype(np.complex64), t) for n, t in discs]
    peak = np.abs(sound.astype(np.int32))
    print(f"{len(sound) / 2 / RATE:.1f} s of sound, peak {peak.max()}, {100 * (peak >= 32767).mean():.3f}% of the samples at the limit")
    last, slips, heard = None, 0, 0
    for i in range(0, len(sound) // 2 - CHUNK, CHUNK):
        part = sound[2 * i: 2 * (i + CHUNK)]
        level = float(np.sqrt((part.astype(np.float64) ** 2).mean()))
        if level < 20:
            print(f"{i / RATE:5.0f} s  silence"); last = None; continue
        p = small(part)
        best = (0, 0, 0, None)
        if last:                                    # the music most often goes on from the last piece: no search then
            t = next(t for n, _, t in spectra if n == last[0]); k = last[1] + CHUNK
            y = small(t[2 * k: 2 * (k + CHUNK)]) if len(t) >= 2 * (k + CHUNK) else p[:0]
            if len(y) == len(p): best = (float((p * y).sum() / (np.linalg.norm(p) * np.linalg.norm(y) + 1e-9)), last[0], k, t)
        q = np.conj(np.fft.rfft(p, size)) if best[0] < 0.8 else None
        for n, s, t in spectra if q is not None else []:
            c = np.fft.irfft(s * q, size); k = int(np.argmax(c))
            if 2 * (k * DOWN + CHUNK) > len(t): continue
            y = small(t[2 * k * DOWN: 2 * (k * DOWN + CHUNK)])[: len(p)]
            r = float((p * y).sum() / (np.linalg.norm(p) * np.linalg.norm(y) + 1e-9))
            if r > best[0]: best = (r, n, k * DOWN, t)
        r, n, k, t = best
        if r < 0.5:
            print(f"{i / RATE:5.0f} s  level {level:6.0f}  no track (best {r:.2f})"); last = None; continue
        heard += 1
        # the exact sample, around the place found at the lower rate
        m = part.reshape(-1, 2).mean(1)[:RATE]
        place = max(range(max(k - DOWN, 0), k + DOWN + 1), key=lambda j: float((m * t[2 * j: 2 * (j + RATE)].reshape(-1, 2).mean(1)).sum()))
        y = t[2 * place: 2 * (place + CHUNK)].astype(np.float64); x = part.astype(np.float64)
        gain = float((x * y).sum() / (y * y).sum()); rest = float(np.sqrt(((x - gain * y) ** 2).mean()))
        slip = place - last[1] - CHUNK if last and last[0] == n else None
        if slip: slips += 1
        print(f"{i / RATE:5.0f} s  level {level:6.0f}  track {n:2d} at {place / RATE:7.3f} s  match {r:.3f}  gain {gain:.3f}  left over {rest:5.0f}" + (f"  SLIP {slip:+d} samples" if slip else ""), flush=True)
        last = (n, place)
    ok = heard > 0 and not slips
    print("PASS" if ok else "FAIL", f"{heard} pieces of music found, {slips} slips")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
