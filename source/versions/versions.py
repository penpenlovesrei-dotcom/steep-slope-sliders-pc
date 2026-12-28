"""The three releases of the game: how to tell a disc's, and where the American release's addresses are in the others.

Only the standard library is used: the installer runs this file as it is.
"""
import bisect
import dataclasses
import hashlib
import pathlib
import re

HERE = pathlib.Path(__file__).resolve().parent


@dataclasses.dataclass(frozen=True)
class Version:
    id: str                 # also the suffix of its folders
    number: int             # SSS_VERSION
    name: str
    product: str            # IP.BIN's
    area: str
    folder: str             # of the working copy, in input/
    program: str            # SHA-256 of 0.BIN


VERSIONS = {v.id: v for v in (
    Version("us", 0, "US", "MK-81128", "U", "work", "d2bdbd6cdd45bb70a37e1d4f76624602cc251fa2a28fbecbfb0a17acc036a28e"),
    Version("eu", 1, "European", "MK-81128", "E", "europe", "af6de26d780f9554790902d1d74d53d9080d94a35c1095cc074f803e7c0616b3"),
    Version("jp", 2, "Japanese", "T-9112G", "J", "japan", "16a89da3d7c864c0e02202b3c7eaae6f20069270384794dd4836841c35f6b701"),
)}


def identify(program):
    """The version whose 0.BIN these bytes are, or None."""
    digest = hashlib.sha256(program).hexdigest()
    return next((v for v in VERSIONS.values() if v.program == digest), None)


class Moves:
    """moves_*.inc, as version.h reads it."""

    def __init__(self, version):
        self.id, self.rows = version, [(0x06004000, 0x060FFFFF, 0)]
        if version != "us":
            text = (HERE / f"moves_{version}.inc").read_text(encoding="ascii")
            self.rows = [(int(a, 16), int(b, 16), int(c, 16)) for a, b, c in re.findall(r"\{0x(\w+), 0x(\w+), (-?0x\w+)\}", text)]
        self.first = [r[0] for r in self.rows]

    def find(self, american):
        k = bisect.bisect_right(self.first, american) - 1
        return american + self.rows[k][2] if k >= 0 and american <= self.rows[k][1] else None

    def at(self, american):
        there = self.find(american)
        if there is None: raise KeyError(f"{american:08X} has no proven counterpart in the version {self.id}")
        return there


def patches(version):
    """[(address, bytes, used)]: the words the port changes, patches_*.inc; a row of 0 bytes holds the check of the disc's."""
    file = HERE / f"patches_{version}.inc"
    if not file.exists(): return []
    rows = re.findall(r"^\{(0x\w+), (\d), (0x\w+)\},$", file.read_text(encoding="ascii"), re.M)
    return [tuple(int(x, 0) for x in r) for r in rows]


# Functions the port has its own of, only in one release: source/game/eu_clock.cpp
REPLACES = {"eu": {0x0600AB38: "sss_time_text"}}
BASE = 0x06004000


def patched(program, version):
    """0.BIN's bytes as the port uses them."""
    out, check, want = bytearray(program), 0x811C9DC5, None
    for address, size, after in patches(version):         # FNV-1a of the words before they change
        if size == 0: want = after
        for byte in out[address - BASE:address - BASE + size]: check = ((check ^ byte) * 0x01000193) & 0xFFFFFFFF
    if check != want: raise ValueError("unexpected program: not the European release's")
    for address, size, after in patches(version):
        if size: out[address - BASE:address - BASE + size] = after.to_bytes(size, "big")
    return bytes(out)


def move_game(game, version, program, folder):
    """Turn game.toml, read by saturnrecomp.config for the American release, into `version`'s, whose 0.BIN is `program`."""
    module, moves = game.modules[0], Moves(version)
    module.file = str(program)
    if patches(version):
        out = pathlib.Path(folder, "0.BIN")
        data = patched(pathlib.Path(program).read_bytes(), version)
        if not out.exists() or out.read_bytes() != data: out.write_bytes(data)
        module.file = str(out)
    module.seeds = [t for s in module.seeds if (t := moves.find(s)) is not None]
    game.hooks = {k: [moves.at(a) for a in v] for k, v in game.hooks.items()}
    game.replaces = {k: {moves.at(a): s for a, s in v.items()} | REPLACES.get(version, {}) for k, v in game.replaces.items()}
    game.name = "Steep Slope Sliders (%s)" % {"us": "USA", "eu": "Europe", "jp": "Japan"}[version]
    return game
