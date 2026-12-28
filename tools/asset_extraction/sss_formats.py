"""Decoders for the data files of Steep Slope Sliders (Saturn, US).

Every multi-byte value on the disc is big-endian. The formats are described in documentation/FILE_FORMATS.md, with the
address of the game routine that reads each of them. This module contains no game data.
"""
import struct
from collections import namedtuple

import numpy as np

NO_PALETTE = 0xFFFF     # texture palette index of a 16-bit RGB texture (060131A8, 06013080)


class FormatError(ValueError):
    pass


def u16(b, p): return struct.unpack_from(">H", b, p)[0]
def s16(b, p): return struct.unpack_from(">h", b, p)[0]
def u32(b, p): return struct.unpack_from(">I", b, p)[0]
def s32(b, p): return struct.unpack_from(">i", b, p)[0]


# --- container -------------------------------------------------------------------------------------------------------

def chunks(b):
    """Split a file into its blocks, as 06005D48 does: u32 length, data, padding to 4 bytes. Returns [(offset, data)]."""
    out, p = [], 0
    while p < len(b):
        if p + 4 > len(b):
            raise FormatError("trailing bytes at %X" % p)
        n = u32(b, p)
        p += 4
        if p + n > len(b):
            raise FormatError("block at %X overruns the file" % (p - 4))
        out.append((p, b[p:p + n]))
        p += (n + 3) & ~3
    return out


# --- colours ---------------------------------------------------------------------------------------------------------

def rgb555(raw, transparent_zero=False):
    """Saturn 16-bit colours (bit 15 flag, then B5 G5 R5) to an (n, 4) RGBA array."""
    c = np.frombuffer(bytes(raw), ">u2").astype(np.uint32)
    out = np.empty((len(c), 4), np.uint8)
    for i, shift in enumerate((0, 5, 10)):
        v = (c >> shift) & 31
        out[:, i] = (v << 3) | (v >> 2)
    out[:, 3] = 255
    if transparent_zero:
        out[0, 3] = 0
    return out


# --- texture lot: header, texels, size table, palettes, palette index per texture -----------------------------------

Texture = namedtuple("Texture", "index width height bpp palette offset raw cmdsize")


class Lot:
    """A texture lot, with or without a model in front (060132B0 reads the first kind, 06013344 the second)."""

    def __init__(self, blocks, i):
        head = blocks[i][1]
        if len(head) == 16:
            self.model_size, self.ntex, self.npal, self.texbytes = struct.unpack(">4I", head)
            self.model = blocks[i + 1][1]
            self.model_offset = blocks[i + 1][0]
            if len(self.model) != self.model_size:
                raise FormatError("model size")
            i += 1
        elif len(head) == 12:
            self.ntex, self.npal, self.texbytes = struct.unpack(">3I", head)
            self.model = None
        else:
            raise FormatError("header length %d" % len(head))
        (self.texel_offset, self.texels), (self.table_offset, self.table), (_, pal), (_, index) = blocks[i + 1:i + 5]
        if (len(self.texels), len(self.table), len(pal), len(index)) != (
                self.texbytes, self.ntex * 8, self.npal * 32, self.ntex * 2):
            raise FormatError("texture lot sizes")
        self.next = i + 5
        self.palette_raw = pal
        self.palettes = [rgb555(pal[32 * k:32 * k + 32], True) for k in range(self.npal)]
        self.pal_index = struct.unpack(">%dH" % self.ntex, index)
        self.textures, p = [], 0
        for k in range(self.ntex):
            w, h, src, size = struct.unpack_from(">4H", self.table, 8 * k)
            pi = self.pal_index[k]
            bpp = 4 if pi <= 0x7FFF else 16 if pi == NO_PALETTE else 8      # 060131E6-06013200
            n = w * h * bpp // 8
            if p + n > len(self.texels):
                raise FormatError("texture %d overruns the lot" % k)
            self.textures.append(Texture(k, w, h, bpp, pi, p, self.texels[p:p + n], size))
            p += (n + 0x1F) & ~0x1F
        self.used = p

    def image(self, k, palette=None):
        """Texture k as an RGBA array. Texel 0 is transparent, as the VDP1 draws it."""
        t = self.textures[k]
        if t.bpp == 4:
            v = np.frombuffer(t.raw, np.uint8)
            v = np.stack([v >> 4, v & 15], 1).reshape(t.height, t.width)
            i = t.palette if palette is None else palette
            if i >= self.npal:
                raise FormatError("palette %d of %d" % (i, self.npal))
            return self.palettes[i][v]
        if t.bpp == 16:
            v = np.frombuffer(t.raw, ">u2").reshape(t.height, t.width)
            out = rgb555(t.raw).reshape(t.height, t.width, 4).copy()
            out[v < 0x8000, 3] = 0
            return out
        i = (t.palette & 0x7FFF) if palette is None else palette            # sixteen consecutive palettes
        full = rgb555(self.palette_raw[32 * i:32 * i + 512], True)
        v = np.frombuffer(t.raw, np.uint8).reshape(t.height, t.width)
        if v.max() >= len(full):
            raise FormatError("colour outside the palettes")
        return full[v]


# --- models ----------------------------------------------------------------------------------------------------------

Node = namedtuple("Node", "offset pdata position angles scale next child")
Mesh = namedtuple("Mesh", "offset points normals faces attrs")


def read_mesh(m, p):
    pt, npt, pl, npl, at = struct.unpack_from(">5I", m, p)
    if pt + 12 * npt > len(m) or pl + 20 * npl > len(m) or at + 12 * npl > len(m):
        raise FormatError("mesh table outside the model")
    points = np.frombuffer(m, ">i4", npt * 3, pt).reshape(-1, 3) / 65536.0
    poly = np.frombuffer(m, np.dtype([("n", ">i4", 3), ("v", ">u2", 4)]), npl, pl)
    attrs = np.frombuffer(m, np.dtype([("flag", "u1"), ("sort", "u1"), ("tex", ">u2"), ("mode", ">u2"), ("col", ">u2"),
                                       ("gour", ">u2"), ("dir", ">u2")]), npl, at)
    if npl and poly["v"].max() >= npt:
        raise FormatError("vertex index")
    return Mesh(p, points, poly["n"] / 65536.0, poly["v"].astype(int), attrs)


def read_nodes(m, root=0):
    """Nodes in the order of 06012938: a node, its child chain (+28), then its sibling chain (+24)."""
    out, stack, seen = [], [root], set()
    while stack:
        p = stack.pop()
        if p in seen or p + 0x2C > len(m) or p & 3:
            raise FormatError("node at %X" % p)
        seen.add(p)
        f = struct.unpack_from(">4i4h3i2I", m, p)
        n = Node(p, f[0], tuple(v / 65536.0 for v in f[1:4]), f[4:7], tuple(v / 65536.0 for v in f[8:11]), f[11], f[12])
        out.append(n)
        if n.next:
            stack.append(n.next)
        if n.child:
            stack.append(n.child)
    return out


# --- VDP2 pictures ---------------------------------------------------------------------------------------------------

class Picture:
    """A scroll-plane picture: header, pattern names, 256-colour characters of 16x16, palette (0600F6BC, 0600F764)."""

    def __init__(self, blocks, i):
        head, self.names, self.chars, self.palette = (b[1] for b in blocks[i:i + 4])
        self.offsets = [b[0] for b in blocks[i:i + 4]]
        if len(head) != 0x14 or len(self.palette) != 0x200 or len(self.names) not in (0x1000, 0x4000):
            raise FormatError("picture blocks")
        self.planes = tuple(head[:16])
        self.char_type, self.pattern_type = u16(head, 16), u16(head, 18)
        if self.char_type != 0x11 or self.pattern_type != 0x8000:
            raise FormatError("picture type %04X %04X" % (self.char_type, self.pattern_type))
        self.next = i + 4

    def tile_numbers(self):
        """(pages, 32, 32) arrays: tile index inside the character block, and the high word of each name.

        In the high word, bit 15 flips the tile vertically and bit 14 horizontally; the files use no other bit."""
        v = np.frombuffer(self.names, ">u4").reshape(-1, 32, 32)
        low = v & 0x7FFF
        if (low & 7).any():
            raise FormatError("character number not a multiple of 8")
        return (low >> 3).astype(int), (v >> 16).astype(int)

    def indices(self):
        """Colour numbers of the whole plane: 512x512 for one page, 1024x1024 for four."""
        tile, high = self.tile_numbers()
        if (high & 0x3FFF).any():
            raise FormatError("palette or priority bits used")
        count = len(self.chars) // 256
        # a 16x16 character is four 8x8 cells: top left, top right, bottom left, bottom right
        c = np.frombuffer(self.chars, np.uint8, count * 256).reshape(count, 2, 2, 8, 8)
        c = c.transpose(0, 1, 3, 2, 4).reshape(count, 16, 16)
        if tile.max() >= count:
            raise FormatError("tile %d of %d" % (tile.max(), count))
        cells = c[tile]
        vertical, horizontal = (high & 0x8000) != 0, (high & 0x4000) != 0
        cells[vertical] = cells[vertical][:, ::-1]
        cells[horizontal] = cells[horizontal][:, :, ::-1]
        pages = cells.transpose(0, 1, 3, 2, 4).reshape(-1, 512, 512)
        if len(pages) == 1:
            return pages[0]
        return np.concatenate([np.concatenate(pages[0:2], 1), np.concatenate(pages[2:4], 1)], 0)

    def rgba(self):
        return rgb555(self.palette, True)[self.indices()]




# --- course collision data (first block of COURSE*.DAT and HALFPIPE.DAT) ---------------------------------------------

Row = namedtuple("Row", "base first heights")       # heights: (columns, 8) array of s16
CELL = 32                                           # width of a height cell, in world units
ROW = 256                                           # length of a row (eight cells) along z


class CourseMap:
    """Two height maps, the side limits and the round obstacles (060155AC; read by 060144E0, 060152EC, 060149E0)."""

    def __init__(self, b):
        n, p = u32(b, 0), 4
        self.layers = [[], []]
        for _ in range(n):
            base, first, last = s32(b, p), s16(b, p + 4), s16(b, p + 6)
            p += 8
            p = self._row(b, p, 0, base / 65536.0, first, last)
        for k in range(n):
            first, last = s16(b, p), s16(b, p + 2)
            p += 4
            p = self._row(b, p, 1, self.layers[0][k].base, first, last)
        self.value, count = u32(b, p), u32(b, p + 4)
        p += 8
        self.limits = np.frombuffer(b, ">i2", count * 4, p).reshape(count, 4)
        p += 8 * count
        obstacles = []
        while True:
            entry = struct.unpack_from(">4h", b, p)
            p += 8
            if entry[2] == 0:
                self.terminator = entry
                break
            obstacles.append(entry)
        self.obstacles = np.array(obstacles, int).reshape(-1, 4)
        self.end, self.size = p, len(b)

    def _row(self, b, p, layer, base, first, last):
        n = last - first + 1
        if n < 0 or p + 16 * n > len(b):
            raise FormatError("height row")
        self.layers[layer].append(Row(base, first, np.frombuffer(b, ">i2", n * 8, p).reshape(n, 8)))
        return p + 16 * n

    def height(self, x, z, layer=0):
        """Ground height, by the quadratic B-spline of 060144E0. None outside the map."""
        x, z, total = x - 16, z - 16, 0.0
        i, j = int(np.floor(x / CELL)), int(np.floor(z / CELL))
        tx, tz = x / CELL - i, z / CELL - j
        weight = lambda t: ((1 - t) ** 2 / 2, 1 - t * t / 2 - (1 - t) ** 2 / 2, t * t / 2)
        for dj, wz in enumerate(weight(tz)):
            r, sub = divmod(j + dj, 8)
            if not 0 <= r < len(self.layers[layer]):
                return None
            row = self.layers[layer][r]
            for di, wx in enumerate(weight(tx)):
                c = i + di - row.first
                if not 0 <= c < len(row.heights):
                    return None
                total += wx * wz * (row.base + row.heights[c, sub] / 16.0)
        return total + (2.0 if layer else 0.0)


# --- what the game changes in a model after loading it ---------------------------------------------------------------

def relocate(lot, address, texture_base, palette_base):
    """The model block as it stands in work RAM after 06013150 (pointers) and 06013080 (attributes)."""
    m = bytearray(lot.model)

    def add(p):
        struct.pack_into(">I", m, p, (u32(m, p) + address) & 0xFFFFFFFF)

    done = set()
    for node in read_nodes(lot.model):
        for p in (0, 0x24, 0x28):
            if u32(lot.model, node.offset + p):
                add(node.offset + p)
        if not node.pdata or node.pdata in done:
            continue
        done.add(node.pdata)
        _, _, _, count, attrs = struct.unpack_from(">5I", lot.model, node.pdata)
        for p in (0, 8, 16):
            add(node.pdata + p)
        for a in range(attrs, attrs + 12 * count, 12):
            m[a + 1] &= 0xBF
            mode, colour = u16(m, a + 4) | 0x1080, u16(m, a + 6)
            if not colour & 0x8000:
                index = lot.pal_index[u16(m, a + 2)]
                if index != NO_PALETTE:
                    mode &= 0xFFD7
                    colour = ((index + palette_base) << 4) & 0xFFFF
                struct.pack_into(">H", m, a + 2, u16(m, a + 2) + texture_base)
            struct.pack_into(">2H", m, a + 4, mode, colour)
    return bytes(m)


# --- sound banks -----------------------------------------------------------------------------------------------------

SoundPart = namedtuple("SoundPart", "kind number address size data")
Layer = namedtuple("Layer", "low high start bits loop loop_start end base_note fine raw")
SOUND_BASE = 0xB000         # address of the second block in sound RAM (06013E84 copies it to 25A0B000)


def sound_parts(blocks):
    """Split a sound file by its area map: kind 0 = tone bank, 1 = sequence bank; address in sound RAM."""
    head, body = blocks[0][1], blocks[1][1]
    out, p = [], 0
    while u16(head, p) != 0xFFFF:
        kind, address, size = head[p], u32(head, p) & 0xFFFFFF, u32(head, p + 4)
        data = body[address - SOUND_BASE:address - SOUND_BASE + size]
        if len(data) != size:
            raise FormatError("sound part outside the block")
        out.append(SoundPart(kind >> 4, kind & 15, address, size, data))
        p += 8
    return out


def tone_voices(d):
    """Voices of a tone bank: [(4 header bytes, [Layer])]. Layer bytes 2 to 21 are SCSP slot registers 0 to 13h."""
    count = (u16(d, 0) - 8) // 2
    voices = []
    for k in range(count):
        p = u16(d, 8 + 2 * k)
        layers = []
        for n in range(struct.unpack_from(">b", d, p + 2)[0] + 1):
            q = p + 4 + 32 * n
            r = d[q:q + 32]
            layers.append(Layer(r[0], r[1], u32(r, 2) & 0xFFFFF, 8 if r[3] & 0x10 else 16, (r[3] >> 5) & 3,
                                u16(r, 6), u16(r, 8), r[25], struct.unpack(">b", r[26:27])[0], r))
        voices.append((d[p:p + 4], layers))
    return voices


def sequence_songs(d):
    """Offsets of the songs of a sequence bank: [(start, end)]."""
    count = u16(d, 0)
    starts = [u32(d, 2 + 4 * k) for k in range(count)]
    return list(zip(starts, starts[1:] + [len(d)]))


Event = namedtuple("Event", "time kind channel a b gate")


def sequence_events(d):
    """Decode one song. Returns (ticks per beat, [(ticks, microseconds per beat)], [Event], bytes used)."""
    resolution, tempos, start, _ = struct.unpack_from(">4H", d, 0)
    tempo = [struct.unpack_from(">2I", d, 8 + 8 * k) for k in range(tempos)]
    out, now, gate, delta = [], 0, 0, 0

    def run(p, stop):
        nonlocal now, gate, delta
        done = 0
        while stop is None or done < stop:
            done += 1
            s = d[p]
            if s < 0x80:                                    # note: bit 5 adds 256 to the delay, bit 6 to the gate
                now += delta + d[p + 4] + (256 if s & 0x20 else 0)
                out.append(Event(now, "note", s & 31, d[p + 1], d[p + 2], gate + d[p + 3] + (256 if s & 0x40 else 0)))
                gate = delta = 0
                p += 5
            elif s == 0x81:                                 # repeat earlier events: offset from the data, count
                run(start + u16(d, p + 1), d[p + 3])
                p += 4
            elif s == 0x82:
                now += delta + d[p + 1]
                delta = 0
                out.append(Event(now, "loop", 0, 0, 0, 0))
                p += 2
            elif s == 0x83:
                return p + 1
            elif 0x88 <= s <= 0x8B:
                gate += (0x200, 0x800, 0x1000, 0x2000)[s - 0x88]
                p += 1
            elif 0x8C <= s <= 0x8F:
                delta += (0x100, 0x200, 0x800, 0x1000)[s - 0x8C]
                p += 1
            elif 0xA0 <= s < 0xC0:                          # poly pressure, control change
                now += delta + d[p + 3]
                delta = 0
                out.append(Event(now, "control" if s >= 0xB0 else "pressure", s & 15, d[p + 1], d[p + 2], 0))
                p += 4
            elif 0xC0 <= s < 0xF0:                          # program, channel pressure, pitch bend
                now += delta + d[p + 2]
                delta = 0
                out.append(Event(now, ("program", "pressure", "bend")[(s >> 4) - 12], s & 15, d[p + 1], 0, 0))
                p += 3
            else:
                raise FormatError("event %02X at %X" % (s, p))
        return p

    used = run(start, None)
    return resolution, tempo, out, used


# --- placing the parts of a model ------------------------------------------------------------------------------------

def rotation(angles):
    """Rz * Ry * Rx for three 16-bit angles given in the order X, Y, Z (65536 = one turn), as 060125C8 applies them."""
    (sx, cx), (sy, cy), (sz, cz) = ((np.sin(a * np.pi / 32768), np.cos(a * np.pi / 32768)) for a in angles)
    rx = np.array([[1, 0, 0], [0, cx, -sx], [0, sx, cx]])
    ry = np.array([[cy, 0, sy], [0, 1, 0], [-sy, 0, cy]])
    rz = np.array([[cz, -sz, 0], [sz, cz, 0], [0, 0, 1]])
    return rz @ ry @ rx


def place(m, root=0, pose=None, scaled=False):
    """[(node, 3x3 matrix, translation)] in drawing order of 060125C8: the child chain hangs from the matrix in force
    before the node, and the +24 chain accumulates. pose maps a node offset to (position, angles). The menus draw with
    060190D8, which does the same and also applies the scales (scaled=True); 060125C8 ignores them."""
    nodes = {n.offset: n for n in read_nodes(m, root)}
    out = []

    def walk(p, r, t):
        while p:
            n = nodes[p - 1]
            if n.child:
                walk(n.child + 1, r, t)
            position, angles = pose.get(n.offset, (n.position, n.angles)) if pose else (n.position, n.angles)
            t = t + r @ np.array(position)
            r = r @ rotation(angles)
            if scaled:
                r = r * np.array(n.scale)
            out.append((n, r, t))
            p = n.next + 1 if n.next else 0

    walk(root + 1, np.eye(3), np.zeros(3))
    return out


PROGRAM_BASE = 0x06004000       # address of 0.BIN
FILE_NAMES = 0x0606BCB0         # file names, 9 bytes each
RIDER_FILES = 0x0606C158        # two file numbers per rider
RIDER_SCALES = 0x060591BC       # 16.16 scale of riders 0 to 11
HIDDEN_SCALE = 0x0601277E       # 16-bit scale shared by riders 12 to 16


def rider_scales(program):
    """{file name without extension: scale} from 0.BIN. 06012658 applies this uniform scale to the whole rider before
    060125C8 draws it. ALIEN*, GIRL* and BOARDER7/8, GOOFY7/8 hold the same models but belong to different riders."""
    out = {}
    for rider in range(17):
        scale = u32(program, RIDER_SCALES - PROGRAM_BASE + 4 * rider) if rider < 12 else u16(program, HIDDEN_SCALE - PROGRAM_BASE)
        for k in range(2):
            p = FILE_NAMES - PROGRAM_BASE + 9 * u32(program, RIDER_FILES - PROGRAM_BASE + 8 * rider + 4 * k)
            out[program[p:p + 9].split(b"\0")[0].decode("ascii")] = scale / 65536.0
    return out


POSES, POSE_SIZE = 60, 132


def read_poses(b, nodes):
    """The 60 poses of a rider file (7920 bytes): 18 x 3 angles, position of the fourth node, position of the root
    (06012140). Returns one {node offset: (position, angles)} per pose."""
    if len(b) != POSES * POSE_SIZE:
        raise FormatError("pose block")
    out = []
    for k in range(POSES):
        p, pose = k * POSE_SIZE, {}
        for i, n in enumerate(nodes[:18]):
            pose[n.offset] = [n.position, struct.unpack_from(">3h", b, p + 6 * i)]
        for i, at in ((3, 0x6C), (0, 0x78)):
            if i < len(nodes):
                pose[nodes[i].offset][0] = tuple(v / 65536.0 for v in struct.unpack_from(">3i", b, p + at))
        out.append(pose)
    return out
