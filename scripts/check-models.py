"""Run real inference through the signed app, isolated from the user's library."""
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
from PIL import Image, ImageChops, ImageStat

ASTRONAUT = 'https://raw.githubusercontent.com/scikit-image/scikit-image/v0.22.0/skimage/data/astronaut.png'


def fixture(root):
    # NASA public domain portrait, as distributed with scikit-image.
    path = root / 'portrait.png'
    subprocess.run(['curl', '-fsSL', '--retry', '2', ASTRONAUT, '-o', path], check=True)
    assert hashlib.sha256(path.read_bytes()).hexdigest() == '88431cd9653ccd539741b555fb0a46b61558b301d4110412b5bc28b5e3ea6cb5'
    pic = Image.open(path).convert('RGB')
    path.with_suffix('.size').write_text('512 512')
    path.with_suffix('.raw').write_bytes(pic.tobytes())
    return path.with_suffix('.raw')


def check(app, sony, root):
    manifest = Path(__file__).resolve().parents[1] / 'tests/photos/sources.tsv'
    digest, url = next(row.split('\t')[1:] for row in manifest.read_text().splitlines() if row.startswith('2414.ARW\t'))
    if not sony.exists():
        sony = root / '2414.ARW'
        subprocess.run(['curl', '-fsSL', '--retry', '2', url, '-o', sony], check=True)
    assert hashlib.sha256(sony.read_bytes()).hexdigest() == digest
    portrait = fixture(root)
    env = dict(os.environ, HEMOLUMEN_HOME=str(root / 'home'), HEMOLUMEN_ML_TRACE='1')

    def run(*args, ok=True, model=None, offline=False):
        config = dict(env, HEMOLUMEN_MODELS=str(root/'absent')) if offline else env
        start = time.monotonic()
        p = subprocess.run([app, *args, '--json'], capture_output=True, text=True, timeout=120, env=config)
        assert (p.returncode == 0) == ok, (args, p.stdout[:250], p.stderr[-500:])
        if model:
            trace = [line for line in p.stderr.splitlines() if line.startswith(f'Core ML {model} ')]
            assert trace and 'ms ok' in trace[-1], p.stderr[-500:]
            print(trace[-1], 'whole command %.2fs' % (time.monotonic()-start), flush=True)
        elif ok:
            assert 'Core ML ' not in p.stderr, p.stderr
        return json.loads(p.stdout)

    def render(photo):
        dest = root/'result.jpg'
        run('render', photo, '--size', '640', '-o', dest, '--force', offline=True)
        return Image.open(dest).convert('RGB')

    def layers(photo):
        return run('masks', photo, offline=True)['masks']

    base = render(portrait)
    regions = {}
    for kind in ('people', 'skin', 'hair', 'portrait', 'vegetation', 'sky'):
        outdoor = kind in ('vegetation', 'sky')
        photo = sony if outdoor else portrait
        model = 'Landscape' if outdoor else None if kind == 'people' else 'FaceParsing'
        run('set', photo, '--auto', kind, model=model)
        layer, = layers(photo)
        assert layer['kind'] == kind
        alpha = layer['alpha']
        assert len(alpha) == 512*512
        regions[kind] = {i for i, c in enumerate(alpha) if ord(c) >= 80}
        assert 65 < len(regions[kind]) < len(alpha)
        if kind == 'portrait':
            result = render(photo)
            diff = ImageChops.difference(result, base)
            assert diff.getbbox() and not diff.crop((0, 320, 512, 512)).getbbox()
        run('undo')
        assert not layers(photo)
    assert len(regions['skin'] & regions['hair']) < len(regions['skin'])*.05
    assert len(regions['sky'] & regions['vegetation']) < len(regions['sky'])*.05
    assert len(regions['skin'] & regions['people']) > len(regions['skin'])*.85
    assert regions['portrait'] == regions['skin']
    run('set', portrait, '--auto', 'skin', offline=True, ok=False)
    assert not layers(portrait)
    masks = root / 'brush.json'
    masks.write_text(json.dumps([{'kind': 'remove', 'feather': 12,
                                  'points': [{'x': .333, 'y': .75, 'radius': .092}]}]))
    run('set', portrait, '--masks', masks)
    before = layers(portrait)
    run('set', portrait, '--generate', '0', ok=False)
    run('set', portrait, '--generate', '1', offline=True, ok=False)
    assert layers(portrait) == before
    classic = render(portrait)
    run('set', portrait, '--generate', '1', '--dry-run', model='LaMa')
    assert layers(portrait) == before
    run('set', portrait, '--generate', '1', model='LaMa')
    generated = layers(portrait)
    assert len(generated[0]['fill']['rgb']) == 384**2*4
    filled = render(portrait)
    assert not ImageChops.difference(filled, base).crop((0, 0, 512, 272)).getbbox()
    assert max(ImageStat.Stat(ImageChops.difference(filled, classic).crop((136, 354, 199, 410))).mean) > 1
    out = root / 'out'
    out.mkdir()
    run('export', portrait, '--to', out, '--format', 'png', offline=True)
    assert Image.open(next(out.glob('*.png'))).size == (512, 512)
    run('undo')
    assert layers(portrait) == before
    masks.write_text(json.dumps(generated))
    run('set', portrait, '--masks', masks, offline=True)
    assert ImageChops.difference(filled, render(portrait)).getbbox() is None
    print('Passed semantic masks, portrait, generation, failure, dry run, undo, offline replay and PNG export.')


if __name__ == '__main__':
    with tempfile.TemporaryDirectory(prefix='hl-models-') as folder:
        check(Path(sys.argv[1]).resolve(), Path(sys.argv[2]).resolve(), Path(folder))
