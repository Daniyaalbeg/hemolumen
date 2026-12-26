# Hemolumen architecture

Hemolumen is one Blood package. The signed Mac app and the command line
run the same binary. The window owns interactive state. Workers read
originals, develop photos and write snapshots. LibRaw supplies sensor data. Little CMS handles print proofing. Apple frameworks provide Vision, Metal and ImageIO.

## Dependencies

Each directory under `src/` has a compiler batch in [package.blood](package.blood).
The table lists what each layer can build on, including the dependencies
of the named layers.

| Layer | Built on | Responsibility |
|---|---|---|
| [core](src/core) | Blood and image | Pixel buffers, scene geometry, transfer functions, noise |
| [gpu](src/gpu) | Blood | Typed Metal service boundary |
| [decode](src/decode) | core | Sensor decoders, JPEG extraction, metadata and lens measurements |
| [develop](src/develop) | core, gpu | Edits, film looks, LUTs, detail processing, CPU and Metal dispatch |
| [library](src/library) | decode, develop | Catalogue, edit file and portable recipe formats |
| [host](src/host) | library | File access, decode jobs, caches, sheets and stills |
| [editor](src/editor) | host | Editor state, views, work planning and persistence |
| [verify](src/verify) | host | Decoder comparisons, image measurements and diagnostics |
| [desktop](src/desktop) | editor, verify | Window lifetime, worker supervision, commands and UI trials |
| [cli](src/cli) | desktop | Program entry, arguments, agent guide and output |
| [tests](src/tests) | All production layers | Unit and property tests |

`make check-layers` inspects actual edges from `blood map`. It then stages
each production layer with only its permitted sources and runs `blood check`
on that package. It removes UI packages from the staged manifest and lock
for non-UI layers. This catches references that don't occur in the call graph,
including type-only dependencies. The working package and lock stay intact.

Keep Blood and native sources within 750 lines per file. When adding a
dependency, put the shared concept in its owning layer. Update the graph in
[scripts/architecture.py](scripts/architecture.py) and this table together
if a new direction really is needed. The lint check rejects all warnings and
new advice. The only exceptions are eleven named value types with explicit
byte limits in [scripts/lint.py](scripts/lint.py). Review those limits when
changing the footprint of edits or pixel kernels.

## One photo through the renderer

1. [Input](src/host/input.blood) reads a RAW through the built-in decoders or
   [LibRaw](native/libraw_shim.c). The half-resolution scene supplies framing,
   lens and exposure measurements, including for full-resolution exports.
   [Lossless X-Trans](native/raf.c) reads 14-bit words or decodes compressed strips concurrently. The
   native preview uses 2×2 cells. Full resolution runs two Metal passes for
   directional green and green-relative chroma. Unsupported layouts and
   failed GPU commands use the LibRaw path. The CLI checks unpacked
   sensor values against LibRaw separately from demosaicing.
   Headerless RGB uses its own sRGB primaries and transfer function.
2. [Detail](src/develop/detail.blood) frames the linear half-float scene,
   reduces noise and sharpens at the output scale. The window and contact
   sheets reuse intermediate scenes while inputs match. A single-use render
   releases the intermediates as it goes. Replacing a scene invalidates its cache.
   [Local adjustments](src/develop/masks.blood) act on a temporary linear
   scene after detail processing. Stroke vectors are rasterised onto a 1024²
   coverage plane and bilinearly sampled. Gradients use the inverse frame
   transform. A photo holds a 64-bit key for an immutable, versioned JSON
   snapshot. The editor writes it before changing the edit book. The undo
   stack and cached previews use the same key. Recipes omit it.
   Vision and Core ML selections use a 512², six-bit alpha plane with
   editable strokes. Portrait smoothing extends the zoom rectangle by at
   most six pixels per layer. Classic repair brushes need the framed scene.
   Generated fills replay a bounded source-space patch in linear camera
   light, so the renderer never calls Core ML. The same snapshot serves
   thumbnails, previews, zoom and export.
   [On-device inference](docs/ml.md) runs on demand. Blood schedules
   analysis, samples tiles and applies the models' output. Its SIMD network
   runs inside the three finest wavelet bands. A separate colour regressor
   predicts five editable knots per channel. Both ship as numeric weights.
   The host bridges to Vision and Core ML for larger networks.
3. [Colour](src/develop/develop.blood) builds a camera matrix, an 8,192-entry
   tone table and a 33³ colour table. Curves, looks and imported LUTs are
   composed in Blood. The output stage applies the matrix, optional diffusion,
   vignette, tone and colour tables, grain and dither, then quantizes once.
4. [Film](src/develop/film.blood) extracts exposed highlight energy before
   tone mapping. A wide blur gives bloom, and a tighter, warm spill gives
   halation. Three horizontal and vertical box-filter pairs approximate each
   blur. The 1:1 viewport includes a margin around the visible pixels and
   aligns its mask grid, grain and dither with the full photo.
5. [Metal](native/metal.m) accelerates frames with bloom or halation on
   supported GPUs. It consumes the same matrix and tables as the CPU.
   Command buffers and scratch storage belong to each call. A completed
   command copies the result back. An unavailable GPU, allocation failure
   or failed command falls back to CPU. Ordinary frames skip the diffusion
   buffers and use the CPU SIMD path.
6. [Export](src/host/export.blood) shares preparation and framing with
   stills. TIFF and PNG select a 16-bit CPU output before dither. The
   linear gamut test runs in the destination primaries before output encoding.
   The [ImageIO writer](native/export.m) tags those samples with their profile,
   copies selected EXIF fields on request and publishes with an exclusive
   rename to prevent overwriting an existing destination.

`HEMOLUMEN_RENDERER=cpu` forces the reference implementation.
`HEMOLUMEN_METAL_TRACE=1` logs completed dispatches to standard error.
`make check-metal` requires a real GPU completion for every parity case.

[Stills](src/host/still.blood) provides the single-photo renderer for CLI
previews. [Contact sheets](src/host/sheets.blood) reuse one
developed scene per lens setting. The editor can render only the visible
region while zooming. Embedded camera JPEGs keep their camera processing
and skip RAW detail passes. They allow fast browsing while the RAW develops.
A cached preview from the old glow model is usable offline. Reconnecting
the original lets current rendering replace it under a new key.

## Scheduling and persistence

Culling is opt-in. The window queues one preview at a time after visible
cells, stores only the scores and visual hash, and ranks in bounded time
per frame with capture-time and hash-band indices. User marks remain
independent. Full-resolution comparison and automatic selections use the
heavy job queue. Folder rounds and request generations discard stale
results. Reference matches also verify the starting edit before applying.

[The window loop](src/desktop/window.blood) owns the mutable editor and
its image handles. [The planner](src/editor/plan.blood) replaces outstanding
interactive requests when the selection changes. [Workers](src/host/desk.blood)
take jobs under a short lock, release it before processing pixels, send results
and wake the window. A folder generation on each result prevents late jobs
from populating a newly opened folder.

The window holds the application lock while it is open. [Commands](src/desktop/control.blood)
use its local socket. A standalone command takes the lock itself.
[Autosave](src/editor/persistence.blood) allows one immutable snapshot at a time.

- The UI updates its lookup table and copies only the dirty stores into the
  snapshot. The writer serializes and atomically replaces each file separately.
- Later edits set the dirty flags again. A successful acknowledgement leaves
  those flags alone. A failed write marks the affected store dirty for retry.
- Commands that need consistent disk state, folder switches and shutdown drain
  outstanding writes before a synchronous flush. A store that failed to load
  stays protected. Unidentified photos stay pending until their IDs are known.

The file formats are unchanged. A snapshot still costs time proportional to
the size of the dirty store. The tour measures this cost on the window thread.

## Verification

`make check` builds, checks types and layer boundaries, runs lint and tests and
compares the generated agent guide with the tracked copy. `make verify` also
packages and verifies the signed app, then runs the following isolated suites.

| Command | Checks |
|---|---|
| `make check-pictures` | Twelve camera references, seven CPU versus automatic renderer cases, and profile-tagged exports checked for colours outside sRGB |
| `make check-metal` | Mandatory Metal execution, native RAF crops, Vision selections, culling and edit round trips |
| `make check-window` | Mouse and key events, exports, restart, offline browsing, folder switching and live CLI commands |
| `make check-performance` | Fresh 10,000-entry catalogue, 120 timed flips, slider interaction and autosave handoff |

[The photo manifest](tests/photos/sources.tsv) pins four CC0 originals from
[raw.pixls.us](https://raw.pixls.us) by SHA-256. The runner downloads them
to `build/photo-sources/` or reads an exact local set from `RAW_FIXTURES`.
The eight neutral and graded JPEGs come from the pre-refactor renderer.
The four diffusion references come from the reviewed linear CPU path.
The comparison fails above 0.15 mean absolute error in any channel or a
peak difference above 20 on the 8-bit scale. Inspect the candidate and
amplified difference in `build/photo-results/` after a failure. For intentional
changes review the old and new photos at the same scale, document the reason
and replace only the affected references. The runner never updates them.

[Budgets](tests/photos/budgets-ms.json) are in milliseconds. The tour uses
hard links to four originals, a temporary home and one OpenMP thread for
LibRaw. It stops on a Sony photo for the editing portion. It measures the
actual app loop with repeated file data. Unique RAWs on external storage
need a separate drive test. See `build/tour.log` for the full distribution
summary. The [Mac workflow](.github/workflows/check.yml) runs the same
verification on pushes and pull requests. A runner without Metal checks the
CPU fallback. Use `make verify REQUIRE_METAL=1` on a GPU-equipped Mac.
