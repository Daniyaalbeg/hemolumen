# Hemolumen

A fast RAW photo editor for the Mac, written in [Blood](https://github.com/anomalyco/blood).

Open a folder of thousands of RAW photos, flip through them without waiting, and grade the ones you
like. *Hemo* is blood, and a *lumen* is both a unit of light and the inside of a blood vessel.

![Editing a photo with the Chrome look](docs/edit.jpg)

## What it does

- **Flips through RAW photos instantly.** The camera's own preview shows within a frame. The full RAW
  replaces it about a third of a second after you stop.
- **Color grading.** Light, white balance, an 8-color mixer, three grading wheels, grain and vignette.
- **15 film looks** in the style of Fujifilm's simulations, each with a strength slider. They are
  recipes made for this app, not Fujifilm's data, and won't match a camera exactly.
- **Crop and straighten**, freely or to a set shape.
- **Noise reduction** that measures how noisy each photo is, so a clean one is left alone.
- **Lens correction** for Sony and Canon: distortion, dark corners and color fringes, from the numbers
  the camera stores in the file.
- **Sharpening** that can leave skies and skin alone.
- **Culling.** Pick or reject, then export one photo or every pick as JPEG.
- **Works for agents too.** One command, `hemolumen`, does everything the window does.
- **Never writes to your photos.** Edits are kept in one text file in your Library folder.

![The crop tool](docs/crop.jpg)

![The library](docs/library.jpg)

Noise at ISO 32,000, before and after, at full size:

![A crop of a hedge at ISO 32,000 with and without noise reduction](docs/noise.jpg)

A PowerShot G7 X Mark III photo as its lens drew it, and corrected:

![A river bank before and after lens correction](docs/lens.jpg)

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

## For agents and scripts

The app is also a command. It lists, looks at, grades, culls and exports photos, with the window open or
closed. When it is open, you see each change as it is made, and ⌘Z undoes it.

```sh
make install-cli                                      # links `hemolumen` into ~/.local/bin
hemolumen sheet ~/Pictures/trip                       # 24 photos on one numbered JPEG
hemolumen render A.ARW exposure=0.4 look=chrome       # try settings without saving them
hemolumen set A.ARW exposure=0.4 look=chrome
hemolumen copy A.ARW B.ARW C.ARW
hemolumen undo
hemolumen export ~/Pictures/trip --picks --to ~/Desktop/trip
```

Every command takes `--json`. To teach an agent, give it [the skill](skills/hemolumen/SKILL.md):

```sh
npx skills add Daniyaalbeg/hemolumen
```

[docs/cli.md](docs/cli.md) has the details. The design follows
[Hex](https://github.com/anomalyco/hex)'s command: one that drives the open app, answers in JSON and has
fixed exit codes.

## Which cameras

Anything LibRaw can read. Blood decodes the most common Sony and Canon files itself, with exactly the
same sensor values and in a fraction of the time:

| | LibRaw | Blood, one core | Blood, all cores |
|---|---|---|---|
| Sony A7 III, compressed ARW | 62 ms | 30 ms | 5 ms |
| Canon 5D Mark III, CR2 | 244 ms | 89 ms | 90 ms |
| Canon 5DS, CR2 | 559 ms | 268 ms | 269 ms |
| Canon R6 Mark II, CR3 | 41 ms | 97 ms | 26 ms |
| Canon R5, CR3 | 72 ms | 179 ms | 48 ms |
| Canon R5 Mark II, C-RAW CR3 | 82 ms | 291 ms | 50 ms |

LibRaw reads CR3 on four cores at once, and the others on one. Over 49 CR3 files from 29 Canon models,
RAW and C-RAW, Blood took 23 ms on average and LibRaw 42.

That covers Sony's lossy compressed ARW and Canon's CR2 and CR3. Lossless and uncompressed ARW, the
oldest Sony DSLRs, reduced-size sRAW, a few PowerShots and every other brand go through LibRaw. You can
switch decoders at the bottom of the edit panel.

## How fast

An M4 Pro Mac, 10,000 photos on the internal drive, with other work running. The photos are
copies of six files, so a cold external drive will be slower the first time.

| | |
|---|---|
| List 10,000 photos | 10 to 40 ms |
| First screen of sharp thumbnails | about 0.1 s |
| Flip to the next photo | 2 to 5 ms |
| Full RAW after you stop flipping | 0.3 to 0.4 s |
| Zoom to 1:1 | about 0.2 s |
| Move a color slider | 7 to 10 ms |
| Move the sharpening or straightening slider | about 15 ms |
| Move a noise slider at 1:1 | about 35 ms |

- **Flipping never waits for RAW.** Background threads decode the previews of the photos around you.
- **Every color adjustment becomes one matrix, one curve and one color cube.** A slider costs the
  same however many others are in use.
- **Noise reduction, sharpening and cropping are kept.** They run before color, so they aren't redone
  while you grade.

## Lens correction

**As shot** corrects what the camera corrected in its own JPEG, so nothing moves when the RAW replaces
the preview. **Full** corrects everything the file has numbers for. **Off** shows what the lens drew.

- Sony files have had them since about 2014, for lenses the camera knows. Most Sony bodies already even
  out dark corners in the RAW itself, so Hemolumen leaves those alone unless the camera's setting was
  off. The RX100 III doesn't, and its corners stay a little dark.
- Canon CR3 files have them, and so do CR2 files from some bodies since 2012, such as the 80D.
- For other cameras that straighten their JPEGs, such as Nikon's Z, Hemolumen works out the distortion
  by comparing the RAW with the JPEG.
- Older cameras and lenses the camera doesn't know aren't corrected, and there are no sliders to do it
  by hand yet.

Neither company documents these numbers. How they are read was checked by measuring the RAW against the
JPEG: over 107 sample files, the two are usually within 2 pixels of each other in a 6000-pixel photo,
and within about 6 near the edges.

## Not yet

Masks, `.cube` files, correcting a lens by hand, export formats other than JPEG, and camera details in
exported files.

## The code

| File | Does |
|---|---|
| `preview.blood` | Finds the JPEGs inside a RAW file |
| `sensor.blood`, `crx.blood` | Blood's own decoders: Sony compressed ARW, Canon CR2 and CR3 |
| `raw.blood`, `native/libraw_shim.c` | LibRaw, the one outside library |
| `scene.blood` | Black level, white balance, highlight recovery, demosaic |
| `lens.blood`, `gauge.blood` | Lens correction, and measuring a RAW against its JPEG |
| `frame.blood`, `noise.blood`, `sharpen.blood` | Crop, straighten, noise reduction and sharpening |
| `develop.blood`, `look.blood` | Sliders, color and the film looks |
| `desk.blood`, `host.blood` | Background work, caches, the window loop |
| `app.blood`, `view.blood` | State and interface |
| `cli.blood`, `words.blood`, `skill.blood` | The command, the names of its settings, and the guide for agents |
| `control.blood` | Changing photos from outside: the lock, the socket and undo |
| `still.blood` | Pictures without a window: renders, sheets and their numbers |
| `store.blood` | Saved edits: `~/Library/Application Support/Hemolumen/edits.tsv` |

```sh
make check                                       # types, lint, unit tests
make check-live PHOTOS=FOLDER                    # commands against an open window
build/hemolumen --race FILE...                   # LibRaw against Blood, with every value compared
build/hemolumen --same FILE...                   # the same, from file to finished scene
build/hemolumen --chew FILE...                   # damaged copies of a file
build/hemolumen --crop FILE...                   # crops line up between preview and RAW
build/hemolumen --lens FILE...                   # what was corrected, and how far off the JPEG it still is
build/hemolumen --agree FILE...                  # half-size and full-size RAWs are framed and lit alike
build/hemolumen --noise FILE...                  # how noisy a photo is
build/hemolumen --tour FOLDER OUTPUT/live        # timings in a real window
build/hemolumen --tour FOLDER OUTPUT/pictures    # the screenshots above
build/hemolumen --try FOLDER OUTPUT/try          # real mouse and key events, checked
build/hemolumen --try FOLDER OUTPUT/swap         # switch folders while they load
```

## Credits

RAW decoding for most cameras: [LibRaw](https://www.libraw.org). Blood's CR3 decoder was written from
Alexey Danilchenko's work in LibRaw and Laurent Clévy's [notes on CR3](https://github.com/lclevy/canon_cr3),
and reading the lens numbers builds on [ExifTool](https://exiftool.org) and
[darktable](https://www.darktable.org). The photos in the screenshots are
public domain samples from [raw.pixls.us](https://raw.pixls.us).

## License

[MIT](LICENSE), apart from two files that were written from LibRaw's code and are under its
[CDDL 1.0](LICENSES/CDDL-1.0.txt): `src/crx.blood`, the CR3 decoder, and `native/masked_border.h`, a few
lines that find the covered edge of a Canon sensor. If you share a changed version of either, share its
source under the same license.
