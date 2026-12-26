"""Reproduce the local wavelet gain regressor from the three CC0 training photographs.

Run from the package root with NumPy and Pillow. The fourth camera (Canon)
is held out. Only numeric gain weights are needed in the app.
"""
from pathlib import Path
import numpy as np
from PIL import Image

rng = np.random.default_rng(420)
root = Path("tests/photos/approved")
knots = np.array([0, 0.5, 1, 1.5, 2, 3, 5, 9, 16, 32, 64], dtype=float)


def blur(a, taps):
    for axis in (0, 1):
        a = sum(c * np.roll(a, s, axis) for s, c in taps)
    return a


def training_rows(name):
    im = np.asarray(Image.open(root / (name + ".jpg")).convert("RGB"), dtype=float) / 255
    im = np.where(im <= .04045, im / 12.92, ((im + .055) / 1.055) ** 2.4)
    luma = im @ [.25, .5, .25]
    for signal in (luma, im[..., 0] - im[..., 1], im[..., 2] - im[..., 1]):
        for noise in (.002, .008, .025, .06):
            clean = signal
            noisy = clean + rng.normal(size=clean.shape) * noise
            for level in range(3):
                taps = list(zip(np.arange(-2, 3) * 2**level, np.array([1, 4, 6, 4, 1])/16))
                a, b = blur(clean, taps), blur(noisy, taps)
                sigma = noise * [.889, .2, .0857][level]
                d, t = (noisy-b)/sigma, (clean-a)/sigma
                energy = blur(d*d, list(zip([-1, 0, 1], [1/3]*3)))
                crop = np.s_[16:-16:4, 16:-16:4]
                yield (energy[crop].ravel(), d[crop].ravel(), t[crop].ravel())
                clean, noisy = a, b


def rows(names):
    return np.hstack([r for name in names for r in training_rows(name)])


# Linear spline regression with fixed knots and coefficient-domain squared loss.
# Accumulate the tridiagonal normal equations without a dense observation matrix.
x, y, target = rows(["2414.ARW", "2783.RAF", "3581.NEF"])
i = np.clip(np.searchsorted(knots, x) - 1, 0, len(knots)-2)
a = np.clip((x - knots[i]) / (knots[i+1] - knots[i]), 0, 1)
lhs = np.zeros((len(knots), len(knots)))
rhs = np.zeros(len(knots))
for j, u in ((i, y*(1-a)), (i+1, y*a)):
    np.add.at(rhs, j, u*target)
    for k, v in ((i, y*(1-a)), (i+1, y*a)):
        np.add.at(lhs, (j, k), u*v)
weights = np.clip(np.linalg.solve(lhs, rhs), 0, 1)
x, y, target = rows(["771.CR2"])
error = np.mean((np.interp(x, knots, weights)*y-target)**2)
baseline = np.mean((y-target)**2)
print("gains", ", ".join(f"{z:.6f}" for z in weights))
print(f"Canon held-out coefficient MSE {error:.5f}, noisy {baseline:.5f}")
assert error < .8 * baseline
