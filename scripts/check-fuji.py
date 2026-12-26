"""Measure rendered looks against their in-camera JPEGs. Tested with Pillow 13.

Use numbered CC0 RAFs from raw.pixls.us, e.g. 3069.RAF. Supply a directory
of renders or a binary to generate them. --fit prints conservative corrections
for an uncalibrated baseline. The last capture in each group is excluded
from the fit and used to choose which corrections to keep.
"""
import argparse
import io
import os
import statistics
import subprocess
import tempfile
from pathlib import Path

from PIL import Image, ImageOps

# MakerNote film modes Provia, Velvia, Classic Chrome, Astia and Eterna.
GROUPS = {
    "standard": [3069, 3914, 4446, 6666, 6122],
    "vivid": [2537, 3812, 6001, 7748, 5004],
    "chrome": [865, 1865, 2783, 4497],
    "soft": [8508, 8094],
    "cinema": [7777, 7773],
}


def reference(path):
    with path.open("rb") as f:
        if f.read(16) != b"FUJIFILMCCD-RAW ":
            raise ValueError(f"Expected a Fujifilm RAF at {path}")
        f.seek(84)
        offset = int.from_bytes(f.read(4), "big")
        length = int.from_bytes(f.read(4), "big")
        if not 0 < length <= 64_000_000:
            raise ValueError("Invalid embedded JPEG")
        f.seek(offset)
        return ImageOps.exif_transpose(Image.open(io.BytesIO(f.read(length)))).convert("RGB")


def to_srgb(pixel):
    # The two GFX100S II references have EXIF InteropIndex R03 (Adobe RGB).
    r, g, b = [(v / 255) ** (563 / 256) for v in pixel]
    def display(x):
        x = min(max(x, 0), 1)
        return 255 * (12.92 * x if x < 0.0031308 else 1.055 * x ** (1 / 2.4) - 0.055)
    return tuple(map(display, (1.3983 * r - 0.3983 * g, g, 1.0429 * b - 0.0429 * g)))


def patches(image):
    # Suppress alignment and sharpening differences. Exclude border crops.
    return image.resize((60, 40), Image.Resampling.BOX).crop((3, 2, 57, 38)).get_flattened_data()


def luma(p):
    return p[0] * 0.2126 + p[1] * 0.7152 + p[2] * 0.0722


def score(pairs):
    return statistics.mean(abs(x - y) for a, b in pairs for x, y in zip(a, b))


def fit(pairs):
    # Limit the correction as exposure, WB, DR and user colour settings vary.
    # Shrink underrepresented luminance bins towards identity.
    def chroma(p):
        return max(p) - min(p)
    values = [chroma(b) / chroma(a) for a, b in pairs
              if 16 < chroma(a) < 160 and min(a) > 10 and max(a) < 245]
    sat = round(max(-0.16, min(0.22, 0.65 * (statistics.median(values) - 1))), 3) if values else 0
    offset = [0]
    for level in range(1, 8):
        v = [luma(b) - luma(a) for a, b in pairs if abs(luma(a) - level * 31.875) < 23]
        delta = statistics.median(v) * len(v) / (len(v) + 120) if v else 0
        offset.append(round(max(-9, min(9, delta)) * 0.75, 1))
    offset.append(0)
    return sat, offset


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("raf", type=Path)
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--app", type=Path)
    source.add_argument("--renders", type=Path)
    parser.add_argument("--fit", action="store_true")
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix="fuji-") as tmp:
        env = dict(os.environ, HEMOLUMEN_HOME=tmp, OMP_NUM_THREADS="1")
        total, reserved = [], []
        for name, ids in GROUPS.items():
            train, check = [], []
            for n in ids:
                raw = args.raf / f"{n}.RAF"
                output = (args.renders or Path(tmp)) / f"{n}.jpg"
                if args.app:
                    subprocess.run([args.app.resolve(), "render", raw, f"look={name}", "--size", "480",
                                    "-o", output, "--json"], env=env, check=True, stdout=subprocess.DEVNULL)
                jpeg = reference(raw)
                camera = patches(jpeg)
                if n in (7773, 7777):
                    camera = map(to_srgb, camera)
                with Image.open(output) as rendered:
                    if abs(rendered.width / rendered.height - jpeg.width / jpeg.height) > 0.035:
                        raise ValueError(f"Framing mismatch on {n}")
                    data = list(zip(patches(rendered), camera))
                (check if n == ids[-1] else train).extend(data)
            total.extend(train)
            reserved.extend(check)
            print(name, f"fit {score(train):.2f}, held out {score(check):.2f}",
                  fit(train) if args.fit else "", flush=True)
        print(f"Mean absolute RGB error on 0–255 scale, fit {score(total):.2f}, held out {score(reserved):.2f}")


if __name__ == "__main__":
    main()
