# The `hemolumen` command

Search, cull, grade and export photos from a terminal, a script or an agent. It is the app itself: a word after its
name makes it a command, and a folder, a photo or nothing opens the window.

```sh
make install-cli                       # links it into ~/.local/bin; BIN=/somewhere/else to change that
hemolumen help
hemolumen help render                  # one command and its options
```

Agents have a guide of their own, [SKILL.md](../skills/hemolumen/SKILL.md), which `hemolumen skill` prints.

## Commands

| | |
|---|---|
| `library [QUERY...]` | Search the saved index across drives, including disconnected folders. Supports `--stars N`, `--collection NAME`, `--from` and `--limit` |
| `backup`, `recover [FILE]` | Verify, list and restore local recovery copies |
| `relink OLD NEW` | Verify and update an indexed folder location |
| `versions PHOTO` | Create, adjust, undo or apply named virtual copies |
| `xmp PHOTO` | Exchange ratings and manual keywords |
| `tag PHOTO...` | Classify locally or append a manual keyword |
| `similar PHOTO` | Rank indexed images or face crops by visual similarity |
| `people [PHOTO]` | Confirm or remove a label and review likely matches |
| `presets [PHOTO]` | List, save, star, share or import recipes and 3D LUTs |
| `list [FOLDER\|PHOTO...]` | Paths, dates, camera, ISO, marks and settings. 200 at a time unless `--limit` says otherwise |
| `cull FOLDER` | Group bursts and near-duplicates, estimate focus and blinks, and suggest keepers |
| `calibrate PHOTO` | Store the current primary adjustments for this camera model |
| `info PHOTO...` | The same with lens, size and brightness, which takes developing it |
| `render PHOTO [NAME=VALUE...]` | A JPEG to look at. Settings given here are tried out, not saved |
| `sheet [FOLDER\|PHOTO...] [NAME=VALUE...]` | Many photos on one numbered JPEG. Use `--looks` or `--recipes` to compare styles on a single RAW |
| `set PHOTO... NAME=VALUE...` | Change settings |
| `reset PHOTO...` | Put them all back, except turns |
| `copy FROM TO...` | Give photos the settings of another, without its crop unless you add `--with-crop` |
| `pick`, `reject`, `unmark PHOTO...` | Culling marks |
| `undo` | Undo a command that changed photos, up to 100 back. Recipe library changes are separate |
| `masks PHOTO` | Read the photo’s mask layers as a JSON array |
| `export PHOTO... --to FOLDER` | Write JPEG, TIFF, PNG or HEIF with colour and metadata options |
| `open FOLDER\|PHOTO` | Show it in the window, opening the app if need be |
| `status`, `quit` | What the window is showing, and closing it |
| `settings [WORD]`, `looks` | What there is to set, with ranges and defaults |
| `skill` | The guide for agents |

A PHOTO is a RAW file, a folder for everything in it, or `current` for the one in the window. `--picks`,
`--rejects`, `--unmarked`, `--edited` and `--unedited` narrow a folder down.

## Recovery and moved folders

Close the window to take a snapshot, restore data or relink a folder. These operations
use the same application lock as commands and the desktop editor.

```sh
hemolumen backup --json
hemolumen recover --json
hemolumen recover edits.tsv --dry-run
hemolumen recover edits.tsv
hemolumen relink /Volumes/Old/Trip /Volumes/New/Trip --dry-run
```

A restore verifies the selected copy and preserves the previous live file. JSON
`retained` is the location of that file, or null if none was saved. Add `--previous`
to restore the older generation. Backups are local, per file, and contain no originals.
The backup command checks for missing mask and LUT files, including references
in command history, saved copies and recipes.
An older two-file library migrates on first save. Avoid opening the migrated book
in an older editor. Relinking verifies every indexed fingerprint and rejects path
collisions. Run again without `--dry-run` to save the paths.

## Versions, tags and sidecars

```sh
hemolumen versions A.RAF --save Evening
hemolumen versions A.RAF --save Dusk --variant Evening exposure-=0.4
hemolumen versions A.RAF --edit Dusk look=chrome
hemolumen versions A.RAF --undo Dusk
hemolumen export A.RAF --variant Dusk --to Delivery --format tiff
hemolumen render A.RAF --variant Evening
hemolumen versions A.RAF --apply Evening
hemolumen tag Trip --dry-run
hemolumen tag Trip --visual
hemolumen similar A.RAF --limit 12 --json
hemolumen similar A.RAF --face 1
hemolumen people A.RAF --face 1 --name Sam
hemolumen people --name Sam --json
hemolumen library person:sam
hemolumen people A.RAF --face 1 --forget
hemolumen tag A.RAF B.RAF --keyword Family
hemolumen library tag:family faces --json
hemolumen xmp A.RAF --import A.xmp
hemolumen xmp A.RAF -o reviewed.xmp
```

Versions share a RAW fingerprint and include framing, colour, LUT and mask references.
Saving a duplicate name is refused. Use `--variant` with `--save` to start
from another copy. Each copy supports settings, `--preset` and `--masks`
and retains its own last 100 changes. The main edit and flags stay intact.
Use `versions PHOTO --undo NAME` for a copy, or `undo` after applying one to
the main edit. The window groups copies under **Recipes → Versions of this photo**.

Vision tags and face counts are separate from manual keywords. `--visual` saves
compact scene and face descriptors under `visual-v1` for optional offline searches.
The folder is disposable. Delete it to remove those descriptors. Face search
compares up to eight crops at least 24 pixels across per preview, numbered from
left to right. Review suggestions before confirming a face label. Scores
measure visual similarity and can reflect lighting or background. The app does
not automatically name people.

Use `people` to list confirmed names. After labelling an example, `people --name Sam`
returns confirmed photos separately from suggestions for review. It compares
unlabelled crops against up to 16 confirmed examples and shows the closest crop
per photo with cosine similarity of at least 0.8. This score is not a probability
of identity. Confirm a suggestion by labelling that face explicitly. Only confirmed
names match `person:sam` in the library or the command line. Confirmed labels
stay in the local catalogue and recovery copies. A name entered as a manual
keyword will appear in exported XMP. Removing the visual index
disables suggestions until you index the photos again.

XMP import reads a 0–5 rating and merges Dublin Core subject keywords. It skips
unrelated fields, including Lightroom develop settings. Export writes a new file
with only the current rating and manual keywords. Use a separate filename to
preserve the original sidecar. For Google originals see [import options](google.md).

## Library and recipes

```sh
hemolumen library camera:sony date:2018-03 'iso>=400' --stars 3 --json
hemolumen library --collection Shortlist --json
hemolumen presets --import Warm.cube
hemolumen set A.ARW --preset Warm.cube look-strength=60 bloom=15
hemolumen presets --save Summer A.ARW
hemolumen presets --favorite Summer
hemolumen presets --favorites --json
hemolumen presets --share Summer -o Summer.hrecipe
hemolumen presets --import Summer.hrecipe
hemolumen presets --json
hemolumen sheet A.ARW --recipes --favorites --json
hemolumen sheet A.ARW --looks
hemolumen sheet ~/Pictures/trip --preset Summer
hemolumen set ~/Pictures/trip --picks --preset Summer exposure+=0.2 --dry-run
hemolumen set ~/Pictures/trip --picks --preset Summer exposure+=0.2
```

Open folders in the app to index their metadata. The `library` command searches saved records and
doesn't check whether an original is currently connected. Use the window to create collections
and rate photos.

`presets --import` adds a look to the library without changing the open photo. A `.hrecipe`
includes any required LUT and leaves out the source photo, its path and its framing. If a recipe
name is taken, import adds a numeric suffix. Use the exact name returned by the command with
`--preset`. Use `--unfavorite NAME` to remove a star.

A saved grade keeps the target's framing and replaces its other settings. A standalone LUT
replaces only the film look and sets strength to 100%. Additional settings apply afterwards.
Use `look=natural` to clear a LUT. Preview a grade using `render` or `sheet`, then apply it
with `set`. Omit `--picks` to include the entire folder tree.

`sheet PHOTO --recipes` shows the current grade first, followed by favourites, then other
saved grades and LUTs. Add `--favorites` to omit unstarred entries. The default is 24 cells.
Use `--limit` for up to 64, `--from` to skip cells and `--columns` and `--cell` for layout
and pixel size. The JSON result gives each tile's number, recipe name and settings.
`sheet PHOTO --looks` compares Natural and the 20 built-in looks.
The original numeric IDs 0–15 still work. IDs 16–20 are Portra 400, Gold 200, Ektar 100, 800T and 50D.

### Culling and colour

`hemolumen cull FOLDER --json` returns a read-only analysis. For each analysed
photo, `group` and `count` identify similar frames in this run. `burst` means
there was also a close capture-time match. `focus` runs from 0 to 100. `faces`
is −1 if Vision was unavailable. `closed` counts possible blinks, `soft` flags
low sharpness and `score` includes a blink penalty. A reject never receives
`best`. Review the suggested frames before changing marks.

```sh
hemolumen render A.RAF --scope parade
hemolumen render A.RAF --scope waveform
hemolumen render A.RAF --scope vectorscope
hemolumen render A.RAF --clip
hemolumen render A.RAF --profile p3 --proof paper.icc
hemolumen set A.RAF primary-red=10 primary-blue=-4
hemolumen calibrate A.RAF
hemolumen set B.RAF --calibration
hemolumen set B.RAF --match reference.jpg
hemolumen render B.RAF --at 0.4,0.4 denoise=70
```

Scopes sample the selected output space. The proof is an sRGB preview.
Clipping warnings apply after proofing. Matching sets the RGB curves and
resets the master curve. It accepts a neutral RAW reference or an image
readable by ImageIO. Apply the match as a separate edit. The denoise value
blends the learned wavelet filter from 0 to 100 on RAWs with measured noise.

### Local masks

```sh
hemolumen masks A.RAF > original.json
printf '%s\n' '[{"kind":"linear","x":0.5,"y":0.1,"end_x":0.5,"end_y":0.6,"exposure":-0.7}]' > sky.json
hemolumen set A.RAF --masks sky.json --dry-run
hemolumen set A.RAF --masks sky.json
hemolumen render A.RAF
hemolumen set A.RAF --masks original.json
```

Use `hemolumen set A.RAF --auto subject` to append a foreground mask.
Use `background` for its complement or `people` for people only. The other
regions are `skin`, `hair`, `vegetation` and `sky`. Selection layers start at
+0.5 EV except sky, which starts at −0.5 EV. `--auto portrait` retouches
facial skin with no exposure change. Use opacity to adjust the strength.
Preserve the opaque `alpha` string and use `points` for additions and erasures.

Run `make models` once for the [local models](ml.md). Use a painted Remove
layer to generate a replacement. Here is an example on a photo with no masks.

```sh
printf '%s\n' '[{"kind":"remove","feather":15,"points":[{"x":0.42,"y":0.6,"radius":0.04}]}]' > brush.json
hemolumen set A.RAF --masks brush.json
hemolumen set A.RAF --generate 1
hemolumen render A.RAF
```

Layer numbers start at 1. Use a separate command for generation. A dry run
performs inference without saving a layer. Preserve the entire `fill` object,
the stroke geometry and feather on round trips. To repaint, undo generation
first. Repairs have no inversion. The maximum mask file size is 12 MB.

`set --masks` replaces the entire stack. `[]` clears it. The maximum is eight layers.
`masks PHOTO --json` wraps the array in the usual response object under `masks`.
All positions refer to the upright original before rotation and cropping.

| Field | Range and meaning |
| --- | --- |
| `kind` | `brush`, `linear`, `radial`, `luminosity`, `subject`, `sky`, `background`, `people`, `skin`, `hair`, `vegetation`, `portrait`, `heal` or `remove` |
| `enabled`, `invert` | Boolean switches, initially true and false respectively |
| `x`, `y`, `end_x`, `end_y` | 0–1, top left origin. Linear start and end, or ellipse centre and bounding corner |
| `low`, `high` | 0–100 brightness range, low first |
| `points` | Up to 4,096 brush points with `x`, `y`, optional `radius` (0.003–0.25 of photo height), `start` and `erase` booleans |
| `exposure` | −4 to +4 stops |
| `warmth`, `saturation` | −100 to +100 |
| `opacity`, `feather` | 0–100% |

### Export

```sh
hemolumen export A.RAF --to prints --format tiff --profile adobe-rgb --metadata
hemolumen export A.RAF --to proofs --format png --profile p3 --size 2048
hemolumen export A.RAF --to phone --format heif --quality 90
```

`--format` accepts `jpeg` (default), `tiff`, `png` or `heif`. TIFF and PNG retain
16-bit precision. JPEG and HEIF accept `--quality` from 1 to 100, default 93.
`--profile` accepts `srgb` (default), `p3` or `adobe-rgb`. The renderer maps
colours into that gamut before encoding and embeds its profile. `--metadata` includes available camera and
exposure fields and excludes GPS. Existing filenames get numeric suffixes.

### Delivery presets and resume

```sh
hemolumen export Trip --to proofs --size 2048 --name 'Trip-{index}-{name}' --watermark '© Studio' --save-settings web.json --resume --json
hemolumen export Trip --to proofs --settings web.json --resume --json
```

A preset contains output options, naming and watermark text. It excludes paths
and filters. Use a new file for `--save-settings`. A name template is a filename
stem. `{index}` starts at 0001, `{name}` is the source stem and the format supplies
the extension. A watermark is one line, at most 512 UTF-8 bytes, at bottom right.

Use `--resume` on the initial export and retries. Keep the order and filters
unchanged for stable numbering. Each completed output gets a local receipt in
`exports-v1`. Reuse requires the same source fingerprint, saved work, destination
and settings, plus matching output size and checksum. Missing or changed
outputs are rendered again using an unused name. If interrupted between publishing
and recording a file, the retry can create an additional numbered copy.

Even on failure, JSON includes `files` for successful outputs, `reused` for the
number verified on disk and `unrecorded` for completed outputs missing a receipt.
The `failed` array identifies sources to retry. A scan with inaccessible subfolders
stops with `incomplete-scan` before processing photos.

## Settings

Use `horizontal` or `vertical` for perspective and `distortion` for radial lens
correction, each from −100 to 100 in whole steps. All three travel with the crop.


`name=value` sets, `name+=value` and `name-=value` add and subtract, and `name=default` puts one back.
A number that is out of range is refused; a sum that is stops at the end of the range. Several settings
in one command are one change: if one is wrong, none are made.

`crop` takes a shape (`4:5`), a shape around a point (`4:5@0.6,0.5`), a frame (`LEFT,TOP,WIDTH,HEIGHT`, in
shares of the photo) or `none`.

For `curve`, `red-curve`, `green-curve` and `blue-curve`, set five comma-separated output percentages
at input levels 0, 25, 50, 75 and 100. The master curve runs first. Use `curve=default` to reset
just the master. Bloom, halation and grain range from 0 to 100. Grain size ranges from 1 to 5.

```sh
hemolumen render A.ARW look=chrome curve=3,21,50,79,98 red-curve=2,26,50,73,98 \
  bloom=12 halation=15 grain=10 grain-size=2
```

`hemolumen settings` lists all 63 settings, with ranges and defaults.

## Answers

Results go to standard output, and remarks to standard error. `render` and `sheet` put the picture's path
on the first line. With `--json`, standard output is one
object on one line:

```json
{"version":1,"ok":true,"command":"set","changed":1,"unchanged":0,"dry_run":false,"total":1,"photos":[]}
{"version":1,"ok":false,"code":"invalid-value","message":"exposure goes from -5 to 5, so it can't be 9."}
```

| Exit code | |
|---|---|
| 0 | Done, or there was nothing to do |
| 1 | Not done |
| 2 | The command makes no sense: `usage`, `unknown-setting` or `invalid-value` |
| 3 | It needs the window, and that isn't open: `not-running` |

A `conflict` means the starting photo or edit changed while work was running.
If a command returns `no-answer`, inspect the saved result before trying again.
The window may have saved the change before the connection closed.
Other codes include `not-found`, `not-raw`, `unreadable`, `exists`, `not-saved`, `nothing-to-undo`,
`incomplete-scan`, `replaced` (the file is another photo now than when the window opened its folder), `busy` (a slider is
being dragged, or that photo is being cropped), `outdated` (the open window is another
version) and `failed`.

## With the window open, and without

One program at a time may write the saved edits, `edits.tsv`: whoever holds the file `lock` next to it.

- **Open:** the window holds the lock and listens on `control.sock`, in the same folder. A command sends
  its change there. The window applies it like one of yours, so it shows at once and ⌘Z undoes it, and
  says at the top that a command did it.
- **Closed:** the command takes the lock for a moment and changes the file itself, by the same code.

A second window can't open: it asks the first to show the folder instead. The socket is a Unix one, in a
folder of yours, and answers only programs that run as you. Nothing listens on the network.

Looking works even where that folder can't be written, as in a sandbox. Changing needs to write there.

`render` develops the RAW by the same steps as the window, and gives the same pixels. The exception is
Fujifilm's X-Trans: LibRaw reads those, and its result differs a little from one time to the next, in the
window as well. Multi-photo sheets start from each camera JPEG where possible. Both
`sheet --looks` and `sheet --recipes` develop the RAW once per lens correction setting.

`HEMOLUMEN_HOME` names another folder for the saved edits, to try things without touching yours.

## How fast

An M4 Pro Mac. The 10,000 photos are links to nine files on the internal drive that had been read before,
and commands open every file they are about, so a cold or external drive will be slower.

| | |
|---|---|
| Change one photo | about 15 ms |
| List 10,000 photos | 0.13 s |
| Change 10,000 photos | 0.15 s, or 0.2 s with the window open |
| Render a 24-megapixel photo at 1500 pixels | 0.1 s |

`crop`, except for `none`, and `straighten` need the photo's exact shape, so each photo is developed first,
with `--dry-run` as well: about 0.1 s each.
