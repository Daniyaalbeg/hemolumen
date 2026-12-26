"""Fail on any new finding, including growth of reviewed fixed-size values."""
import json
import re
import subprocess

# Edit holds four more f32s for camera primaries and learned denoising.
# Immutable settings, snapshots or numeric kernels. Preserve cheap value
# semantics at the call site. Blood function arguments borrow by default.
limits = {
    "Cell": 392, "Curves": 80, "Edit": 376, "Facts": 96, "Look": 188, "Sieve": 96,
    "Work": 392, "Tile": 72, "Crx": 96, "Strip": 104, "Cut": 72,
}
report = json.loads(subprocess.check_output(["blood", "lint", "--json"]))
failed = False
for issue in report["findings"]:
    name = issue["def_name"].removeprefix("hemolumen.")
    size = re.search(r" is (\d+) bytes", issue["message"])
    if (issue["severity"] == "advice" and issue["rule"] == "large_copy_struct"
            and size and int(size[1]) <= limits.pop(name, 0)):
        continue
    print(f'{issue["def_name"]} [{issue["rule"]}] {issue["message"]}')
    failed = True
if failed or report["warnings"]:
    raise SystemExit("Resolve new lint findings before merging.")
print(f'No warnings or new advice ({report["count"]} reviewed value layouts).')
