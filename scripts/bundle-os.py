"""Keep Launch Services' minimum OS at least as high as every bundled image."""
from pathlib import Path
import plistlib
import re
import subprocess
import sys


def version(text):
    return tuple(map(int, (text.split(".") + ["0", "0"])[:3]))


def minimum(files):
    floor = version("26.0")
    for image in files:
        output = subprocess.check_output(["otool", "-arch", "arm64", "-l", image], text=True)
        versions = re.findall(r"^\s*minos\s+([\d.]+)", output, re.M)
        if not versions:
            raise SystemExit(f"Cannot determine minimum macOS version of {image}")
        floor = max(floor, *(version(v) for v in versions))
    return ".".join(map(str, floor if floor[2] else floor[:2]))


if sys.argv[1] == "--target":
    print(minimum(sys.argv[2:]))
else:
    contents = Path(sys.argv[1])
    path = contents / "Info.plist"
    info = plistlib.loads(path.read_bytes())
    target = minimum([contents / "MacOS" / info["CFBundleExecutable"],
                      *sorted((contents / "Frameworks").glob("*.dylib"))])
    if len(sys.argv) > 2 and sys.argv[2] and version(target) > version(sys.argv[2]):
        raise SystemExit(f"This bundle requires macOS {target}. Rebuild dependencies for {sys.argv[2]}.")
    info["LSMinimumSystemVersion"] = target
    path.write_bytes(plistlib.dumps(info, sort_keys=False))
    print(f"Verified bundle minimum macOS {target}")
