"""Fit a two-sided RGB curve regressor to graded crops of CC0 photo fixtures."""
from pathlib import Path
import numpy as np
from PIL import Image

rng = np.random.default_rng(112)
knots = np.arange(5)*.25
bins = np.arange(256)/255
samples = np.rint(knots*255).astype(int)


def distribution(pixels):
    mass = .75*np.bincount(pixels.ravel(), minlength=256)/pixels.size + .25/256
    return np.cumsum(mass) - .5*mass


def crop(im):
    y, x = rng.integers(0, 18, 2)
    return im[y:y+78, x:x+78]


def examples(name):
    img = Image.open(Path('tests/photos/approved') / (name+'.jpg')).convert('RGB').resize((96, 96))
    for src in np.asarray(img).transpose(2, 0, 1):
        for _ in range(450):
            offset, contrast, bend = rng.normal(size=3)*[.07, .16, .075]
            curve = knots + offset + contrast*(knots-.5) + bend*4*knots*(1-knots) + rng.normal(size=5)*.022
            curve = np.maximum.accumulate(np.clip(curve, 0, 1))
            ref = np.rint(np.interp(bins, knots, curve)*255).astype(int)
            a = crop(src)
            b = crop(src) if rng.random() < .7 else a
            x = np.searchsorted(distribution(ref[b]), distribution(a)[samples]).clip(0, 255)
            yield (x-samples)/255, curve-knots


def dataset(names):
    x, y = map(np.array, zip(*(row for name in names for row in examples(name))))
    return np.maximum(0, np.column_stack([x, -x])), y


x, y = dataset(['2414.ARW', '2783.RAF', '3581.NEF'])
weights = np.linalg.solve(x.T @ x + .08*np.eye(10), x.T @ y)
x, y = dataset(['771.CR2'])
baseline = .78*(x[:, :5]-x[:, 5:])
print('Held out Canon synthetic curve RMSE, original / learned:', np.mean((baseline-y)**2)**.5, np.mean((x@weights-y)**2)**.5)
assert np.mean((x@weights-y)**2) < np.mean((baseline-y)**2)
print('priv const COLOUR_NET: [[f32; 5]; 10] = [')
for row in weights:
    print('    [' + ', '.join('%.8f' % w for w in row) + '],')
print(']')
