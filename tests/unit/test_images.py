#!/usr/bin/env python3
"""tools/disc/prepare.py on small made-up discs: every kind of image gives the same disc, and damaged ones are refused.

    py -3 tests/unit/test_images.py

Nothing of the game is used. A few seconds. Exit code 0 when all is as expected.
"""
import pathlib
import struct
import sys
import tempfile
import zipfile

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools/disc"))
import prepare as P  # noqa: E402

DATA, SONG, GAP = 40, 200, 150                          # sectors
wrong = 0


def ok(what, good, detail=""):
    global wrong
    wrong += not good
    print(f"  {'ok ' if good else 'BAD'}  {what}{'' if good else ': ' + str(detail)}")


def record(name, lba, size, folder=False):
    r = bytearray(33 + len(name) + (len(name) + 1) % 2)
    r[0], r[25], r[32] = len(r), 2 * folder, len(name)
    struct.pack_into(">I", r, 6, lba); struct.pack_into(">I", r, 14, size)
    r[33:33 + len(name)] = name
    return bytes(r)


def iso(files=((b"0.BIN;1", 25, 3000), (b"LATE.BIN;1", 35, 5 * 2048), (b"CDDA1", DATA + GAP, SONG * 2048), (b"CDDA2", DATA + GAP + SONG, SONG * 2048)), loop=False):
    b = bytearray(DATA * 2048)
    b[:16] = b"SEGA SEGASATURN "
    b[16 * 2048:16 * 2048 + 6] = b"\1CD001"
    root = record(b"\0", 20, 2048, True)
    b[16 * 2048 + 156:16 * 2048 + 156 + len(root)] = root
    d = root + record(b"\1", 20, 2048, True) + b"".join(record(*f) for f in files) + (record(b"SELF", 20, 2048, True) if loop else b"")
    b[20 * 2048:20 * 2048 + len(d)] = d
    for s in range(25, DATA): b[s * 2048:(s + 1) * 2048] = bytes([s]) * 2048
    return bytes(b)


def raw(data): return b"".join(P.raw_sector(data[i:i + 2048], i // 2048) for i in range(0, len(data), 2048))


SONGS = [bytes([k]) * (SONG * 2352) for k in (101, 102)]
DISC = iso()


def split_cue(names, mode="MODE1/2352"):                # one file a track, the second with the silence before it
    return (f'FILE "{names[0]}" BINARY\n  TRACK 01 {mode}\n    INDEX 01 00:00:00\nFILE "{names[1]}" BINARY\n  TRACK 02 AUDIO\n    INDEX 00 00:00:00\n'
            f'    INDEX 01 00:02:00\nFILE "{names[2]}" BINARY\n  TRACK 03 AUDIO\n    INDEX 01 00:00:00\n')


ONE_CUE = 'FILE "g.bin" BINARY\n  TRACK 01 MODE1/2352\n    INDEX 01 00:00:00\n  TRACK 02 AUDIO\n    PREGAP 00:02:00\n    INDEX 01 00:00:40\n  TRACK 03 AUDIO\n    INDEX 01 00:03:15\n'


def split(folder, stem="g", data=None, second=None, encoding="utf-8", mode="MODE1/2352"):
    folder.mkdir(parents=True, exist_ok=True)
    names = [f"{stem} (Track {k}).bin" for k in (1, 2, 3)]
    for n, b in zip(names, (raw(DISC) if data is None else data, bytes(GAP * 2352) + SONGS[0] if second is None else second, SONGS[1])): (folder / n).write_bytes(b)
    (folder / f"{stem}.cue").write_bytes(split_cue(names, mode).encode(encoding))
    return folder / f"{stem}.cue"


def main():
    with tempfile.TemporaryDirectory() as tmp:
        tmp, count = pathlib.Path(tmp), [0]

        def out():
            count[0] += 1
            return tmp / f"out{count[0]}"

        def good(what, image, tracks=((1, 0, 40), (2, 190, 200), (3, 390, 200))):
            to = out()
            try: man = P.prepare(image, to)
            except P.ImageError as e: return ok(what, False, e)
            got = tuple((t["number"], t["lba"], t["length"]) for t in man["tracks"])
            late = (to / "files/LATE.BIN").read_bytes() == DISC[35 * 2048:]
            music = len(tracks) == 1 or (to / "disc.bin").read_bytes()[-SONG * 2352:] == SONGS[1]
            ok(what, got == tracks and late and music and "PREGAP" not in (to / "disc.cue").read_text().split("TRACK 02")[0], got)

        def refused(what, image, words):
            try: P.prepare(image, out())
            except P.ImageError as e: ok(f"{what}: {e}", words in str(e))
            except Exception as e: ok(what, False, repr(e))
            else: ok(what, False, "accepted")

        def zipped(name, members):
            with zipfile.ZipFile(tmp / name, "w", zipfile.ZIP_DEFLATED) as z:
                for n, b in members: z.writestr(n, b)
            return tmp / name

        a = split(tmp / "a")
        good("one file a track", a)
        good("the first track's .bin picked", a.with_name("g (Track 1).bin"))
        one = tmp / "one"; one.mkdir()
        (one / "g.bin").write_bytes(raw(DISC) + b"".join(SONGS)); (one / "g.cue").write_text(ONE_CUE)
        good("one file for all", one / "g.cue")
        (one / "h.img").write_bytes((one / "g.bin").read_bytes()); (one / "other.cue").write_text(ONE_CUE.replace("g.bin", "h.img"))
        good("an .img a .cue names", one / "h.img")
        good("a .cue with an accent, in Windows' own code", split(tmp / "b", "\u00c9t\u00e9", encoding="cp1252"))
        good("its first track picked", tmp / "b" / "\u00c9t\u00e9 (Track 1).bin")
        good("a .cue with a byte order mark", split(tmp / "c", encoding="utf-8-sig"))
        good("2048-byte data and audio files", split(tmp / "d", data=DISC, mode="MODE1/2048"))
        (tmp / "e").mkdir(); (tmp / "e/g.iso").write_bytes(DISC)
        good("the data alone", tmp / "e/g.iso", ((1, 0, 40),))
        pre = split(tmp / "f"); pre.write_text(pre.read_text().replace("    INDEX 01 00:00:00\nFILE", "    PREGAP 00:02:00\n    INDEX 01 00:00:00\nFILE", 1))
        good("a silence before the first track", pre)
        files = [(p.name, p.read_bytes()) for p in sorted((tmp / "a").iterdir())]
        good("a .zip", zipped("a.zip", [("G/" + n, b) for n, b in files]))
        good("a .zip made on macOS", zipped("mac.zip", [("G/" + n, b) for n, b in files] + [("__MACOSX/G/._" + n, b"\0\5\x16\7") for n, _ in files]))
        good("a .zip with its .cue in another folder", zipped("two.zip", [(("cue/" if n.endswith("cue") else "bin/") + n, b) for n, b in files]))
        before = set(tmp.iterdir())
        good("a .zip that names a drive", zipped("drive.zip", [("G/" + n, b) for n, b in files] + [("x/C:evil.bin", b"evil")]))
        ok("and writes nothing elsewhere", not any("evil" in p.name for p in [*tmp.iterdir(), *pathlib.Path.cwd().iterdir()]) and before)

        refused("two images in a .zip", zipped("both.zip", [("E/" + n, b) for n, b in files] + [("J/" + n, b) for n, b in files]), "several images")
        refused("an .iso cut in its last file", (lambda p: (p.write_bytes(DISC[:37 * 2048]), p)[1])(tmp / "cut.iso"), "cut short")
        refused("an empty track", split(tmp / "g", second=b""), "track 2")
        refused("a track cut", split(tmp / "h", second=bytes(GAP * 2352) + SONGS[0][:40 * 2352]), "track 2")
        refused("another disc", (lambda p: (p.write_bytes(bytes(100000)), p)[1])(tmp / "dvd.iso"), "Sega Saturn")
        refused("a directory inside itself", (lambda p: (p.write_bytes(iso(loop=True)), p)[1])(tmp / "loop.iso"), "directory")
        refused("a .zip that is not one", (lambda p: (p.write_bytes(b"PK nothing"), p)[1])(tmp / "bad.zip"), "cannot be read")
        whole = bytearray((tmp / "a.zip").read_bytes()); whole[200:260] = b"\xff" * 60; (tmp / "hurt.zip").write_bytes(whole)
        refused("a damaged .zip", tmp / "hurt.zip", "cannot be read")
        locked = bytearray((tmp / "a.zip").read_bytes())
        k = -1
        while (k := locked.find(b"PK\1\2", k + 1)) >= 0: locked[k + 8] |= 1
        k = -1
        while (k := locked.find(b"PK\3\4", k + 1)) >= 0: locked[k + 6] |= 1
        (tmp / "locked.zip").write_bytes(locked)
        refused("a .zip with a password", tmp / "locked.zip", "password")
        (tmp / "x.mds").write_bytes(b"MEDIA DESCRIPTOR" + b"\xff" * 80); (tmp / "x.mdf").write_bytes(b"0")
        refused("a damaged .mds", tmp / "x.mds", "cannot be read")
        same = tmp / "same"; same.mkdir()
        (same / "disc.bin").write_bytes((one / "g.bin").read_bytes()); (same / "disc.cue").write_text(ONE_CUE.replace("g.bin", "disc.bin"))
        try: P.prepare(same / "disc.cue", same); ok("an image written over itself", False, "accepted")
        except P.ImageError: ok("an image is not written over itself", (same / "disc.bin").read_bytes() == (one / "g.bin").read_bytes())
    print("PASS" if not wrong else f"FAIL: {wrong}")
    return wrong != 0


if __name__ == "__main__":
    sys.exit(main())
