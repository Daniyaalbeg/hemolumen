# The `hemolumen` command

Everything the app does, for a terminal, a script or an agent. It is the app itself: a word after its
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
| `list [FOLDER\|PHOTO...]` | Paths, dates, camera, ISO, marks and settings. 200 at a time unless `--limit` says otherwise |
| `info PHOTO...` | The same with lens, size and brightness, which takes developing it |
| `render PHOTO [NAME=VALUE...]` | A JPEG to look at. Settings given here are tried out, not saved |
| `sheet [FOLDER\|PHOTO...] [NAME=VALUE...]` | Many photos on one numbered JPEG, with settings to try. With `--looks`, one photo through every film look |
| `set PHOTO... NAME=VALUE...` | Change settings |
| `reset PHOTO...` | Put them all back, except turns |
| `copy FROM TO...` | Give photos the settings of another, without its crop unless you add `--with-crop` |
| `pick`, `reject`, `unmark PHOTO...` | Culling marks |
| `undo` | Take back the last command that changed something, up to 100 back |
| `export PHOTO... --to FOLDER` | Finished JPEGs, with `--size` and `--quality` |
| `open FOLDER\|PHOTO` | Show it in the window, opening the app if need be |
| `status`, `quit` | What the window is showing, and closing it |
| `settings [WORD]`, `looks` | What there is to set, with ranges and defaults |
| `skill` | The guide for agents |

A PHOTO is a RAW file, a folder for everything in it, or `current` for the one in the window. `--picks`,
`--rejects`, `--unmarked`, `--edited` and `--unedited` narrow a folder down.

## Settings

`name=value` sets, `name+=value` and `name-=value` add and subtract, and `name=default` puts one back.
A number that is out of range is refused; a sum that is stops at the end of the range. Several settings
in one command are one change: if one is wrong, none are made.

`crop` takes a shape (`4:5`), a shape around a point (`4:5@0.6,0.5`), a frame (`LEFT,TOP,WIDTH,HEIGHT`, in
shares of the photo) or `none`.

`hemolumen settings` lists all 56. The names are the command's own, because the window calls three
different sliders "Red".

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

The other codes are `not-found`, `not-raw`, `unreadable`, `exists`, `not-saved`, `nothing-to-undo`,
`no-answer` (for one, while the window is asking for a folder), `replaced` (the file is another photo now than when the window opened its folder), `busy` (a slider is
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
window as well. `sheet` starts from
the camera's own JPEG, as the library does, which is quicker and a little less exact.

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
