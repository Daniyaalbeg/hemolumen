"""Compare the relative response of modes on two matched Fujifilm scenes.

The X-T50 scene is used to estimate corrections. X-T30 III checks the colour modes. Both
scenes contribute to the unfiltered monochrome channel mix. These public JPEGs are not RAWs. We estimate a common input whose
Standard render matches the camera's Provia, then hold it fixed for every mode.
No downloaded imagery goes into the package or the editor.
"""
import argparse
import hashlib
import os
from pathlib import Path
import subprocess
import tempfile

import numpy as np
from PIL import Image

ROOT = Path(__file__).resolve().parents[1]


def references(cache):
    groups = {}
    for line in (ROOT / "tests/photos/film-references.tsv").read_text().splitlines():
        camera, look, digest, url = line.split("\t")
        path = cache / camera / url.split("/")[-1]
        if not path.exists():
            path.parent.mkdir(parents=True, exist_ok=True)
            subprocess.run(["curl", "--proto", "=https", "--fail", "--location", "--silent", "--show-error",
                            "--max-time", "60", "--retry", "2", url, "-o", path], check=True)
        if hashlib.sha256(path.read_bytes()).hexdigest() != digest:
            raise ValueError(f"Changed reference {path}")
        with Image.open(path) as image:
            groups.setdefault(camera, {})[int(look)] = np.asarray(
                image.convert("RGB").resize((480, 320), Image.Resampling.BOX), dtype=float)
    return groups


def patches(rgb):
    return rgb.reshape(40, 8, 60, 8, 3).mean(axis=(1, 3))[2:-2, 3:-3].reshape(-1, 3)


def corrections(a, b):
    # Estimate a bounded change in chroma and seven luma knots with
    # regularisation towards zero where the scene has little information.
    y = a @ [.2126, .7152, .0722]
    delta = b @ [.2126, .7152, .0722] - y
    knots = np.arange(1, 8) * 255 / 8
    basis = np.maximum(0, 1 - abs(y[:, None] - knots) * 8 / 255)
    offset = np.linalg.solve(basis.T @ basis + 35 * np.eye(7), basis.T @ delta)
    ok = (np.ptp(a, axis=1) > 15) & (a.min(axis=1) > 12) & (a.max(axis=1) < 244)
    gain = np.median(np.ptp(b[ok], axis=1) / np.ptp(a[ok], axis=1)) - 1 if ok.any() else 0
    return f"chroma {np.clip(gain * .65, -.16, .16):.3f} offsets {np.clip(offset * .8, -9, 9).round(1).tolist()}"


def measure(app, group, folder, fit):
    env = dict(os.environ, HEMOLUMEN_HOME=str(folder / "home"))
    raw, target = folder / "chart.raw", folder / "result.jpg"
    raw.with_suffix(".size").write_text("480 320\n")

    def render(rgb, look):
        raw.write_bytes(np.clip(np.rint(rgb), 0, 255).astype(np.uint8).tobytes())
        subprocess.run([app, "render", raw, "sharpen=0", f"look={look}", "-o", target, "--force", "--json"],
                       env=env, check=True, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
        with Image.open(target) as image:
            if image.size != (480, 320):
                raise ValueError(f"Unexpected chart size {image.size}, check .size precedence")
            return np.asarray(image, dtype=float)

    common = group[1].copy()
    for _ in range(5):
        common = np.clip(common + .8 * (group[1] - render(common, 1)), 0, 255)
    for look, ref in group.items():
        actual, camera = patches(render(common, look)), patches(ref)
        err = abs(actual - camera).mean()
        print(f"  {look:2}  RGB MAE {err:5.2f}", corrections(actual, camera) if fit else "")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--app", type=Path, default=ROOT / "build/hemolumen")
    parser.add_argument("--cache", type=Path, default=ROOT / "build/film-references")
    parser.add_argument("--fit", action="store_true")
    args = parser.parse_args()
    groups = references(args.cache)
    if args.fit:
        # Fit non-filtered Acros on two scenes with different colour distributions.
        x, y = [], []
        for camera in groups:
            def linear(mode):
                line, = (line for line in (ROOT / "tests/photos/film-references.tsv").read_text().splitlines()
                         if line.startswith(f"{camera}\t{mode}\t"))
                with Image.open(args.cache / camera / line.split("/")[-1]) as photo:
                    rgb = np.asarray(photo.convert("RGB").resize((64, 42)), dtype=float)
                return (rgb.reshape(-1, 3) / 255) ** 2.2
            x.append(linear(1))
            y.append(linear(12)[:, 1])
        mix = np.linalg.lstsq(np.vstack(x), np.hstack(y), rcond=None)[0]
        print("Mono channel mix", (mix / mix.sum()).round(3))
    with tempfile.TemporaryDirectory() as scratch:
        for camera, group in groups.items():
            print(camera, "fit scene" if camera == "x-t50" else "colour check / mono fit")
            measure(args.app.resolve(), group, Path(scratch), args.fit and camera == "x-t50")
