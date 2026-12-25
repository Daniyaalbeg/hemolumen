# Hemolumen

A fast RAW photo editor for the Mac, written in Blood.

```sh
make run
```

Click **Open** and choose a folder, on your Mac or an external drive. Folders inside it are included.
Your photo folders are only ever read.

| Key | Does |
|---|---|
| ← → | Previous and next photo |
| Return or E / Escape or G | Edit / library |
| P / X | Pick / reject. **Picks** at the top shows only picks |
| Space, Z or double-click | Zoom to 1:1, then drag to look around |
| \ | Before and after |
| R | Rotate |
| ⌘C / ⌘V | Copy edits to another photo |
| ⌘Z / ⇧⌘Z | Undo / redo |
| ⌘E | Export JPEG. With **Picks** showing, exports all of them |

Double-click a slider or color wheel to reset it.

## How it stays fast

- **Flipping never waits for RAW.** Background threads decode the camera's own preview for the photos
  around you. The RAW itself is developed once you stop on a photo.
- **Every global adjustment becomes one matrix, one curve and one color cube.** A slider costs the
  same however many others are in use.
- **Only what's near you is loaded.** 10,000 photos are listed by name alone.

## The code

| File | Does |
|---|---|
| `preview.blood` | Finds the JPEGs inside a RAW file |
| `sensor.blood` | Blood's own decoders: Sony compressed ARW, Canon CR2 |
| `raw.blood`, `native/libraw_shim.c` | LibRaw, the one outside library |
| `scene.blood` | Black level, white balance, highlight recovery, demosaic |
| `develop.blood`, `look.blood` | Sliders, color and the film looks |
| `desk.blood`, `host.blood` | Background work, caches, the window loop |
| `app.blood`, `view.blood` | State and interface |
| `store.blood` | Saved edits: `~/Library/Application Support/Hemolumen/edits.tsv` |

The film looks are recipes made for this app, in the style of Fujifilm's simulations. They aren't
Fujifilm's data and won't match a camera exactly.

## Checks

```sh
make check                                   # types, lint, unit tests
build/hemolumen --race FILE...                   # LibRaw against Blood, with every value compared
build/hemolumen --same FILE...                   # the same, from file to finished scene
build/hemolumen --chew FILE...                   # damaged copies of a file
build/hemolumen --tour FOLDER OUTPUT/live        # timings in a real window
build/hemolumen --try FOLDER OUTPUT/try          # real mouse and key events, checked
```

Needs Blood 0.0.19 and LibRaw (`brew install libraw`) to build.
