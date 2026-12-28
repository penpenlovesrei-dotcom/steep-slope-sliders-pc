"""Build and run cdrom_test, compare with input/work/manifest.json (the MDS table) and disc.bin."""
import json, os, pathlib, subprocess, tempfile
R = pathlib.Path(__file__).resolve().parents[2]; W = R / "input/work"; GPP = os.environ.get("SSS_MINGW", r"C:\msys64\mingw64") + r"\bin\g++.exe"
def test_cdrom():
    env = dict(os.environ, PATH=os.environ.get("SSS_MINGW", r"C:\msys64\mingw64") + r"\bin;" + os.environ["PATH"])
    with tempfile.TemporaryDirectory() as d:
        exe = os.path.join(d, "t.exe"); rt = R / "source/runtime"
        subprocess.run([GPP, "-std=c++20", "-O1", "-I", rt / "include", "-I", rt / "src/machine", R / "tests/unit/cdrom_test.cpp",
                        rt / "src/machine/cdrom.cpp", "-o", exe], check=True, env=env)
        out = subprocess.run([exe, W / "disc.cue"], capture_output=True, text=True, check=True, env=env).stdout.splitlines()
    man = json.loads((W / "manifest.json").read_text())
    with open(W / "disc.bin", "rb") as f:
        for t, line in zip(man["tracks"], out, strict=False):
            f.seek((t["bin_sector"] + 1000) * 2352); h = 2166136261
            for b in f.read(2352): h = ((h ^ b) * 16777619) & 0xFFFFFFFF
            assert line == "%d %d %d 1 %08x" % (t["number"], t["lba"] + 150, t["mode"] == "AUDIO", h), (line, t)
    assert out[12] == "gap 1 0" and out[13] == "leadout %d" % (man["end_lba"] + 150), out[12:]
if __name__ == "__main__": test_cdrom(); print("cdrom: 12 tracks, pregap and lead-out agree with the MDS")
