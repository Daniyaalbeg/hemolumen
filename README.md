# Hemolumen

A fast RAW photo editor for the Mac, written in [Blood](https://github.com/anomalyco/blood).

Open a folder of thousands of RAW photos, flip through them without waiting, and grade the ones you
like. *Hemo* is blood, and a *lumen* is both a unit of light and the inside of a blood vessel.

![Editing a photo with the Chrome look](docs/edit.jpg)

## What it does

- **Flips through RAW photos instantly.** The camera's own preview shows within a frame. The full RAW
  replaces it about a quarter of a second after you stop.
- **Color grading.** Light, white balance, an 8-color mixer, three grading wheels, grain and vignette.
- **15 film looks** in the style of Fujifilm's simulations, each with a strength slider. They are
  recipes made for this app, not Fujifilm's data, and won't match a camera exactly.
- **Crop and straighten**, freely or to a set shape.
- **Sharpening** that can leave skies and skin alone.
- **Culling.** Pick or reject, then export one photo or every pick as JPEG.
- **Never writes to your photos.** Edits are kept in one text file in your Library folder.

![The crop tool](docs/crop.jpg)

![The library](docs/library.jpg)

## Build and run

You need an Apple silicon Mac with macOS 26, Blood 0.0.19 and [LibRaw](https://www.libraw.org).

```sh
brew install libraw
make run
```

Then click **Open** and choose a folder or a single photo.

| Key | Does |
|---|---|
| ← → | Previous and next photo |
| Return or E / Escape or G | Edit / library |
| C | Crop. Return finishes, Escape cancels |
| P / X | Pick / reject. **Picks** at the top shows only picks |
| Space, Z or double-click | Zoom to 1:1, then drag to look around |
| \ | Before and after |
| R | Rotate |
| ⌘C / ⌘V | Copy edits to another photo. Its crop stays as it is |
| ⌘Z / ⇧⌘Z | Undo / redo |
| ⌘E | Export JPEG. With **Picks** showing, exports all of them |

Double-click a slider or color wheel to reset it.

## Which cameras

Anything LibRaw can read. Blood decodes the most common Sony and Canon files itself, with exactly the
same sensor values and in a fraction of the time:

| | LibRaw | Blood, one core | Blood, all cores |
|---|---|---|---|
| Sony A7 III, compressed ARW | 62 ms | 30 ms | 5 ms |
| Canon 5D Mark III, CR2 | 244 ms | 89 ms | 90 ms |
| Canon 5DS, CR2 | 559 ms | 268 ms | 269 ms |

That covers Sony's lossy compressed ARW and full-size Canon CR2. Lossless and uncompressed ARW, the
oldest Sony DSLRs, reduced-size sRAW, a few PowerShots, CR3 and every other brand go through LibRaw.
You can switch decoders at the bottom of the edit panel.

## How fast

An M4 Pro Mac, 10,000 photos on the internal drive, with other work running. The photos are
copies of six files, so a cold external drive will be slower the first time.

| | |
|---|---|
| List 10,000 photos | 10 to 40 ms |
| First screen of sharp thumbnails | about 0.1 s |
| Flip to the next photo | about 2 ms |
| Full RAW after you stop flipping | about 0.3 s |
| Move a color slider | 7 to 8 ms |
| Move the sharpening or straightening slider | about 12 ms |

- **Flipping never waits for RAW.** Background threads decode the previews of the photos around you.
- **Every color adjustment becomes one matrix, one curve and one color cube.** A slider costs the
  same however many others are in use.
- **Sharpening and cropping are kept.** They run before color, so they aren't redone while you grade.

## Not yet

Lens corrections, noise reduction, masks, `.cube` files, export formats other than JPEG, and camera
details in exported files.

Some cameras correct lens distortion in their own JPEGs, such as Sony's RX series and Nikon's Z. As
Hemolumen doesn't yet, the framing visibly changes when the RAW replaces the preview, most of all on
tight crops.

## The code

| File | Does |
|---|---|
| `preview.blood` | Finds the JPEGs inside a RAW file |
| `sensor.blood` | Blood's own decoders: Sony compressed ARW, Canon CR2 |
| `raw.blood`, `native/libraw_shim.c` | LibRaw, the one outside library |
| `scene.blood` | Black level, white balance, highlight recovery, demosaic |
| `frame.blood`, `sharpen.blood` | Crop, straighten and sharpen |
| `develop.blood`, `look.blood` | Sliders, color and the film looks |
| `desk.blood`, `host.blood` | Background work, caches, the window loop |
| `app.blood`, `view.blood` | State and interface |
| `store.blood` | Saved edits: `~/Library/Application Support/Hemolumen/edits.tsv` |

```sh
make check                                       # types, lint, unit tests
build/hemolumen --race FILE...                   # LibRaw against Blood, with every value compared
build/hemolumen --same FILE...                   # the same, from file to finished scene
build/hemolumen --chew FILE...                   # damaged copies of a file
build/hemolumen --crop FILE...                   # crops line up between preview and RAW
build/hemolumen --tour FOLDER OUTPUT/live        # timings in a real window
build/hemolumen --tour FOLDER OUTPUT/pictures    # the screenshots above
build/hemolumen --try FOLDER OUTPUT/try          # real mouse and key events, checked
build/hemolumen --try FOLDER OUTPUT/swap         # switch folders while they load
```

## Credits

RAW decoding for most cameras: [LibRaw](https://www.libraw.org). The photos in the screenshots are
public domain samples from [raw.pixls.us](https://raw.pixls.us).

[MIT license](LICENSE).
