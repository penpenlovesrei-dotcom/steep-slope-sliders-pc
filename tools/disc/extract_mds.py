#!/usr/bin/env python3
"""Read an Alcohol MDS/MDF Saturn image (read-only) and produce a verified working copy.

Outputs in --out:
  manifest.json      hashes, track table, ISO9660 file list (name, lba, size, sha256)
  track01.iso        2048-byte user data of the data track
  disc.bin/disc.cue  2352-byte raw image without subchannel
  files/             every ISO9660 file
"""
import argparse, hashlib, json, pathlib, struct

def msf(lba):
    return "%02d:%02d:%02d" % (lba // 4500, lba // 75 % 60, lba % 75)

def sha(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while b := f.read(1 << 20):
            h.update(b)
    return h.hexdigest()

def parse_mds(b):
    assert b[:16] == b"MEDIA DESCRIPTOR", "not an MDS file"
    sess = struct.unpack_from("<I", b, 0x50)[0]
    end_lba = struct.unpack_from("<i", b, sess + 4)[0]
    nblk = b[sess + 10]
    tb = struct.unpack_from("<I", b, sess + 20)[0]
    tracks = []
    for i in range(nblk):
        o = tb + i * 0x50
        point = b[o + 4]
        if not 1 <= point <= 99:
            continue
        extra = struct.unpack_from("<I", b, o + 0x0C)[0]
        pregap, length = struct.unpack_from("<II", b, extra)
        tracks.append(dict(
            number=point, mode={0xA9: "AUDIO", 0xAA: "MODE1"}.get(b[o], hex(b[o])),
            stride=struct.unpack_from("<H", b, o + 0x10)[0],
            lba=struct.unpack_from("<I", b, o + 0x24)[0],
            offset=struct.unpack_from("<Q", b, o + 0x28)[0],
            pregap=pregap, length=length))
    return end_lba, tracks

def walk(iso, lba, size, prefix=""):
    d = iso[lba * 2048:lba * 2048 + size]
    p = 0
    while p < len(d):
        n = d[p]
        if n == 0:
            p = (p // 2048 + 1) * 2048
            continue
        r = d[p:p + n]
        p += n
        name = r[33:33 + r[32]]
        if name in (b"\0", b"\1"):
            continue
        e = dict(path=prefix + name.decode("ascii").split(";")[0],
                 lba=struct.unpack_from(">I", r, 6)[0], size=struct.unpack_from(">I", r, 14)[0],
                 dir=bool(r[25] & 2))
        yield e
        if e["dir"]:
            yield from walk(iso, e["lba"], e["size"], e["path"] + "/")

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("mds"); ap.add_argument("mdf"); ap.add_argument("--out", required=True)
    a = ap.parse_args()
    out = pathlib.Path(a.out); (out / "files").mkdir(parents=True, exist_ok=True)
    end_lba, tracks = parse_mds(pathlib.Path(a.mds).read_bytes())
    man = dict(source={p: sha(p) for p in (a.mds, a.mdf)}, end_lba=end_lba, tracks=tracks, checks=[])
    iso = bytearray(); cue = ['FILE "disc.bin" BINARY']; pos = 0
    with open(a.mdf, "rb") as f, open(out / "disc.bin", "wb") as bo:
        for i, t in enumerate(tracks):
            # Pregap sectors that the image does not store are reported, never invented.
            nxt = tracks[i + 1]["offset"] if i + 1 < len(tracks) else pathlib.Path(a.mdf).stat().st_size
            stored = (nxt - t["offset"]) // t["stride"]
            t["stored_sectors"] = stored
            t["bin_sector"] = pos
            cue.append("  TRACK %02d %s" % (t["number"], "MODE1/2352" if t["mode"] == "MODE1" else "AUDIO"))
            gap = t["lba"] - (tracks[i - 1]["lba"] + tracks[i - 1]["length"]) if i else 0
            if gap:
                cue.append("    PREGAP " + msf(gap))
            cue.append("    INDEX 01 " + msf(pos))
            f.seek(t["offset"]); bad = 0
            h = hashlib.sha256()
            for s in range(t["length"]):
                raw = f.read(t["stride"])[:2352]
                bo.write(raw); h.update(raw)
                if t["mode"] == "MODE1":
                    if raw[:12] != b"\0" + b"\xff" * 10 + b"\0" or raw[15] != 1:
                        bad += 1
                    m = lambda v: (v >> 4) * 10 + (v & 15)
                    if (m(raw[12]) * 60 + m(raw[13])) * 75 + m(raw[14]) - 150 != t["lba"] + s:
                        bad += 1
                    # EDC: CRC-32 poly 0x8001801B reflected, over bytes 0..2063
                    if edc(raw[:2064]) != struct.unpack_from("<I", raw, 2064)[0]:
                        bad += 1
                    iso += raw[16:2064]
            t["sha256_2352"] = h.hexdigest(); t["bad_sectors"] = bad
            pos += t["length"]
    (out / "disc.cue").write_text("\n".join(cue) + "\n")
    (out / "track01.iso").write_bytes(iso)
    pvd = iso[16 * 2048:17 * 2048]
    assert pvd[1:6] == b"CD001", "no ISO9660 volume"
    man["volume"] = dict(volume_id=pvd[40:72].decode("ascii").strip(), blocks=struct.unpack_from(">I", pvd, 84)[0])
    man["files"] = []
    for e in walk(iso, struct.unpack_from(">I", pvd, 162)[0], struct.unpack_from(">I", pvd, 170)[0]):
        tgt = out / "files" / e["path"]
        if e["dir"]:
            tgt.mkdir(exist_ok=True)
        elif (e["lba"] * 2048 + e["size"]) > len(iso):
            e["note"] = "outside data track (CD-DA)"
        else:
            data = bytes(iso[e["lba"] * 2048:e["lba"] * 2048 + e["size"]])
            tgt.write_bytes(data); e["sha256"] = hashlib.sha256(data).hexdigest()
            e["head"] = data[:16].hex()
        man["files"].append(e)
    (out / "manifest.json").write_text(json.dumps(man, indent=1))
    for t in tracks: print(t)
    print(man["volume"])
    for e in man["files"]: print("%-28s lba=%6d size=%9d %s %s" % (e["path"], e["lba"], e["size"], "DIR" if e["dir"] else "", e.get("head", e.get("note", ""))))

_T = []
for _i in range(256):
    _c = _i
    for _ in range(8):
        _c = (_c >> 1) ^ (0xD8018001 if _c & 1 else 0)
    _T.append(_c)
def edc(b):
    c = 0
    for x in b:
        c = (c >> 8) ^ _T[(c ^ x) & 255]
    return c

if __name__ == "__main__":
    main()
