"""Fetch only public, revision-pinned assets and check every file before use."""
import hashlib
from pathlib import Path
import subprocess


def acquire(manifest, root):
    paths = []
    for row in Path(__file__).with_name(manifest).read_text().splitlines():
        expected, name, url = row.split('\t')
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        if not path.is_file():
            print(f"Downloading {name}", flush=True)
            tmp = path.with_suffix(".partial")
            subprocess.run(["curl", "--proto", "=https", "-fsSL", "--retry", "3", url, "-o", tmp], check=True)
        else:
            tmp = path
        with tmp.open('rb') as f:
            if hashlib.file_digest(f, 'sha256').hexdigest() != expected:
                raise ValueError(f'Checksum mismatch for {name}')
        if tmp != path:
            tmp.replace(path)
        paths.append(path)
    return paths
