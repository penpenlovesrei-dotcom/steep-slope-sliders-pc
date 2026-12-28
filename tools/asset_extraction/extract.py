#!/usr/bin/env python3
"""Extract the pictures, textures, models, poses, sounds and course maps of Steep Slope Sliders.

    py -3 tools/asset_extraction/extract.py [all|inventory|pictures|textures|models|courses|animations|sounds|replays]
                                            [--files input/work/files] [--out assets] [--rider-scale] [NAME ...]

NAME limits the work to some files (COURSE7 or COURSE7.DAT). The output is game data: keep it out of version control
(assets/ is ignored). Nothing is read from anywhere but --files. Formats: documentation/FILE_FORMATS.md.
--rider-scale writes the riders at the size the game draws them on a course (table 060591BC of 0.BIN) instead of the
size stored in the file, which is 2.2 to 3.3 times larger.
"""
import argparse
import csv
import hashlib
import json
import pathlib
import struct
import sys
import wave
from collections import Counter

import numpy as np
from PIL import Image

import sss_formats as f


def parts(blocks):
    """[(first block, kind, object)] for a whole file; kind is picture, lot, map, poses, sound or raw."""
    out, i = [], 0
    if len(blocks) == 2 and len(blocks[0][1]) in (0x12, 0x32) and f.u32(blocks[0][1], 0) == f.SOUND_BASE:
        return [(0, "sound", f.sound_parts(blocks))]
    while i < len(blocks):
        n = len(blocks[i][1])
        if n == 0x14:
            p = f.Picture(blocks, i)
            out.append((i, "picture", p))
            i = p.next
        elif n in (12, 16):
            p = f.Lot(blocks, i)
            out.append((i, "lot", p))
            i = p.next
        else:
            kind, item = "raw", blocks[i][1]
            if i == 0 and len(blocks) > 1:
                kind, item = "map", f.CourseMap(item)
            elif n == f.POSES * f.POSE_SIZE:
                kind = "poses"
            out.append((i, kind, item))
            i += 1
    return out


def write_png(array, path):
    path.parent.mkdir(parents=True, exist_ok=True)
    Image.fromarray(array).save(path)


def textures(name, i, lot, out):
    folder = out / "textures" / name / ("lot%02d" % i)
    for t in lot.textures:
        if t.palette < lot.npal or t.bpp != 4:
            write_png(lot.image(t.index), folder / ("t%03d.png" % t.index))
    return folder


def sheet(lot, width=512):
    """All the textures of a lot on one picture."""
    x = y = high = 0
    spots = []
    for t in lot.textures:
        if t.palette >= lot.npal and t.bpp == 4:
            continue
        if x + t.width > width:
            x, y, high = 0, y + high + 1, 0
        spots.append((t.index, x, y))
        x, high = x + t.width + 1, max(high, t.height)
    if not spots:
        return None
    out = np.zeros((y + high, width, 4), np.uint8)
    for k, x, y in spots:
        a = lot.image(k)
        out[y:y + a.shape[0], x:x + a.shape[1]] = a
    return out


def write_obj(path, lot, placed, texture_folder, scale=1.0):
    """Wavefront OBJ. The game has y down and z forward: both are negated. Quads keep their four corners."""
    path.parent.mkdir(parents=True, exist_ok=True)
    back = "../" * (len(path.parts) - len(texture_folder.parts[:-3]) - 1)
    used, vertex, corner, normal = {}, 0, 0, 0
    with open(path, "w", newline="\n") as o:
        o.write("mtllib %s.mtl\n" % path.stem)
        for k, (node, r, t) in enumerate(placed):
            if not node.pdata:
                continue
            m = f.read_mesh(lot.model, node.pdata)
            p = (m.points @ r.T + t) * scale
            o.write("o node%03d\n" % k)
            for v in p:
                o.write("v %.4f %.4f %.4f\n" % (v[0], -v[1], -v[2]))
            for v in m.normals @ r.T:
                o.write("vn %.4f %.4f %.4f\n" % (v[0], -v[1], -v[2]))
            last = None
            for j, (face, a) in enumerate(zip(m.faces, m.attrs)):
                col = int(a["col"])
                key = "c%04X" % col if col & 0x8000 else "t%03d" % a["tex"]
                used[key] = col
                if key != last:
                    o.write("usemtl %s\n" % key)
                    last = key
                if key[0] == "t":
                    # VDP1 corners A B C D are the top left, top right, bottom right and bottom left of the texture
                    u = [0, 1, 1, 0]
                    v = [1, 1, 0, 0]
                    if a["dir"] & 0x10:
                        u = [1 - x for x in u]
                    if a["dir"] & 0x20:
                        v = [1 - x for x in v]
                    for x, y in zip(u, v):
                        o.write("vt %d %d\n" % (x, y))
                    o.write("f " + " ".join("%d/%d/%d" % (vertex + q + 1, corner + c + 1, normal + j + 1)
                                            for c, q in enumerate(face)) + "\n")
                    corner += 4
                else:
                    o.write("f " + " ".join("%d//%d" % (vertex + q + 1, normal + j + 1) for q in face) + "\n")
            vertex += len(p)
            normal += len(m.normals)
    with open(path.with_suffix(".mtl"), "w", newline="\n") as o:
        for key, col in sorted(used.items()):
            o.write("newmtl %s\n" % key)
            if key[0] == "t":
                image = "%stextures/%s/%s/%s.png" % (back, *texture_folder.parts[-2:], key)
                o.write("Kd 1 1 1\nmap_Kd %s\nmap_d %s\n" % (image, image))
            else:
                o.write("Kd %.4f %.4f %.4f\n" % tuple(((col >> s) & 31) / 31 for s in (0, 5, 10)))


def course_nodes(lot):
    """Course sections are not a hierarchy: 060112AC flattens them and each keeps its own position."""
    return [(n, f.rotation(n.angles), np.array(n.position)) for n in f.read_nodes(lot.model)]


def uses_scale(name):
    """The menu models are drawn by 060190D8, which applies the node scales; riders and course objects are not."""
    return name.startswith(("SELLOAD", "OS", "OPTFONT"))


def write_wave(path, layer, data, rate):
    raw = data[layer.start:layer.start + layer.end * layer.bits // 8]
    if layer.bits == 8:
        raw = (np.frombuffer(raw, np.int8).astype(np.int16) + 128).astype(np.uint8).tobytes()
    else:
        raw = np.frombuffer(raw[:len(raw) & ~1], ">i2").astype("<i2").tobytes()
    path.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(layer.bits // 8)
        w.setframerate(rate)
        w.writeframes(raw)
    return len(raw)


def sounds(name, items, out):
    """Samples to WAV, songs to JSON. A sample plays at 44100 Hz on its base note, so its rate comes from the notes the
    songs of the file ask for; without any, 44100 Hz is written."""
    notes = Counter()
    songs = []
    for s in (s for s in items if s.kind == 1):
        for k, (a, b) in enumerate(f.sequence_songs(s.data)):
            beat, tempo, events, _ = f.sequence_events(s.data[a:b])
            bank, program = {}, {}
            for e in events:
                if e.kind == "control" and e.a == 32:
                    bank[e.channel] = e.b
                elif e.kind == "program":
                    program[e.channel] = e.a
                elif e.kind == "note":
                    notes[bank.get(e.channel, 0), program.get(e.channel, 0), e.a] += 1
            songs.append({"bank": s.number, "song": k, "ticks_per_beat": beat, "tempo": tempo,
                          "events": [list(e) for e in events]})
    rows = []
    for s in (s for s in items if s.kind == 0):
        for v, (head, layers) in enumerate(f.tone_voices(s.data)):
            for n, l in enumerate(layers):
                asked = Counter({note: c for (b, p, note), c in notes.items()
                                 if b == s.number and p == v and l.low <= note <= l.high})
                note = asked.most_common(1)[0][0] if asked else l.base_note
                rate = max(1000, round(44100 * 2 ** ((note - l.base_note + l.fine / 256) / 12)))
                file = "bank%d_voice%02d_%d.wav" % (s.number, v, n)
                write_wave(out / "audio" / name / file, l, s.data, rate)
                digest = hashlib.sha1(s.data[l.start:l.start + l.end * l.bits // 8]).hexdigest()[:12]
                rows.append([name, s.number, v, n, l.low, l.high, l.base_note, l.fine, l.bits, l.loop, l.loop_start,
                             l.end, "%X" % l.start, sorted(asked), rate, digest, file])
    folder = out / "audio" / name
    folder.mkdir(parents=True, exist_ok=True)
    with open(folder / "songs.json", "w") as o:
        json.dump(songs, o)
    with open(folder / "samples.csv", "w", newline="") as o:
        w = csv.writer(o)
        w.writerow("file bank voice layer low high base_note fine bits loop loop_start end start notes rate sha1 wav".split())
        w.writerows(rows)
    return "%d samples, %d songs" % (len(rows), len(songs))


REPLAY_HEAD = ("course", "rider", "unknown_08", "minutes", "steps", "trick_points", "record_length")
REPLAY_RECORD = 0x230


def replay(b):
    head = dict(zip(REPLAY_HEAD, struct.unpack_from(">7I", b, 0)))
    count = f.u32(b, 0x2C)
    head["segments"] = [struct.unpack_from(">2I", b, 0x30 + 8 * k) for k in range(count // 2)]
    v = struct.unpack_from(">%dH" % head["record_length"], b, REPLAY_RECORD)
    head["buttons"] = [["%04X" % x, n] for x, n in zip(v[::2], v[1::2])]
    return head


def describe(kind, item, block):
    if kind == "picture":
        return "%d page(s), %d tiles of 16x16" % (len(item.names) // 0x1000, len(item.chars) // 256)
    if kind == "lot":
        s = "%d textures %s, %d palettes" % (item.ntex, dict(Counter("%d bits" % t.bpp for t in item.textures)), item.npal)
        if item.model:
            nodes = [n for n in f.read_nodes(item.model) if n.pdata]
            m = [f.read_mesh(item.model, n.pdata) for n in nodes]
            s += "; model: %d nodes, %d points, %d polygons" % (len(nodes), sum(len(x.points) for x in m),
                                                                 sum(len(x.faces) for x in m))
        return s
    if kind == "map":
        return "%d rows of 256 units, %d side limits, %d obstacles" % (len(item.layers[0]), len(item.limits), len(item.obstacles))
    if kind == "sound":
        return ", ".join("%s bank %d (%d bytes)" % (("tone", "sequence")[s.kind], s.number, s.size) for s in item)
    return "60 poses" if kind == "poses" else "%d bytes" % len(block)


def main():
    a = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    a.add_argument("what", nargs="?", default="all")
    a.add_argument("names", nargs="*")
    a.add_argument("--files", default="input/work/files")
    a.add_argument("--out", default="assets")
    a.add_argument("--rider-scale", action="store_true")
    o = a.parse_args()
    known = ("all", "inventory", "pictures", "textures", "models", "courses", "animations", "sounds", "replays")
    if o.what not in known:
        a.error("choose one of " + ", ".join(known))
    want = lambda k: o.what in ("all", k)
    out = pathlib.Path(o.out)
    names = {n.upper().split(".")[0] for n in o.names}
    inventory = []
    scales = f.rider_scales((pathlib.Path(o.files) / "0.BIN").read_bytes()) if o.rider_scale else {}
    for path in sorted(pathlib.Path(o.files).glob("*.DAT")):
        name = path.stem
        if names and name not in names:
            continue
        data = path.read_bytes()
        blocks = f.chunks(data)
        lots = {}
        for i, kind, item in parts(blocks):
            inventory.append([path.name, len(data), i, "%X" % blocks[i][0], kind, describe(kind, item, blocks[i][1])])
            if kind == "picture" and want("pictures"):
                write_png(item.rgba(), out / "textures" / "vdp2" / ("%s_%d.png" % (name, i) if i or len(blocks) > 4 else name + ".png"))
            elif kind == "lot":
                lots[i] = item
                folder = out / "textures" / name / ("lot%02d" % i)
                if want("textures"):
                    textures(name, i, item, out)
                    s = sheet(item)
                    if s is not None:
                        write_png(s, out / "textures" / "sheets" / ("%s_%02d.png" % (name, i)))
                if item.model and want("models"):
                    terrain = i == 1 and name.startswith(("COURSE", "HALFPIPE"))
                    placed = course_nodes(item) if terrain else f.place(item.model, scaled=uses_scale(name))
                    write_obj(out / "models" / name / ("%s_%02d.obj" % (name, i)), item, placed, folder,
                              scales.get(name, 1.0))
            elif kind == "map" and want("courses"):
                folder = out / "extracted" / "courses"
                folder.mkdir(parents=True, exist_ok=True)
                with open(folder / (name + ".json"), "w") as w:
                    json.dump({"length": item.value / 65536, "cell": f.CELL, "row": f.ROW,
                               "layers": [[{"base": r.base, "first": r.first, "heights": r.heights.tolist()} for r in l]
                                          for l in item.layers],
                               "limits": item.limits.tolist(), "obstacles": item.obstacles.tolist()}, w)
            elif kind == "poses" and want("animations"):
                folder = out / "animations"
                folder.mkdir(parents=True, exist_ok=True)
                nodes = f.read_nodes(lots[0].model)
                with open(folder / (name + ".json"), "w") as w:
                    json.dump([[{"node": k, "position": list(p[n.offset][0]), "angles": list(p[n.offset][1])}
                                for k, n in enumerate(nodes[:18])] for p in f.read_poses(item, nodes)], w)
            elif kind == "sound" and want("sounds"):
                print(name, sounds(name, item, out))
            elif kind == "raw" and name.startswith("PLAY") and want("replays"):
                folder = out / "extracted" / "replays"
                folder.mkdir(parents=True, exist_ok=True)
                with open(folder / (name + ".json"), "w") as w:
                    json.dump(replay(item), w, indent=1)
    if want("inventory"):
        folder = out / "extracted"
        folder.mkdir(parents=True, exist_ok=True)
        with open(folder / "inventory.csv", "w", newline="") as w:
            c = csv.writer(w)
            c.writerow(("file", "size", "block", "offset", "kind", "content"))
            c.writerows(inventory)
    print("%d blocks described" % len(inventory))
    return 0


if __name__ == "__main__":
    sys.exit(main())
