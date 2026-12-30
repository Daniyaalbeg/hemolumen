"""Reproducible RAW, editor and performance checks. Never rewrites a reference."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
FIXTURES = ROOT / "tests/photos"
BUILD = ROOT / "build"
EFFECTS = ["look=chrome", "bloom=40", "halation=55", "grain=14", "grain-size=2.2", "vignette=-24"]
CASES = {"": [], "-grade": ["look=chrome", "curve=3,21,50,79,98"], "-effects": EFFECTS}


def verified(directory):
    """A user-specified directory is read-only. Populate only our own cache."""
    cache = directory or BUILD / "photo-sources"
    if directory is None:
        cache.mkdir(parents=True, exist_ok=True)
    found = {}
    for line in (FIXTURES / "sources.tsv").read_text().splitlines():
        name, digest, url = line.split("\t")
        path = cache / name
        if not path.exists() and directory is None:
            with tempfile.TemporaryDirectory(dir=cache) as folder:
                partial = Path(folder) / name
                subprocess.run(["curl", "--fail", "--location", "--silent", "--show-error", "--retry", "3",
                                "--proto", "=https", "--max-time", "150", "-o", partial, url], check=True)
                if hashlib.sha256(partial.read_bytes()).hexdigest() != digest:
                    raise SystemExit(f"Unexpected download for {name}")
                partial.replace(path)
        if not path.is_file() or hashlib.sha256(path.read_bytes()).hexdigest() != digest:
            raise SystemExit(f"Missing or incorrect RAW fixture {path}")
        found[path.suffix] = path.resolve()
    if set(found) != {".ARW", ".CR2", ".RAF", ".NEF", ".CR3", ".DNG"}:
        raise SystemExit("The six RAW formats must be represented")
    return found


def run(args, home, renderer="auto", timeout=135):
    env = dict(os.environ, HEMOLUMEN_HOME=str(home), HEMOLUMEN_RENDERER=renderer,
               HEMOLUMEN_METAL_TRACE="1", OMP_NUM_THREADS="1")
    result = subprocess.run(args, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                            text=True, timeout=timeout)
    if result.returncode or "gave up at" in result.stdout:
        print(result.stdout)
        raise SystemExit(f"Failed command {args}")
    return result.stdout


def compare(approved, actual, label):
    from PIL import Image, ImageChops, ImageStat
    with Image.open(approved) as a, Image.open(actual) as b:
        if a.size != b.size or a.mode != b.mode or a.mode != "RGB":
            raise SystemExit(f"Changed image geometry or mode in {label}")
        diff = ImageChops.difference(a, b)
    # Account for isolated DCT block rounding while catching broad shifts well
    # below a single 8-bit code value. An isolated large change also fails.
    mean = max(ImageStat.Stat(diff).mean)
    peak = max(high for _, high in diff.getextrema())
    print(f"{label}   worst channel mean {mean:.5f}, peak {peak}", flush=True)
    if mean > 0.15 or peak > 20:
        diff.point(lambda level: min(level * 8, 255)).save(actual.with_suffix(".diff.png"))
        raise SystemExit(f"Review {actual} and its difference image")


def pictures(app, photos, temp, require_metal):
    # Preserve failed outputs for inspection. Every run has a fresh editor home.
    dest = BUILD / "photo-results"
    dest.mkdir(parents=True, exist_ok=True)
    count = 0
    attempted = 0

    def render(raw, settings, size, name, backend):
        result = dest / name
        log = run([app, "render", raw, *settings, "--size", str(size), "--force", "-o", result],
                  temp / "home", backend)
        return result, log

    def parity(raw, settings, size, cpu):
        nonlocal attempted, count
        attempted += 1
        gpu, log = render(raw, settings, size, "auto-" + cpu.name, "auto")
        if "Hemolumen Metal completed " in log:
            count += 1
        elif require_metal or "Metal compilation failed" in log or "Metal command failed" in log:
            raise SystemExit(f"Missing GPU completion for {raw.name}\n{log}")
        compare(cpu, gpu, "auto/" + cpu.name)

    for raw in photos.values():
        for suffix, settings in CASES.items():
            name = f"{raw.name}{suffix}.jpg"
            cpu, _ = render(raw, settings, 384, name, "cpu")
            compare(FIXTURES / "approved" / name, cpu, name)
            if suffix == "-effects":
                parity(raw, settings, 384, cpu)
    # Compare actual camera JPEG patches with the RAF developed in the
    # matching Classic Chrome mode. Allow different detail and sharpening.
    import importlib.util
    from PIL import Image
    spec = importlib.util.spec_from_file_location("fuji", ROOT / "scripts/check-fuji.py")
    fuji = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(fuji)
    chrome, _ = render(photos[".RAF"], ["look=chrome"], 480, "paired-chrome.jpg", "cpu")
    with Image.open(chrome) as rendered:
        paired = fuji.score(list(zip(fuji.patches(rendered), fuji.patches(fuji.reference(photos[".RAF"])))))
    print(f"X-T3 Classic Chrome paired JPEG patch MAE {paired:.2f}/255")
    if paired > 20:
        raise SystemExit("Review the X-T3 paired camera JPEG")
    # Two demosaicers can differ at fine edges. Check colour separately on
    # averaged patches from the same full-resolution crop, without resizing
    # the underlying RAW to its preview resolution.
    if require_metal:
        from PIL import Image, ImageChops, ImageStat
        reference, _ = render(photos[".RAF"], ["--at", "0.5,0.5"], 800, "fuji-cpu.jpg", "cpu")
        native, trace = render(photos[".RAF"], ["--at", "0.5,0.5"], 800, "fuji-native.jpg", "auto")
        if not re.search(r"native RAF \d+x\d+ Metal", trace):
            raise SystemExit("Full-resolution RAF did not use Metal")
        with Image.open(reference) as a, Image.open(native) as b:
            if a.size != b.size or a.width != 800:
                raise SystemExit("Fuji crop geometry changed")
            diff = ImageChops.difference(a.resize((80, 53)), b.resize((80, 53)))
            mean = max(ImageStat.Stat(diff).mean)
            print(f"X-Trans full-resolution crop, worst channel patch mean {mean:.3f}")
            if mean > 2:
                raise SystemExit("Fuji full-resolution colour mismatch")
    # Non-integral mask borders, individual passes and a combined larger frame.
    for name, settings in [("bloom", ["bloom=65"]), ("halation", ["halation=70"]), ("both", EFFECTS)]:
        raw = photos[".ARW"]
        cpu, _ = render(raw, settings, 1537, name + ".jpg", "cpu")
        parity(raw, settings, 1537, cpu)
    if 0 < count < attempted:
        raise SystemExit(f"Only {count}/{attempted} GPU frames completed")
    print(f"{len(CASES) * len(photos)} references passed. Metal completed {count}/{attempted} checks."
          + ("" if count else " CPU fallback only."))


def roll_from(photos, folder, count):
    folder.mkdir()
    # Copy once per input so the fixture cache may live on another volume.
    sources = []
    for raw in photos:
        copy = folder.parent / raw.name
        if not copy.exists():
            shutil.copyfile(raw, copy)
        sources.append(copy)
    for i in range(count):
        raw = sources[i % len(sources)]
        os.link(raw, folder / f"p{i:05d}{raw.suffix}")


def window(app, photos, temp):
    sony = temp / "sony"
    roll_from([photos[".ARW"]], sony, 96)
    mixed = temp / "mixed"
    roll_from(list(photos.values()), mixed, 4)
    for folder, name, minimum in [(sony, "try", 35), (sony, "try", 3), (mixed, "library", 22)]:
        out = temp / name
        out.mkdir(exist_ok=True)
        result = run([app, "--try", folder, out], temp / (name + "-home"))
        print(result, flush=True)
        if len(re.findall(r"^ok  ", result, re.M)) < minimum:
            raise SystemExit(f"Incomplete {name} trial")
    # Simulate unplugging the drive by moving only our temporary roll.
    disconnected = mixed.rename(temp / "detached")
    offline = run([app, "--try", mixed, temp / "library"], temp / "library-home")
    print(offline, flush=True)
    if "two cached previews can be compared offline" not in offline or offline.count("ok   ") < 5:
        raise SystemExit("Incomplete offline trial")
    disconnected.rename(mixed)
    pair = temp / "pair"
    pair.mkdir()
    roll_from([photos[".ARW"]], pair / "a", 96)
    roll_from([photos[".CR2"]], pair / "b", 96)
    (temp / "swap").mkdir()
    swap = run([app, "--try", pair / "a", temp / "swap"], temp / "swap-home")
    print(swap, flush=True)
    if "never mixes photos up" not in swap:
        raise SystemExit("Incomplete folder swap trial")
    subprocess.run([sys.executable, ROOT / "scripts/check-live.py", app, mixed], check=True, timeout=240)


def large_batch(app, roll, home):
    """Use separate processes and a fresh library to exercise full batch history."""
    env = dict(os.environ, HEMOLUMEN_HOME=str(home))

    def command(*args, ok=True):
        p = subprocess.run([app, *args, "--json"], env=env, capture_output=True, text=True, timeout=180)
        result = json.loads(p.stdout)
        assert (p.returncode == 0) == ok == result["ok"], (args, p.stdout[:400], p.stderr[-400:])
        return result

    def originals():
        # The 10,000 hard links share four underlying image files.
        return [hashlib.sha256(p.read_bytes()).digest() for p in sorted(roll.glob("p0000[0-3].*"))]

    before = originals()
    assert len(before) == 4
    assert command("set", roll, "exposure=0.7", "look=chrome")["changed"] == 10000
    assert command("list", roll, "--edited", "--limit", "1")["total"] == 10000
    book = home / "edits.tsv"
    good = book.read_bytes()
    command("backup")
    truncated = good[:len(good)//2]
    book.write_bytes(truncated)
    assert command("set", roll / "p00001.ARW", "contrast=30", ok=False)["code"] == "unreadable"
    assert book.read_bytes() == truncated
    command("recover", "edits.tsv")
    assert book.read_bytes() == good
    assert command("undo")["changed"] == 10000
    assert command("list", roll, "--edited", "--limit", "1")["total"] == 0
    assert originals() == before
    print("Passed 10,000 edits, restart, truncated book, exact restore, full undo and source integrity.")


def performance(app, photos, temp, require_metal):
    sample = photos[".RAF"]
    if "sensor values identical" not in run([app, "--raf-check", sample], temp / "home"):
        raise SystemExit("Fuji sensor samples differ from LibRaw")
    bench = run([app, "--bench-native", sample], temp / "home")
    print(bench, flush=True)
    if "native RAF" not in bench or require_metal and not re.search(r"native RAF \d+x\d+ Metal", bench):
        raise SystemExit("Missing Fuji acceleration")
    # Keep the photo where --tour stops to edit a Sony. The flip loop sees
    # all four formats. Hard links exercise the real file paths and decoders.
    roll = temp / "roll"
    roll_from([photos[k] for k in (".RAF", ".ARW", ".NEF", ".CR2")], roll, 10000)
    out = temp / "tour"
    out.mkdir()
    log = run([app, "--tour", roll, out], temp / "home")
    print(log, flush=True)
    (BUILD / "tour.log").write_text(log)
    if "library: 10000 photos" not in log or "120 flips" not in log or "dragging the crop frame" not in log:
        raise SystemExit("Tour incomplete")
    if len(json.loads((temp / "home/library.json").read_text())["photos"]) != 10000:
        raise SystemExit("Tour catalogue did not persist")
    timings = {}
    for label, pattern in {
        "list": r"all listed in ([\d.]+) ms",
        "sharp": r"whole first screen sharp ([\d.]+) ms",
        "preview": r"camera preview on screen in ([\d.]+) ms \(middle\), ([\d.]+) ms",
        "slider": r"dragging a slider: ([\d.]+) ms a frame \(middle\), ([\d.]+) ms",
        "noise_p95": r"dragging Noise at 1:1: [\d.]+ ms a frame \(middle\), ([\d.]+)",
        "pan_p95": r"moving about at 1:1: [\d.]+ ms a frame \(middle\), ([\d.]+)",
        "straighten_p95": r"dragging Straighten: [\d.]+ ms a frame \(middle\), ([\d.]+)",
        "autosave": r"longest autosave handoff: ([\d.]+) ms",
    }.items():
        match = re.search(pattern, log)
        if not match:
            raise SystemExit(f"No measurement for {label}")
        for key, value in zip([""] if len(match.groups()) == 1 else ["_p50", "_p95"], match.groups()):
            timings[label + key] = float(value)
    limits = json.loads((FIXTURES / "budgets-ms.json").read_text())
    if timings.keys() != limits.keys():
        raise SystemExit("Missing or unknown performance budget")
    failures = [f"{k} took {v} ms (limit {limits[k]} ms)" for k, v in timings.items() if not 0 < v <= limits[k]]
    if failures:
        raise SystemExit("\n".join(failures))
    print("All 10,000-entry tour budgets passed.")
    large_batch(app, roll, temp / "batch-home")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("suite", choices=["pictures", "performance", "window", "all"])
    parser.add_argument("--app", type=Path, default=BUILD / "hemolumen")
    parser.add_argument("--photos", type=Path, help="Directory of the exact files in sources.tsv")
    parser.add_argument("--require-metal", action="store_true")
    args = parser.parse_args()
    photos = verified(args.photos)
    app = args.app.resolve()
    for name in (["pictures", "window", "performance"] if args.suite == "all" else [args.suite]):
        with tempfile.TemporaryDirectory(prefix="hl-check-") as folder:
            temp = Path(folder).resolve()
            if name == "pictures":
                pictures(app, photos, temp, args.require_metal)
                subprocess.run([sys.executable, ROOT / "scripts/check-exports.py", app, photos[".RAF"]], check=True)
                subprocess.run([sys.executable, ROOT / "scripts/check-recovery.py", app,
                                photos[".ARW"], photos[".CR2"]], check=True, timeout=240)
                # Native foreground selection needs the local Vision model.
                if args.require_metal:
                    subprocess.run([sys.executable, ROOT / "scripts/check-assist.py", app,
                                    photos[".RAF"], photos[".ARW"]], check=True)
            elif name == "performance":
                performance(app, photos, temp, args.require_metal)
            else:
                window(app, photos, temp)


if __name__ == "__main__":
    main()
