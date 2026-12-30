---
name: hemolumen
description: Look at, cull, grade and export RAW photos (Sony ARW, Canon CR2/CR3 and most others) with the Hemolumen photo editor on this Mac. Use when asked to edit, color grade, match, crop, straighten, compare, pick out or export RAW photos, to try a film look on them, or to change the photo open in Hemolumen.
license: MIT
---

# Hemolumen

Hemolumen is a local RAW photo editor. The `hemolumen` command searches, previews, grades and exports photos on this Mac. Nothing is uploaded. Commands work whether or not the window is open. When it is, the person sees every
change as you make it, and can undo it there.

Photo files are never written to. Settings are kept apart from them, and `hemolumen undo` takes back
your last command.

## Find it

```sh
hemolumen --version
```

If that isn't found, the command is inside the app: `Hemolumen.app/Contents/MacOS/Hemolumen`.

## The usual way of working

1. **Find the photos.** `hemolumen list ~/Pictures/trip --json` gives each one's path, date, camera, ISO,
   mark and settings. It stops at 200; use `--from` for the next ones.
2. **Look.** `hemolumen sheet ~/Pictures/trip --json` puts 24 on one numbered JPEG and says which number is
   which file. `hemolumen render PHOTO` makes a JPEG of one. Open the file it prints and look at it: a
   setting can't be judged from its number.
3. **Try.** Give `render` settings to see them without saving anything:
   `hemolumen render PHOTO exposure=0.4 look=chrome temperature=8`
   They go on top of what the photo has; add `--before` to start from nothing. `sheet` takes settings too,
   to try one style on several photos at once.
4. **Save.** Give the same settings to `set`:
   `hemolumen set PHOTO exposure=0.4 look=chrome temperature=8`
5. **Check** with another `render`, and go on in small steps with `+=` and `-=`.

## Protect work

- Close the window before `hemolumen backup` or restoring data. List recovery copies with
  `hemolumen recover`. Check a copy first with `hemolumen recover edits.tsv --dry-run`.
  Restore only with explicit permission. Originals and preview caches are outside these backups.
- If an analysis returns `conflict` or `replaced`, read the current photo and its masks again.
  Do not replay a relative adjustment if you lost the acknowledgement.
- Save a version including framing and masks with `hemolumen versions PHOTO --save Coast`.
  Preview it with `hemolumen render PHOTO --variant Coast`. Restore with
  `hemolumen versions PHOTO --apply Coast` and undo that change with `hemolumen undo`.
  Make an independent copy with `versions PHOTO --save Dusk --variant Coast exposure-=0.4`.
  Use `versions PHOTO --edit Dusk contrast=5`, `versions PHOTO --undo Dusk` and
  `export PHOTO --variant Dusk --to FOLDER` without changing the main grade.

## Library and custom looks

- Use `hemolumen relink OLD NEW --dry-run` before relinking a moved folder with the window closed.
- `hemolumen tag PHOTO --keyword coast` adds a keyword. Use `tag PHOTO --dry-run` to check local
  suggestions or `tag FOLDER --visual` to index image and face similarity. Search with
  `library tag:coast`, `library faces` or `similar PHOTO`. Face crop suggestions require review.
- With a confirmed label, use `people PHOTO --face 1 --name Sam` and `people --name Sam`
  for local match suggestions. Only confirmed labels match `library person:sam`.
  Use `people PHOTO --face 1 --forget` to remove the label.
- `hemolumen xmp PHOTO --import FILE.xmp` merges keywords and imports the rating. Write to
  a new sidecar with `hemolumen xmp PHOTO -o FILE.xmp`.
- Framing includes `horizontal`, `vertical` and `distortion`, each from -100 to 100.

- Search the saved index with `hemolumen library camera:sony date:2024 --stars 3 --json` or
  `hemolumen library --collection Shortlist --json`. Paths may be offline. Connect the originals
  before rendering or exporting.
- `hemolumen presets --json` lists imported LUTs and saved grades by name. Try one with
  `hemolumen render PHOTO --preset Summer` or `hemolumen sheet FOLDER --preset Summer`.
  Save with `hemolumen set PHOTO --preset Summer`. A grade preserves the target's framing.
  A LUT replaces the film look. Use `look=natural` to clear it.
- Use `hemolumen presets --save Summer PHOTO` to save the current grade. Import with
  `hemolumen presets --import FILE` (.cube or .hrecipe). Star a saved grade with
  `hemolumen presets --favorite Summer`. Export a recipe with its LUT using
  `hemolumen presets --share Summer -o Summer.hrecipe`.
- Compare a single developed RAW with `hemolumen sheet PHOTO --recipes --json`. Add
  `--favorites` to narrow the sheet. The first cell shows the current grade.
- Try `curve=3,21,50,79,98` or `red-curve`, `green-curve` and `blue-curve` with five output
  percentages. For highlight glow and texture try `bloom=12 halation=15 grain=10 grain-size=2`.

## Which photos

A PHOTO is a RAW file, a folder (for every RAW in it and in the folders inside it), or `current`: the one
open in the window. When someone says "this photo", they mean `current`.

`--picks`, `--rejects`, `--unmarked`, `--edited` and `--unedited` narrow down a folder. Before changing a
whole folder, run the command with `--dry-run` to see how many photos it would touch.

## Settings

```sh
hemolumen settings              # every name, its range, default and what it does
hemolumen settings blue         # only those about blue
hemolumen looks                 # Natural and 20 film looks
hemolumen sheet PHOTO --looks   # one photo through all of them
```

- `name=value` sets, `name+=value` and `name-=value` add and subtract, `name=default` puts one back.
- `exposure` is in stops, from -5 to 5; 0.3 is a small step and 1 a large one. Most others go from -100 to
  100, where 10 is small and 40 is a lot.
- 0 already matches the brightness of the camera's own JPEG. Not every photo needs a change.
- `crop=4:5` is the largest crop of that shape, and `crop=4:5@0.6,0.5` puts it around a point: 0.6 of the
  way across, halfway down. `crop=0.1,0.05,0.8,0.8` is left, top, width and height. All are shares of the
  whole photo. `crop=none` takes it off again and leaves the colors.
- `straighten=-1.5` turns the photo counterclockwise.
- The looks are made in the style of film simulations; they are not Fujifilm's own.

## Judging a picture

`render` and `info` also give numbers, from 0 to 255 as in the finished JPEG:

- `middle` is the brightness half the picture is darker than. Many daylight photos have it around 90 to
  130. Night and snow scenes don't, and shouldn't.
- `blown_percent_rgb` is how much of the picture has red, green or blue at its limit. If lowering
  `highlights`, `whites` or `exposure` hardly changes it, the sensor itself was full there. Nothing is
  left to bring back, and it stays white: lamps, reflections and the sun usually are.
- They are measured on the picture as it was made, so small spots are averaged away in a small one. Use
  `--at` to be sure about a detail.
- `black_percent` is how much is pure black. Raise `shadows` or `blacks` if that hides something.

Look at noise and sharpness at full size: `hemolumen render PHOTO --at 0.5,0.4` shows the part around the
middle, a bit above it. `hemolumen render PHOTO --before` shows the photo without its settings.

## More than one photo

To give a set one style, grade one photo, then copy its settings and correct each for its own light:

```sh
hemolumen set A.ARW look="classic neg" contrast=10 temperature=6
hemolumen copy A.ARW B.ARW C.ARW D.ARW      # leaves their crops alone
hemolumen set C.ARW exposure+=0.4
hemolumen sheet A.ARW B.ARW C.ARW D.ARW     # do they belong together? Compare the numbers from info too
```

## Culling

Use `hemolumen cull FOLDER --json` for a read-only pass. Compare group, count,
burst, focus (0–100), closed, soft, score and best. A face count of -1 means
face analysis was unavailable. Skip unanalysed frames. Focus and blinks are
estimates. Check important choices with `render --at` before recommending them.

```sh
hemolumen pick A.ARW C.ARW
hemolumen reject B.ARW          # only a mark: the file stays where it is
hemolumen list ~/Pictures/trip --picks
```

Marks are the person's own choice. Suggest them, and only make them when asked to.

## Colour and matching

Inspect `render PHOTO --scope parade`, `--scope waveform` or `--scope vectorscope`.
Use `render PHOTO --clip` to inspect clipped highlights in red and shadows in blue.
Preview an output space and paper with `render PHOTO --profile p3 --proof PAPER.icc`.
The JPEG preview uses sRGB. The export keeps its selected colour space.
`set PHOTO --match REFERENCE.jpg` replaces the RGB and master curves in one edit.
Try `render PHOTO denoise=65 --at 0.5,0.5` for learned RAW noise reduction.
Use primary-red, primary-green and primary-blue for sensor calibration.
`calibrate PHOTO` replaces this camera model’s saved calibration. Apply it to
a single photo with `set PHOTO --calibration`.

## Local adjustments

Append a selection with `set PHOTO --auto REGION`. Choose subject, background, sky,
vegetation, people, skin or hair. Use `--auto portrait` for skin retouching with
no exposure lift. Other selections start at +0.5 EV except sky
which starts at −0.5 EV. Preserve the returned alpha string when adjusting these layers.
For repair brushes, use kind heal for blemishes or remove for local inpainting.
Use the same points and opacity as a brush, without inversion. Once a Remove
layer is painted, `set PHOTO --generate 1` fills the first layer with LaMa.
Use the actual 1-based layer number and preserve its fill data on round trips.
Run `make models` from the project root once to install the optional networks.
The editor and CLI perform inference locally.

Use `hemolumen masks PHOTO` to read the JSON array of local layers. Save it before
replacing it. Use `hemolumen set PHOTO --masks layers.json --dry-run`, then apply without
`--dry-run` and inspect a render. A file containing `[]` clears all layers. Each photo
keeps its masks when applying a preset or copying another grade.

For a centre lift, start with `[{"kind":"radial","exposure":0.5}]`. Other kinds
include brush, linear and luminosity. Positions x, y, end_x and end_y range from 0 to 1
on the upright original before edits. Brush points take x, y, radius, start and erase.
Luminosity uses low and high from 0 to 100. Each layer accepts exposure in stops
from -4 to 4, warmth and saturation from -100 to 100, feather and opacity from 0 to 100,
and the boolean switches invert and enabled.

## Export

```sh
hemolumen export ~/Pictures/trip --picks --to ~/Desktop/trip
hemolumen export PHOTO --to ~/Desktop --size 2048 --quality 85
hemolumen export PHOTO --to ~/Desktop --format tiff --profile adobe-rgb --metadata
hemolumen export PHOTO --to ~/Desktop --format png --profile p3
hemolumen export PHOTO --to ~/Desktop --format heif --quality 90
```

Export defaults to JPEG at quality 93 in sRGB. TIFF and PNG use 16 bits per channel.
Use --metadata only when camera EXIF is wanted. GPS is omitted. Export picks an unused filename.

For a batch, use `--resume` on the first run and on retries. Review `files`, `failed` and
`unrecorded` even when the exit code is nonzero. Use `--name '{index}-{name}'` and
`--watermark 'Studio'` for delivery. Save a preset with `--save-settings FILE.json` and use
it on later exports with `--settings FILE.json`.

## The window

```sh
hemolumen open ~/Pictures/trip  # opens the app if need be
hemolumen open A.ARW            # goes to that photo
hemolumen status --json         # what the person is looking at
```

Don't open or quit the window, or move it to another photo, unless that helps the person: they may be
using it.

## Answers

Results are on standard output; remarks, such as how many photos there are more, on standard error. A
picture's path is always on the first line. `--json` gives one object on one line, with `ok`, and `code` and `message`
when something went wrong. Exit codes: 0 done or nothing to do, 1 not done, 2 the command makes no sense,
3 it needs the window and that isn't open. `hemolumen help COMMAND` lists a command's options.

In a sandbox, looking works everywhere. Changing settings needs to write in
`~/Library/Application Support/Hemolumen`: when that isn't allowed, the answer is `not-saved`.

A photo that was edited in another program looks untouched here: Hemolumen doesn't read Lightroom's or
anyone else's settings.
