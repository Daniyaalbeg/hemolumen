"""End-to-end checks using a fresh home and the verified X-T3 RAW."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

from PIL import Image, ImageChops, ImageStat


def main(app, raw, root):
    def run(*args, ok=True):
        result = subprocess.run([app, *args], env=dict(os.environ, HEMOLUMEN_HOME=str(root / "home")),
                                stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, timeout=60)
        if (result.returncode == 0) != ok:
            raise SystemExit(f"{args}: {result.stdout} {result.stderr}")
        return result.stdout

    def render(name):
        dst = root / name
        run("render", raw, "--size", "480", "-o", dst)
        with Image.open(dst) as image:
            return image.convert("RGB")

    # This exact file length also matches an old camera known to LibRaw.
    ramp = root / "ramp.raw"
    ramp.write_bytes(bytes(480 * 320 * 3))
    ramp.with_suffix(".size").write_text("480 320")
    run("render", ramp, "-o", root / "ramp.jpg")
    with Image.open(root / "ramp.jpg") as im:
        assert im.size == (480, 320)
    before = render("before.jpg")
    file = root / "layers.json"
    for bad in ([{"kind": "brush", "points": [{"x": -1, "y": 1}]}],
                [{"kind": "unknown"}], [{"kind": "linear"}] * 9):
        file.write_text(json.dumps(bad))
        run("set", raw, "--masks", file, ok=False)
    layers = [{"kind": "brush", "exposure": 1.2, "points": [{"x": .2, "y": .5}, {"x": .7, "y": .5}]},
              {"kind": "radial", "exposure": 1}, {"kind": "linear", "warmth": 50},
              {"kind": "luminosity", "saturation": -80, "low": 30, "high": 80}]
    file.write_text(json.dumps(layers))
    run("set", raw, "--masks", file, "--dry-run")
    assert json.loads(run("masks", raw)) == []
    run("set", raw, "--masks", file)
    saved = json.loads(run("masks", raw, "--json"))["masks"]
    assert len(saved) == 4 and len(saved[0]["points"]) == 2
    after = render("after.jpg")
    assert max(ImageStat.Stat(ImageChops.difference(before, after)).mean) > 3
    for kind, profile, bits, label in (("jpeg", "srgb", 8, "sRGB"), ("png", "srgb", 16, "sRGB"),
                                        ("tiff", "adobe-rgb", 16, "Adobe RGB"), ("heif", "p3", 8, "Display P3")):
        args = ["export", raw, "--to", root, "--size", "480", "--format", kind, "--profile", profile, "--json"]
        path = Path(json.loads(run(*args, "--metadata"))["files"][0]["file"])
        info = subprocess.check_output(["sips", "-g", "profile", "-g", "model", "-g", "bitsPerSample", path], text=True)
        assert f"bitsPerSample: {bits}" in info and label in info and "X-T3" in info, info
        if kind == "png":
            with Image.open(path) as im:
                assert im.size == after.size
                assert max(ImageStat.Stat(ImageChops.difference(after, im.convert("RGB"))).mean) < 5
        if kind == "jpeg":
            with Image.open(path) as im:
                assert 34853 not in im.getexif() and im.getexif().get_ifd(34665)[34855] == 160
            other = Path(json.loads(run(*args))["files"][0]["file"])
            assert path != other
            with Image.open(other) as im:
                assert 272 not in im.getexif() and 34855 not in im.getexif().get_ifd(34665)
    # The same original and settings should be reproducible after CLI restart.
    run("undo")
    assert json.loads(run("masks", raw)) == []
    assert ImageChops.difference(before, render("undo.jpg")).getbbox() is None
    print("Mask persistence, undo, export formats, profiles, privacy and collision checks passed.")


if __name__ == "__main__":
    with tempfile.TemporaryDirectory(prefix="hl-export-") as tmp:
        main(Path(sys.argv[1]).resolve(), Path(sys.argv[2]).resolve(), Path(tmp))
