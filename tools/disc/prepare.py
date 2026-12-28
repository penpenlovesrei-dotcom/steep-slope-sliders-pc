#!/usr/bin/env python3
"""Read any supported image of the disc (read-only) and write the working copy the port is built from and plays.

    py -3 tools/disc/prepare.py IMAGE --out DIR [--no-files]

IMAGE: a .cue with its .bin files, an Alcohol .mds/.mdf pair, a CloneCD .ccd/.img pair, a plain .iso or .bin, or a .zip
that holds one of them. Writes in DIR:
  disc.bin, disc.cue  2352-byte sectors without subchannel, every track in one file
  files/              every ISO 9660 file of the data track
  manifest.json       the source's name, tracks, volume, and each file's place, size and SHA-256
Only the standard library is used: the installer runs this file as it is.
"""
import argparse
import hashlib
import json
import pathlib
import re
import shutil
import struct
import sys
import tempfile
import zipfile
import zlib

RAW, USER = 2352, 2048
SYNC = b"\0" + b"\xff" * 10 + b"\0"
LONGEST = 100 * 60 * 75         # sectors: no CD holds more
KINDS = (".cue", ".mds", ".ccd", ".iso", ".bin", ".img", ".mdf")        # the order they are looked for in a folder or a .zip


class ImageError(Exception):
    """What is wrong with the image, in words for the player."""


class Track:
    """Sectors of one track in one file: `length` of them from byte `offset`, `stride` bytes apart.

    `gap` sectors of silence come before it that no file holds, and `index0` of its own sectors are before its INDEX 01."""

    def __init__(self, number, audio, path, offset, stride, length=0, gap=0, index0=0):
        self.number, self.audio, self.path, self.offset = number, audio, pathlib.Path(path), offset
        self.stride, self.length, self.gap, self.index0 = stride, length, gap, index0


def frames(text):
    m, s, f = (int(x) for x in text.split(":"))
    return (m * 60 + s) * 75 + f


def msf(n):
    return "%02d:%02d:%02d" % (n // 4500, n // 75 % 60, n % 75)


def sibling(path, name):
    """The file `name` next to `path`, whatever its case."""
    want = pathlib.PureWindowsPath(name).name.lower()
    for p in pathlib.Path(path).parent.iterdir():
        if p.name.lower() == want: return p
    raise ImageError(f'"{pathlib.PureWindowsPath(name).name}" is missing next to "{pathlib.Path(path).name}"')


def cue_text(path):
    b = pathlib.Path(path).read_bytes()
    try: return b.decode("utf-8-sig")
    except UnicodeDecodeError: return b.decode("cp1252", "replace")


def from_cue(path):
    tracks, file, start = [], None, {}
    for line in cue_text(path).splitlines():
        line = line.strip()
        if m := re.match(r'FILE\s+(?:"(.*)"|(\S+))\s+(\S+)', line, re.I):
            if m[3].upper() != "BINARY": raise ImageError(f"its tracks are {m[3]} files: .bin tracks are needed")
            file = sibling(path, m[1] or m[2])
        elif m := re.match(r"TRACK\s+(\d+)\s+(\S+)", line, re.I):
            mode = m[2].upper()
            if mode not in ("AUDIO", "MODE1/2352", "MODE1/2048"): raise ImageError(f"track {m[1]} is of an unknown type, {mode}")
            if file is None: raise ImageError("this .cue sheet names no file")
            tracks.append(Track(int(m[1]), mode == "AUDIO", file, None, USER if mode.endswith("2048") else RAW))
        elif m := re.match(r"PREGAP\s+(\S+)", line, re.I):
            tracks[-1].gap = frames(m[1])
        elif m := re.match(r"INDEX\s+(\d+)\s+(\S+)", line, re.I):
            start.setdefault(len(tracks) - 1, {})[int(m[1])] = frames(m[2])
    for i, t in enumerate(tracks):
        if 1 not in start.get(i, {}): raise ImageError(f"track {t.number} has no INDEX 01")
        first = start[i].get(0, start[i][1])
        t.index0 = start[i][1] - first
        # Sectors of one file may only change size between a 2048 data track and what follows it.
        same = i > 0 and tracks[i - 1].path == t.path
        t.offset = tracks[i - 1].offset + (first - prev_first) * tracks[i - 1].stride if same else first * t.stride
        if same: tracks[i - 1].length = first - prev_first
        t.length = (t.path.stat().st_size - t.offset) // t.stride
        prev_first = first
    if tracks:                      # LBA 0 is the first track's INDEX 01, whatever comes before it
        t = tracks[0]
        t.offset, t.length, t.gap, t.index0 = t.offset + t.index0 * t.stride, t.length - t.index0, 0, 0
    return tracks


def from_mds(path):
    b = pathlib.Path(path).read_bytes()
    if b[:16] != b"MEDIA DESCRIPTOR": raise ImageError("this .mds file is not an Alcohol image")
    mdf = sibling(path, pathlib.Path(path).stem + ".mdf")
    session = struct.unpack_from("<I", b, 0x50)[0]
    table, tracks, end = struct.unpack_from("<I", b, session + 20)[0], [], 0
    for i in range(b[session + 10]):
        o = table + i * 0x50
        if not 1 <= b[o + 4] <= 99: continue
        if b[o] not in (0xA9, 0xAA): raise ImageError(f"track {b[o + 4]} is of an unknown type, {b[o]:#x}")
        length = struct.unpack_from("<I", b, struct.unpack_from("<I", b, o + 0x0C)[0] + 4)[0]
        lba = struct.unpack_from("<I", b, o + 0x24)[0]
        tracks.append(Track(b[o + 4], b[o] == 0xA9, mdf, struct.unpack_from("<Q", b, o + 0x28)[0],
                            struct.unpack_from("<H", b, o + 0x10)[0], length, lba - end if tracks else 0))
        end = lba + length
    return tracks


def from_ccd(path):
    text, img = pathlib.Path(path).read_text(encoding="latin-1"), sibling(path, pathlib.Path(path).stem + ".img")
    entries = {}
    for block in re.split(r"(?m)^\[", text):
        if block.startswith("Entry"):
            keys = dict(re.findall(r"(?m)^(\w+)=(\S+)", block))
            entries[int(keys["Point"], 0)] = (int(keys["PLBA"]), int(keys["Control"], 0))
    numbers = sorted(n for n in entries if 1 <= n <= 99)
    if not numbers: raise ImageError("this .ccd file lists no track")
    tracks, total = [], img.stat().st_size // RAW
    for i, n in enumerate(numbers):
        lba, control = entries[n]
        end = entries[numbers[i + 1]][0] if i + 1 < len(numbers) else total
        tracks.append(Track(n, not control & 4, img, lba * RAW, RAW, end - lba))
    return tracks


def from_plain(path):
    """The data track alone: no music."""
    size = pathlib.Path(path).stat().st_size
    with open(path, "rb") as f: head = f.read(16)
    stride = RAW if head[:12] == SYNC else USER
    return [Track(1, False, path, 0, stride, size // stride)]


def find(folder):
    """The image among the files of a .zip."""
    found = [p for p in sorted(pathlib.Path(folder).rglob("*")) if p.suffix.lower() in KINDS]
    if not found: raise ImageError("there is no disc image in this archive")
    kind = min((p.suffix.lower() for p in found), key=KINDS.index)
    same = [p for p in found if p.suffix.lower() == kind]
    if kind == ".bin": same = [p for p in same if saturn(from_plain(p)[0])][:1] or same[:1]      # one track a file, without its .cue
    if len(same) > 1: raise ImageError("this archive holds several images: extract it, then choose the right one")
    return same[0]


def unzip(path, folder):
    with zipfile.ZipFile(path) as z:
        if any(i.flag_bits & 1 for i in z.infolist()): raise ImageError("this archive has a password: extract it first")
        members = []
        for i in z.infolist():
            parts = [p for p in i.filename.replace("\\", "/").split("/") if p]
            # macOS adds a "._" file for each one, of the same type
            if i.is_dir() or not parts or parts[-1].startswith("._") or pathlib.PurePath(parts[-1]).suffix.lower() not in KINDS: continue
            members.append((i, "/".join(parts[:-1]), re.sub(r'[<>:"|?*]', "_", parts[-1])))
        if sum(i.file_size for i, _, _ in members) > 3 * LONGEST * RAW: raise ImageError("this archive is too big for a CD")
        # Side by side when their names allow it: a .cue may name files of another folder. Else each folder keeps its own.
        apart = len({name.lower() for _, _, name in members}) < len(members)
        folders = sorted({f for _, f, _ in members})
        for i, f, name in members:
            to = pathlib.Path(folder, str(folders.index(f))) if apart else pathlib.Path(folder)
            to.mkdir(exist_ok=True)
            with z.open(i) as src, open(to / name, "wb") as dst: shutil.copyfileobj(src, dst, 1 << 20)


def described_by(path):
    """The description of the image `path` is the big file of, or a track of; None if there is none next to it."""
    for small in {".mdf": (".mds",), ".img": (".ccd",)}.get(path.suffix.lower(), ()) + (".cue",):
        if path.with_suffix(small).exists(): return path.with_suffix(small)
    for cue in sorted(path.parent.glob("*.cue")):
        named = re.findall(r'(?im)^\s*FILE\s+(?:"(.*)"|(\S+))\s', cue_text(cue))
        if path.name.lower() in (pathlib.PureWindowsPath(a or b).name.lower() for a, b in named): return cue
    return None


def saturn(track):
    """Whether the track starts as a Saturn disc does."""
    with open(track.path, "rb") as f:
        f.seek(track.offset + (0 if track.stride == USER else 16))
        return f.read(16) == b"SEGA SEGASATURN "


def tracks_of(path):
    path = pathlib.Path(path)
    if path.suffix.lower() in (".mdf", ".img", ".bin", ".iso"): path = described_by(path) or path
    kind = path.suffix.lower()
    if kind == ".mdf": raise ImageError("the .mds file of this image is needed too")
    reader = {".cue": from_cue, ".mds": from_mds, ".ccd": from_ccd, ".iso": from_plain, ".bin": from_plain, ".img": from_plain}.get(kind)
    if not reader: raise ImageError(f"{kind or 'this kind of'} files are not supported: use .cue/.bin, .mds/.mdf, .ccd/.img, .iso or .zip")
    try: tracks = reader(path)
    except (struct.error, IndexError, KeyError, ValueError) as e: raise ImageError(f'"{path.name}" cannot be read') from e
    if not tracks or tracks[0].audio: raise ImageError("this image has no data track")
    for t in tracks:
        if t.length <= t.index0 or t.gap < 0 or t.offset < 0 or not (t.stride == USER or t.stride >= RAW):
            raise ImageError(f"track {t.number} is empty or cut short: the image is incomplete")
    if not saturn(tracks[0]): raise ImageError("this is not a Sega Saturn disc")
    if sum(t.length for t in tracks) > LONGEST: raise ImageError("this image is too big for a CD")
    return tracks


def bcd(n): return n // 10 << 4 | n % 10


def raw_sector(user, lba):
    """A 2048-byte sector with its sync and header; its error codes are left zero, nothing here reads them."""
    m, s, f = (lba + 150) // 4500, (lba + 150) // 75 % 60, (lba + 150) % 75
    return SYNC + bytes((bcd(m), bcd(s), bcd(f), 1)) + user + bytes(288)


def walk(iso, lba, size, prefix=""):
    d, p = iso[lba * USER:lba * USER + size], 0
    while p < len(d):
        n = d[p]
        if not n: p = (p // USER + 1) * USER; continue
        r = d[p:p + n]; p += n
        name = r[33:33 + r[32]]
        if name in (b"\0", b"\1"): continue
        e = dict(path=prefix + name.decode("ascii", "replace").split(";")[0], lba=struct.unpack_from(">I", r, 6)[0],
                 size=struct.unpack_from(">I", r, 14)[0], dir=bool(r[25] & 2))
        yield e
        if e["dir"]: yield from walk(iso, e["lba"], e["size"], e["path"] + "/")


def copy(tracks, out, progress):
    """Write disc.bin and disc.cue; returns the data track's user bytes and the tracks' description."""
    if any((out / "disc.bin").resolve() == t.path.resolve() for t in tracks): raise ImageError("the image is in the folder to write to: choose another one")
    iso, cue, table, at, lba = bytearray(), ['FILE "disc.bin" BINARY'], [], 0, 0
    total = sum(t.length for t in tracks) or 1
    with open(out / "disc.bin", "wb") as dst:
        for t in tracks:
            cue.append("  TRACK %02d %s" % (t.number, "AUDIO" if t.audio else "MODE1/2352"))
            if t.gap: cue.append("    PREGAP " + msf(t.gap))
            if t.index0: cue.append("    INDEX 00 " + msf(at))
            cue.append("    INDEX 01 " + msf(at + t.index0))
            lba += t.gap
            digest = hashlib.sha256()
            with open(t.path, "rb") as src:
                src.seek(t.offset)
                done = 0
                while done < t.length:
                    n = min(512, t.length - done)
                    block = src.read(n * t.stride)
                    if len(block) < n * t.stride: raise ImageError(f"track {t.number} is cut short: the image is incomplete")
                    if t.stride == USER:
                        block = b"".join(raw_sector(block[i * USER:(i + 1) * USER], lba + done + i) for i in range(n))
                    elif t.stride != RAW:
                        block = b"".join(block[i * t.stride:i * t.stride + RAW] for i in range(n))
                    if not t.audio:
                        for i in range(n): iso += block[i * RAW + 16:i * RAW + 16 + USER]
                    dst.write(block); digest.update(block)
                    done += n
                    progress((at + done) / total)
            table.append(dict(number=t.number, mode="AUDIO" if t.audio else "MODE1", lba=lba + t.index0, length=t.length - t.index0,
                              bin_sector=at, sha256_2352=digest.hexdigest()))
            lba += t.length
            at += t.length
    (out / "disc.cue").write_text("\n".join(cue) + "\n", encoding="ascii")
    return bytes(iso), table


def prepare(image, out, files=True, progress=lambda part: None):
    """The whole job; returns the manifest. The image is only read."""
    image, out = pathlib.Path(image), pathlib.Path(out)
    if not image.exists(): raise ImageError(f'"{image}" does not exist')
    out.mkdir(parents=True, exist_ok=True)
    if image.suffix.lower() == ".zip":
        with tempfile.TemporaryDirectory(dir=out, prefix="zip-") as tmp:
            try: unzip(image, tmp)
            except (zipfile.BadZipFile, NotImplementedError, RuntimeError, zlib.error, EOFError) as e: raise ImageError(f"this .zip archive cannot be read: {e}") from e
            return finish(image, tracks_of(find(tmp)), out, files, progress)
    return finish(image, tracks_of(image), out, files, progress)


def is_music(entry): return re.fullmatch(r"CDDA\d+", entry["path"]) is not None       # an audio track, as the disc's directory lists it


def complete(entries, table):
    """Stops if the image is cut: the directory tells how long the data and each music are."""
    end = table[0]["length"] * USER
    if any(e["lba"] * USER + e["size"] > end for e in entries if not is_music(e)):
        raise ImageError("the data track is cut short: the image is incomplete")
    music, audio = sorted((e for e in entries if is_music(e)), key=lambda e: e["lba"]), [t for t in table if t["mode"] == "AUDIO"]
    if not audio: return            # the data alone, as an .iso has it
    if len(audio) < len(music): raise ImageError(f"there are {len(audio)} music tracks instead of {len(music)}: the image is incomplete")
    for t, e in zip(audio, music):
        if t["length"] < e["size"] // USER - 150: raise ImageError(f"track {t['number']} is cut short: the image is incomplete")


def finish(image, tracks, out, files, progress):
    iso, table = copy(tracks, out, progress)
    pvd = iso[16 * USER:17 * USER]
    if pvd[1:6] != b"CD001": raise ImageError("the data track cannot be read")
    text = lambda a, b: iso[a:b].decode("latin-1").strip()
    man = dict(source=image.name, product=text(0x20, 0x2A), version=text(0x2A, 0x30), date=text(0x30, 0x38), areas=text(0x40, 0x50),
               title=text(0x60, 0xD0), ip_sha256=hashlib.sha256(iso[:16 * USER]).hexdigest(), tracks=table,
               volume=dict(volume_id=pvd[40:72].decode("latin-1").strip(), blocks=struct.unpack_from(">I", pvd, 84)[0]), files=[])
    if files: (out / "files").mkdir(exist_ok=True)
    try: entries = list(walk(iso, struct.unpack_from(">I", pvd, 162)[0], struct.unpack_from(">I", pvd, 170)[0]))
    except (RecursionError, IndexError, struct.error) as e: raise ImageError("the disc's directory cannot be read") from e
    complete(entries, table)
    for e in entries:
        if not all(re.fullmatch(r"[A-Za-z0-9_!~$&'()@^{}\-][\w.!~$&'()@^{}\- ]*", part) for part in e["path"].split("/")):
            raise ImageError(f"unexpected file name on the disc: {e['path']!r}")
        target = out / "files" / e["path"]
        if e["dir"]:
            if files: target.mkdir(exist_ok=True)
        elif is_music(e): e["note"] = "outside data track (CD-DA)"
        else:
            data = iso[e["lba"] * USER:e["lba"] * USER + e["size"]]
            e["sha256"] = hashlib.sha256(data).hexdigest()
            if files: target.write_bytes(data)
        man["files"].append(e)
    (out / "manifest.json").write_text(json.dumps(man, indent=1), encoding="utf-8")
    return man


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("image")
    ap.add_argument("--out", required=True)
    ap.add_argument("--no-files", action="store_true")
    a = ap.parse_args()
    try: man = prepare(a.image, a.out, not a.no_files)
    except ImageError as e: sys.exit(f"error: {e}")
    print(f"{man['title']} | {man['product']} {man['version']} | {man['date']} | {man['areas']} | {len(man['tracks'])} tracks, {len(man['files'])} files")


if __name__ == "__main__":
    main()
