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
    delivery = root / "website.json"
    publish = ["export", raw, "--to", root, "--json", "--resume"]
    marked = json.loads(run(*publish, "--name", "Test-{index}-{name}", "--watermark", "© Studio",
                            "--size", "480", "--format", "png", "--save-settings", delivery))
    target = Path(marked["files"][0]["file"])
    assert target.name == f"Test-0001-{raw.stem}.png"
    again = [*publish, "--settings", delivery]
    assert json.loads(run(*again))["reused"] == 1
    unmarked = json.loads(run(*publish, "--format", "png", "--size", "480"))
    with Image.open(target) as stamped, Image.open(unmarked["files"][0]["file"]) as plain:
        box = ImageChops.difference(stamped.convert("RGB"), plain.convert("RGB")).getbbox()
        assert box and box[0] > stamped.width / 2 and box[1] > stamped.height * .8, box
    original = target.read_bytes()
    changed = original[:-1] + bytes([original[-1] ^ 1])
    target.write_bytes(changed)
    assert json.loads(run(*again))["reused"] == 0 and target.read_bytes() == changed
    run(*publish, "--name", "../bad", ok=False)
    run(*publish, "--save-settings", delivery, ok=False)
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
    assert json.loads(run(*again))["reused"] == 0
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
    # Decode the actual profile-tagged samples back to extended linear sRGB.
    # A writer that merely converts a clipped sRGB frame cannot pass this check.
    run("set", raw, "saturation=80")
    for profile in ("p3", "adobe-rgb"):
        exported = json.loads(run("export", raw, "--to", root, "--size", "384", "--format", "png",
                                  "--profile", profile, "--json"))
        with Image.open(exported["files"][0]["file"]) as image:
            assert image.info["icc_profile"]
            outside = 0
            values = [c / 255 for c in range(256)]
            if profile == "p3":
                lut = [x / 12.92 if x <= .04045 else ((x + .055) / 1.055) ** 2.4 for x in values]
            else:
                lut = [x ** (563 / 256) for x in values]
            pixels = image.convert("RGB").tobytes()
            for i in range(0, len(pixels), 3):
                r, g, b = (lut[c] for c in pixels[i:i+3])
                if profile == "p3":
                    rgb = (1.22494*r - .22494*g, 1.042057*g - .042057*r, 1.098274*b - .019638*r - .078636*g)
                else:
                    rgb = (1.3983*r - .3983*g, g, 1.0429*b - .0429*g)
                outside += min(rgb) < -.015 or max(rgb) > 1.015
            assert outside > 500, (profile, outside)
            print(f"{profile} preserves {outside} pixels beyond sRGB in the saturated Fuji test")
    print("Mask persistence, undo, export formats, profiles, privacy and collision checks passed.")


if __name__ == "__main__":
    with tempfile.TemporaryDirectory(prefix="hl-export-") as tmp:
        main(Path(sys.argv[1]).resolve(), Path(sys.argv[2]).resolve(), Path(tmp))
