# On-device editing

Open **Masks** with **M**. Use **People**, **Skin**, **Hair**, **Sky** or
**Vegetation** to make a selection. Inspect the overlay and paint to refine
it. **Retouch portrait** starts with the effect visible. Use opacity to
change the smoothing. For object removal, paint with **Remove** and click
**Generate replacement**. Undo to change a stroke before regenerating.

**AI denoise** is under **Detail**. **Match reference** in the colour panel
accepts a RAW or a rendered image. Both have learned weights built into the
executable. See [CLI options](cli.md#local-masks) for the same operations.

## Install once

On Apple silicon with Xcode, Blood 0.0.23 and `uv` installed, run

```sh
make models
make app
```

The installer downloads the three public models in
[models.tsv](../scripts/models.tsv) over HTTPS. Each file has an immutable
revision and SHA-256. The installer checks all digests before conversion,
lowers the pinned PP-MobileSeg export to Core ML, compiles all three with
Xcode and installs about 269 MiB under
`~/Library/Application Support/Hemolumen/Models/v1`. Set `HEMOLUMEN_MODELS`
to override that directory for both installation and execution. Keep the
model directory independent of `HEMOLUMEN_HOME` so multiple libraries can
share weights. Models are installed separately from the signed app.

The app and CLI require no Python runtime or network access. Subject, background,
people, denoise, colour matching and classic repairs work without this installation.
If the landscape model is unavailable, Sky uses the older connected daylight
selection. Other model-dependent operations fail without changing the edit.
Saved selections, retouches and fills continue working with the models removed.
A saved fill contains image data. Treat the mask snapshot as private when sharing.

## Where each operation runs

| Operation | Execution and persistence |
| --- | --- |
| RAW denoise | Blood predicts a gain from local energy and centre power in the three finest wavelet bands. A two-input, six-ReLU network operates directly on the SIMD luminance and chroma lanes. It uses the sensor noise profile after demosaicing in linear camera light. It skips frames without a noise estimate. |
| Colour matching | Blood measures each channel's distribution, splits the shifts at five knots into positive and negative components and applies a learned 10 × 5 projection. Monotonic constraints and bounded shifts keep the RGB curves editable. The result is stored in the edit. |
| People and foreground | Vision runs person segmentation or foreground instance masking on a neutral preview. |
| Skin and hair | Vision proposes up to eight face boxes. Blood samples a 512 × 512 crop per face. Core ML runs BiSeNet and Blood selects the relevant classes. Skin includes the face and nose. Hair covers the area around detected faces. |
| Sky and vegetation | Core ML runs PP-MobileSeg in half precision. The output is a 256 × 256 class map. Blood selects sky or tree, grass, plant, field, flower and palm. |
| Portrait retouch | The saved face mask excludes brows, eyes, glasses and lips. Blood applies a contrast-sensitive bilateral filter with a bounded radius. Opacity controls the strength. |
| Generated removal | Blood extracts an 800 × 800 region around the painted mask, dilates the model input by two pixels and runs LaMa through Core ML. The saved 384 × 384 patch is square-root encoded camera RGB, composited in linear light through the original feathered brush before grading. |

The local editor stores selections as 512 × 512 six-bit alpha planes in
immutable mask snapshots. A generated patch uses 576 KiB of printable data.
Layer numbers in the CLI start at one. The editor accepts a completed job
only if the photo, edit and request still match. A generated fill also
requires the same selected Remove layer.

## Performance and tradeoffs

Blood runs the small fixed networks in the existing processing passes. The
denoiser reuses the tiled wavelet buffers and thread pool. A slider change
that only affects colour reuses the cached detail result. A portrait adds up
to six pixels of context per layer at 1:1. A generated patch needs no
additional zoom context. Library scans and flips never invoke the three Core ML models.

The large networks run only on explicit edit requests. Core ML can schedule
the CPU, GPU and Neural Engine where supported. The face parser uses CPU and
GPU because the legacy network failed with all compute units enabled on an
M4 Pro. One model is kept in a memory-sensitive cache. The CLI starts a fresh
process per command. First use can take several seconds while macOS prepares
the graph. Set `HEMOLUMEN_ML_TRACE=1` for load and prediction timings on
stderr. Set `HEMOLUMEN_ML_CPU=1` for CPU-only comparisons of the three Core ML
graphs. These flags do not change Vision or the Blood renderer.

The denoiser learned from a small smartphone sample. Evaluate high ISO and fine
textures at 100% on your own camera. Colour matching predicts global curves
and works best when images have similar content. A face missed by Vision
will have no skin or hair mask. Very small regions, backlit edges and distant
foliage may need brush corrections. LaMa invents missing texture from its
surroundings. A single patch can look soft when stretched across a large
selection. Paint separate distractions on separate layers.

## Verification and training

```sh
make verify REQUIRE_METAL=1 PYTHON=/path/to/python-with-pillow
make check-models PYTHON=/path/to/python-with-pillow
```

Use `make bench-models` to compare default scheduling with CPU-only
execution. It times six predictions per network on a CC0 image and reports
the first call separately from the median of the remaining five. These times
cover the bridge and Core ML. RAW decoding and mask preparation are separate.

The second suite exercises actual inference through the signed executable
using a checksum-verified Sony ARW and NASA portrait. It checks distinct
regions, dry runs, undo, missing models, offline rendering, PNG export,
visual search and face label privacy. It pauses a live command at the window
socket to verify that a growing folder cannot redirect generated pixels and
a newer mask wins over a late inference result. It uses a temporary library.

Run `make verify-hardware PYTHON=/path/to/python-with-pillow` for both suites
plus the camera JPEG comparisons and an evaluation of the shipped denoising
weights against the held-out sensor pair. This target needs installed models,
Metal and `uv`.

Reproduce the small weights from the project root with

```sh
VECLIB_MAXIMUM_THREADS=1 uv run --no-project --python 3.12 --with numpy==2.5.5 --with scipy==1.18.1 scripts/train-denoise.py
uv run --no-project --python 3.12 --with numpy==2.5.5 --with pillow==13.0.0 scripts/train-colour.py
```

The scripts print the coefficients and held-out errors. Compare the values
with [denoise.blood](../src/core/denoise.blood) and
[match.blood](../src/develop/match.blood). The first script downloads only
the [six pinned RAW pairs and metadata](../scripts/raw-pairs.tsv) to
`build/training` or `HEMOLUMEN_TRAINING`. No camera library is used.

Five aligned SIDD-CC pairs provide the training patches. Scene 0181 is
held out. Normalised wavelet coefficient mean squared error on that scene
was 0.9772 at input and 0.5613 after prediction. The colour script generates
graded crops from the Sony, Fuji and Nikon CC0 fixtures. On held-out Canon
crops, curve RMSE on a 0–1 scale was 0.0632 for the previous mapping and
0.0420 for the fitted weights. Both are small component tests. They do not
measure whole-image perceptual quality across camera families.

## Model and data credits

- [PP-MobileSeg-Base](https://huggingface.co/srom5/pp-mobileseg-base-ade20k-onnx)
  by PaddlePaddle / PaddleSeg, converted to ONNX by srom5, Apache-2.0.
  The [scene converter](../scripts/scene_model.py) folds static shapes,
  changes precision and reduces final logits to class indices on device.
- [Face Parsing](https://huggingface.co/mlboydaisuke/Face-Parsing-CoreML)
  from [zllrunning](https://github.com/zllrunning/face-parsing.PyTorch),
  Core ML conversion by mlboydaisuke, MIT per model card.
- [LaMa](https://huggingface.co/mlboydaisuke/LaMa-CoreML) by
  [Suvorov et al.](https://github.com/advimman/lama), Core ML conversion
  by mlboydaisuke, Apache-2.0 per model card.
- [SIDD-CC](https://huggingface.co/datasets/MhdMohammadi/SIDD-CC),
  Mohammadi et al., *Why Low-Light Cameras Go Color Blind*, 2026, derived
  from [SIDD](https://abdokamel.github.io/sidd/), Abdelhamed, Lin and
  Brown, *A High-Quality Denoising Dataset for Smartphone Cameras*, CVPR 2018.
- [NASA astronaut photograph](https://github.com/scikit-image/scikit-image/blob/v0.22.0/skimage/data/astronaut.png)
  via scikit-image, public domain. RAW fixture credits are in
  [tests/photos](../tests/photos/).

The project stores download manifests. Third-party weights and training
images stay out of Git. Review upstream dataset and weight terms before
distributing a bundle containing models.
