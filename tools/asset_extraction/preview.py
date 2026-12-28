#!/usr/bin/env python3
"""Draw a model of a data file, to judge a decoder by eye.

    py -3 tools/asset_extraction/preview.py FILE.DAT OUT.png [--lot 0] [--yaw 30] [--pitch 15] [--size 480]
                                            [--pose N] [--terrain] [--scaled] [--nodes A:B] [--centre X,Y,Z --reach R]

Orthographic view with a depth buffer. The picture is game data: write it under assets/ or logs/.
"""
import argparse
import sys

import numpy as np
from PIL import Image

import sss_formats as f


def draw(lot, placed, yaw, pitch, size, centre=None, reach=None, background=(70, 80, 100)):
    a, b = np.radians(yaw), np.radians(pitch)       # a positive pitch looks from above
    view = (np.array([[1, 0, 0], [0, np.cos(b), -np.sin(b)], [0, np.sin(b), np.cos(b)]])
            @ np.array([[np.cos(a), 0, -np.sin(a)], [0, 1, 0], [np.sin(a), 0, np.cos(a)]]))
    meshes = []
    for node, r, t in placed:
        if node.pdata:
            m = f.read_mesh(lot.model, node.pdata)
            meshes.append((m, (m.points @ r.T + t) @ view.T))
    everything = np.concatenate([p for _, p in meshes])
    low, high = everything.min(0), everything.max(0)
    middle = (low + high) / 2 if centre is None else view @ np.array(centre)
    scale = size * 0.94 / (max(high[:2] - low[:2]) if reach is None else 2 * reach)
    image = np.empty((size, size, 3), np.uint8)
    image[:] = background
    depth = np.full((size, size), np.inf)
    cache = {}
    for m, p in meshes:
        q = np.empty_like(p)
        q[:, :2] = (p[:, :2] - middle[:2]) * scale + size / 2
        q[:, 2] = p[:, 2]
        for face, at in zip(m.faces, m.attrs):
            v = q[face]
            if v[:, 0].max() < 0 or v[:, 1].max() < 0 or v[:, 0].min() >= size or v[:, 1].min() >= size:
                continue
            col, tex = int(at["col"]), None
            if not col & 0x8000:
                key = int(at["tex"])
                if key not in cache:
                    cache[key] = lot.image(key)
                tex = cache[key]
                h, w = tex.shape[:2]
                uv = np.array([[0, 0], [w, 0], [w, h], [0, h]], float)
                if at["dir"] & 0x10:
                    uv[:, 0] = w - uv[:, 0]
                if at["dir"] & 0x20:
                    uv[:, 1] = h - uv[:, 1]
            for tri in ((0, 1, 2), (0, 2, 3)):
                (x0, y0, z0), (x1, y1, z1), (x2, y2, z2) = v[list(tri)]
                area = (x1 - x0) * (y2 - y0) - (x2 - x0) * (y1 - y0)
                if abs(area) < 1e-6 or (area > 0 and not at["flag"]):       # front faces turn anticlockwise
                    continue
                xa, xb = max(int(min(x0, x1, x2)), 0), min(int(max(x0, x1, x2)) + 2, size)
                ya, yb = max(int(min(y0, y1, y2)), 0), min(int(max(y0, y1, y2)) + 2, size)
                if xa >= xb or ya >= yb:
                    continue
                gx, gy = np.meshgrid(np.arange(xa, xb) + 0.5, np.arange(ya, yb) + 0.5)
                w1 = ((gx - x0) * (y2 - y0) - (x2 - x0) * (gy - y0)) / area
                w2 = ((x1 - x0) * (gy - y0) - (gx - x0) * (y1 - y0)) / area
                inside = (w1 >= -1e-3) & (w2 >= -1e-3) & (w1 + w2 <= 1.001)
                z = z0 + w1 * (z1 - z0) + w2 * (z2 - z0)
                inside &= z < depth[ya:yb, xa:xb]
                if not inside.any():
                    continue
                if tex is None:
                    rgb = np.array([((col >> s) & 31) * 255 // 31 for s in (0, 5, 10)], np.uint8)
                else:
                    c = uv[list(tri)]
                    tu = c[0, 0] + w1 * (c[1, 0] - c[0, 0]) + w2 * (c[2, 0] - c[0, 0])
                    tv = c[0, 1] + w1 * (c[1, 1] - c[0, 1]) + w2 * (c[2, 1] - c[0, 1])
                    rgba = tex[np.clip(tv.astype(int), 0, h - 1), np.clip(tu.astype(int), 0, w - 1)]
                    inside &= rgba[..., 3] > 0
                    rgb = rgba[inside][:, :3]
                image[ya:yb, xa:xb][inside] = rgb
                depth[ya:yb, xa:xb][inside] = z[inside]
    return image


def load(path, index, terrain=False, pose=None, scaled=False):
    blocks = f.chunks(open(path, "rb").read())
    lot = f.Lot(blocks, index)
    nodes = f.read_nodes(lot.model)
    if terrain:
        return lot, [(n, f.rotation(n.angles), np.array(n.position)) for n in nodes]
    table = f.read_poses(blocks[-1][1], nodes)[pose] if pose is not None else None
    return lot, f.place(lot.model, 0, table, scaled)


def main():
    a = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    a.add_argument("file")
    a.add_argument("out")
    a.add_argument("--lot", type=int, default=0)
    a.add_argument("--yaw", type=float, default=30)
    a.add_argument("--pitch", type=float, default=15)
    a.add_argument("--size", type=int, default=480)
    a.add_argument("--pose", type=int)
    a.add_argument("--terrain", action="store_true")
    a.add_argument("--scaled", action="store_true", help="apply the node scales, as the menus do")
    a.add_argument("--nodes")
    a.add_argument("--centre")
    a.add_argument("--reach", type=float)
    o = a.parse_args()
    lot, placed = load(o.file, o.lot, o.terrain, o.pose, o.scaled)
    if o.nodes:
        first, last = o.nodes.split(":")
        placed = placed[int(first):int(last)]
    centre = [float(v) for v in o.centre.split(",")] if o.centre else None
    Image.fromarray(draw(lot, placed, o.yaw, o.pitch, o.size, centre, o.reach)).save(o.out)


if __name__ == "__main__":
    sys.exit(main())
