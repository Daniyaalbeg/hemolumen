"""Verify the actual compiler graph, including whole-layer isolation and test ownership."""
from pathlib import Path
import os
import re
import shutil
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[1]
manifest = (ROOT / 'package.blood').read_text()
batch = re.compile(r'^ *Batch \{ name: "(\w+)",.*?include: \["src/(\w+)/\*\.blood"\] \} *$', re.M)
layers = [name for name, folder in batch.findall(manifest) if name == folder]
# Independent sibling layers must also compile without each other.
parents = {
    'core': (), 'decode': ('core',), 'gpu': (), 'develop': ('core', 'gpu'),
    'library': ('decode', 'develop'), 'host': ('library',), 'verify': ('host',),
    'editor': ('host',), 'desktop': ('editor', 'verify'), 'cli': ('desktop',),
    'tests': ('cli',),
}
allowed = {}
for name, direct in parents.items():
    allowed[name] = set(direct).union(*(allowed[d] for d in direct))
if layers != list(parents) or len(layers) != manifest.count('Batch {'):
    raise SystemExit('Each layer needs its own named batch and directory. Tests come last.')
if 'Batch { name: "tests", marks: [.Test, .Leaf]' not in manifest:
    raise SystemExit('Tests must be isolated from production.')
if set(layers) != {p.parent.name for p in (ROOT / 'src').rglob('*.blood')}:
    raise SystemExit('Source directories and declared layers disagree.')
for path in [*(ROOT / 'src').rglob('*.blood'), *(ROOT / 'native').glob('*.[chm]')]:
    if len(path.read_text().splitlines()) > 750:
        raise SystemExit(f'{path} exceeds 750 lines. Split by responsibility.')
    if path.suffix == '.blood' and path.parent.name != 'tests' and re.search(r'^(test|property) ', path.read_text(), re.M):
        raise SystemExit(f'Tests belong in src/tests: {path}')
    if path.suffix == '.blood' and path.parent.parent != ROOT / 'src':
        raise SystemExit(f'{path} is outside the declared layout.')
edges = subprocess.check_output(['blood', 'map', 'src', '--deps', '--limit', '100000'], cwd=ROOT, text=True)
pairs = re.findall(r'^src/(\w+) -> src/(\w+) ', edges, re.M)
if not pairs:
    raise SystemExit('No compiler dependency information.')
for source, target in pairs:
    if target not in allowed[source]:
        raise SystemExit(f'Disallowed dependency from {source} to {target}')
print(f'{len(pairs)} forward edges across {len(layers)} layers', flush=True)
# The compiler map can omit type-only edges. Compile each layer without unrelated
# definitions present at all. Share one disposable compiler cache across prefixes.
with tempfile.TemporaryDirectory(prefix='hl-layers-') as folder:
    stage = Path(folder) / 'package'
    stage.mkdir()
    shutil.copytree(ROOT / 'native', stage / 'native')
    lock = (ROOT / 'package.lock').read_text()
    # Image has no dependencies. Leave UI and all its grants out of non-UI builds.
    image_only = re.sub(r'    LockedDep \{\n      name: "(?!image").*?\n    \}\n', '', lock, flags=re.S)
    packages = Path(os.environ.get("BLOOD_PKG_CACHE", Path.home() / ".cache/blood/v1/pkgs"))
    env = dict(os.environ, BLOOD_PKG_CACHE=str(packages), BLOOD_CACHE_DIR=str(Path(folder) / 'cache'))
    for name in layers[:-1]:
        needed = {name} | allowed[name]
        if (stage / 'src').exists():
            shutil.rmtree(stage / 'src')
        for dep in needed:
            shutil.copytree(ROOT / 'src' / dep, stage / 'src' / dep)
        prefix = batch.sub(lambda m: m[0] if m[1] in needed else '', manifest)
        (stage / 'package.lock').write_text(lock if 'editor' in needed else image_only)
        if 'editor' not in needed:
            prefix = re.sub(r'^ +Dep \{ name: "ui[^"]*".*$', '', prefix, flags=re.M)
        if 'cli' not in needed:
            prefix = prefix.replace('entry: "hemolumen.main"', '')
        (stage / 'package.blood').write_text(prefix)
        print(f'Checking {name}', flush=True)
        subprocess.run(['blood', 'check'], cwd=stage, check=True, env=env)
