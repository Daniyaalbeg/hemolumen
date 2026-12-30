"""Fit the Blood wavelet network on aligned SIDD-CC RAW pairs. See docs/ml.md."""
import argparse
import ast
import os
from pathlib import Path
import numpy as np
from scipy.io import loadmat
from scipy.ndimage import convolve1d, uniform_filter
from scipy.optimize import minimize
from model_assets import acquire

data = Path(os.environ.get('HEMOLUMEN_TRAINING', 'build/training'))
parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("--check", action="store_true", help="Check shipped weights on the held-out real RAW pair")
args = parser.parse_args()
files = acquire('raw-pairs.tsv', data, last=3 if args.check else None)


def channels(path, wb):
    raw = loadmat(path)['data']
    green = (raw[::2, 1::2] + raw[1::2, ::2]) * .5
    a, b = raw[::2, ::2] * wb[0], raw[1::2, 1::2] * wb[1]
    return (a + green * 2 + b) * .25, a - green, b - green


def blur(a, level):
    taps = np.zeros(4 * 2**level + 1)
    taps[::2**level] = np.array([1, 4, 6, 4, 1]) / 16
    return convolve1d(convolve1d(a, taps, 0), taps, 1)


def rows(gt, meta, photo):
    info = loadmat(meta, simplify_cells=True)
    wb = 1 / info['AsShotNeutral'].ravel()[::2].astype(np.float32)
    if info['cfa_str'] == 'bggr':
        wb = wb[::-1]
    for a, b in zip(channels(gt, wb), channels(photo, wb)):
        # Estimate local sensor variance from residuals, independently of wavelet band.
        var = np.maximum(uniform_filter((b - a)**2, 41), 1e-9)
        for j, sigma in enumerate((.889, .200, .0857)):
            ref, soft = blur(a, j), blur(b, j)
            d, target = b - soft, a - ref
            noise = var * sigma**2
            energy = uniform_filter(d*d, 3)
            use = np.s_[32:-32:6, 32:-32:6]
            yield np.stack([(energy/(energy+noise))[use], (d*d/(d*d+4*noise))[use],
                            (d/np.sqrt(noise))[use], (target/np.sqrt(noise))[use]]).reshape(4, -1)
            a, b = ref, soft


def samples(paths):
    return np.hstack([item for i in range(0, len(paths), 3) for item in rows(*paths[i:i+3])])


def fit(data):
    # Sufficient statistics of coefficient MSE in 128 x 128 feature cells.
    u, v, d, target = data
    idx = np.clip(np.rint(u*127), 0, 127).astype(int)*128 + np.clip(np.rint(v*127), 0, 127).astype(int)
    mass, cross = [np.bincount(idx, weights=q, minlength=128**2) / len(idx) for q in (d*d, d*target)]
    grid = np.arange(128**2)
    x = np.column_stack([grid//128/127, grid%128/127, np.ones(len(grid))])
    init = np.array([[1, 0, -t, w] for t, w in zip([0, .4, .55, .69, .82, .92], [.25, .4, .8, 1, 0, 0])])
    init[1:, 1] = [.15, -.1, .05, .1, .03]

    def objective(p):
        weights = p[:-1].reshape(-1, 4)
        h = np.maximum(0, x @ weights[:, :3].T)
        y = h @ weights[:, 3] + p[-1]
        dy = 2*(mass*y - cross)
        dw = ((dy[:, None]*weights[:, 3])*(h > 0)).T @ x
        grad = np.r_[np.column_stack([dw, dy @ h]).ravel(), dy.sum()]
        return y @ (mass*y-2*cross)+1e-6*(p @ p), grad+2e-6*p

    result = minimize(objective, np.r_[init.ravel(), .01], jac=True, method='L-BFGS-B',
                      options={'maxiter': 550, 'ftol': 1e-12})
    return result.x[:-1].reshape(-1, 4), result.x[-1]


if args.check:
    source = (Path(__file__).resolve().parents[1]/'src/core/denoise.blood').read_text()
    bias = float(source.split("GAIN_BIAS: f32 = ")[1].splitlines()[0])
    weights = np.array(ast.literal_eval(source.split("GAIN_NET: ")[1].split(" = ",1)[1].split("@inline")[0].strip()))
    assert weights.shape == (6,4)
else:
    weights, bias = fit(samples(files[:-3]))
u, v, d, t = samples(files[-3:])
gain = np.clip(np.maximum(0, np.column_stack((u, v, np.ones_like(u))) @ weights[:, :3].T) @ weights[:, 3]+bias, 0, 1)
print('Held out scene 0181, normalised coefficient MSE, input / estimate:', np.mean((d-t)**2), np.mean((gain*d-t)**2))
assert np.mean((gain*d-t)**2) < np.mean((d-t)**2)
if args.check:
    assert np.mean((gain*d-t)**2) < 0.60
    raise SystemExit(0)
print('priv const GAIN_BIAS: f32 = %.8f' % bias)
print('priv const GAIN_NET: [[f32; 4]; 6] = [')
for row in weights:
    print('    [' + ', '.join('%.8f' % w for w in row) + '],')
print(']')
