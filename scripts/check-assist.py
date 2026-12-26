"""Exercise local edits and proofs in a disposable library, using only CC0 photographs."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

from PIL import Image, ImageChops, ImageFilter, ImageStat


def check(app, fuji, sony, root):
    def run(*args, success=True):
        result = subprocess.run([app, *args, "--json"], env=dict(os.environ, HEMOLUMEN_HOME=str(root / "home")),
                                capture_output=True, text=True, timeout=90)
        assert (result.returncode == 0) == success, (args, result.stdout[:400], result.stderr[-500:])
        return json.loads(result.stdout)

    def preview(name, *args, photo=fuji):
        dest = root / (name + ".jpg")
        run("render", photo, "--size", "640", "-o", dest, *args)
        with Image.open(dest) as im:
            return im.convert("RGB")

    def difference(a, b):
        return max(ImageStat.Stat(ImageChops.difference(a, b)).mean)

    source = preview("source")
    roll = root / "burst"
    roll.mkdir()
    for name, im in [("soft", source.filter(ImageFilter.GaussianBlur(4))), ("sharp", source), ("copy", source)]:
        (roll / (name + ".raw")).write_bytes(im.tobytes())
        (roll / (name + ".size")).write_text(f"{im.width} {im.height}")
    scores = {Path(p["path"]).stem: p for p in run("cull", roll)["photos"]}
    assert scores["sharp"]["focus"] > scores["soft"]["focus"], scores
    assert scores["copy"]["group"] == scores["sharp"]["group"]
    assert scores["copy"]["best"] != scores["sharp"]["best"]
    assert all(p["mark"] is None for p in scores.values())
    for kind in ["parade", "waveform", "vectorscope"]:
        assert preview(kind, "--scope", kind).size == (560, 288)
    preview("reference", photo=sony)
    # Explicitly clipped patches, independent of highlight roll-off in the fixture.
    clipped = roll / "patch.raw"
    clipped.write_bytes(bytes([0, 0, 0, 255, 255, 255]) * 128 * 64)
    clipped.with_suffix(".size").write_text("256 64")
    assert difference(preview("patch", photo=clipped), preview("clip", "--clip", photo=clipped)) > 0
    run("render", fuji, "--proof", root / "source.jpg", success=False)
    paper = Path("/System/Library/ColorSync/Profiles/Generic CMYK Profile.icc")
    if paper.is_file():
        proof = preview("proof", "--profile", "p3", "--proof", paper)
        assert difference(source, proof) > 0.1
    run("set", fuji, "primary-red=20", "primary-blue=-15")
    run("calibrate", fuji)
    run("reset", fuji)
    settings = run("set", fuji, "--calibration")["photos"][0]["settings"]
    assert settings["primary-red"] == 20 and settings["primary-blue"] == -15
    run("set", sony, "--calibration", success=False)
    run("reset", fuji)
    run("set", fuji, "--match", root / "soft-reference.jpg", success=False)
    settings = run("set", fuji, "--match", root / "reference.jpg")["photos"][0]["settings"]
    assert "red-curve" in settings
    run("undo")
    assert difference(source, preview("undo")) == 0
    assert difference(preview("noise-off", "noise=0", "color-noise=0", "--at", "0.5,0.5"),
                      preview("noise-on", "denoise=100", "noise=0", "color-noise=0", "--at", "0.5,0.5")) > 0
    run("set", sony, "--auto", "sky")
    assert run("masks", sony)["masks"][0]["kind"] == "sky"
    for kind in ["subject", "background"]:
        run("set", fuji, "--auto", kind)
        layer = run("masks", fuji)["masks"][0]
        assert layer["kind"] == kind and len(layer["alpha"]) == 512**2
        assert difference(source, preview(kind)) > 0.2
        run("undo")
        assert not run("masks", fuji)["masks"]
    for kind in ["heal", "remove"]:
        masks = root / "repair.json"
        masks.write_text(json.dumps([{"kind": kind, "points": [{"x": .5, "y": .5, "radius": .1}]}]))
        run("set", fuji, "--masks", masks)
        assert difference(source, preview(kind)) > 0.01
        run("undo")
    print("Passed culling, scopes, clipping, calibration, proofing, reference matching, denoising and mask checks.")


if __name__ == "__main__":
    with tempfile.TemporaryDirectory(prefix="hl-assist-") as folder:
        check(*(Path(arg).resolve() for arg in sys.argv[1:]), Path(folder))
