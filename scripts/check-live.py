"""Commands against an open window: that they reach it, show up, add up, and survive its closing or crashing.

    python3 scripts/check-live.py build/hemolumen FOLDER

FOLDER needs at least three RAW photos. Everything happens in a temporary folder with its own settings,
and with a window that isn't shown.
"""
import json, os, pathlib, shutil, signal, socket, subprocess, sys, tempfile, time
from concurrent.futures import ThreadPoolExecutor

app = os.path.abspath(sys.argv[1])
kinds = {".arw", ".cr2", ".cr3", ".nef", ".raf", ".dng", ".orf", ".rw2"}
photos = sorted(p for p in pathlib.Path(sys.argv[2]).rglob("*") if p.suffix.lower() in kinds and p.is_file())[:6]
if len(photos) < 3:
    sys.exit("FOLDER needs at least three RAW photos")

top = pathlib.Path(tempfile.mkdtemp(prefix="hemolumen-check-")).resolve()
home, trip = top / "home", top / "trip"
(trip / "more").mkdir(parents=True)
names = []
for i, p in enumerate(photos):
    to = trip / ("more" if i >= 2 else "") / f"{i}{p.suffix.lower()}"
    shutil.copyfile(p, to)
    names.append(str(to))
outside = top / ("outside" + photos[0].suffix.lower())
shutil.copyfile(photos[0], outside)
env = {**os.environ, "HEMOLUMEN_HOME": str(home), "TMPDIR": str(top)}
failed = 0


def check(what, got, wanted=True):
    global failed
    failed += got != wanted
    print(f"ok   {what}" if got == wanted else f"FAIL {what}: got {got!r}, wanted {wanted!r}", flush=True)


def run(*args):
    r = subprocess.run([app, *map(str, args), "--json"], env=env, cwd=trip, capture_output=True, text=True, timeout=30)
    return r.returncode, json.loads(r.stdout) if r.stdout.strip() else {}


def value(photo, name):
    return run("list", photo)[1]["photos"][0]["settings"].get(name)


def window(folder):
    w = subprocess.Popen([app, "--hidden", str(folder)], env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    for _ in range(200):
        code, s = run("status")
        if code == 0 and s["photos"] and not s["still_listing"]:
            return w
        time.sleep(0.05)
    sys.exit("FAIL the window didn't answer")


w = None
try:
    w = window(trip)
    check("status sees the folder", run("status")[1]["folder"], str(trip))
    run("open", names[1])
    check("open goes to a photo", (run("status")[1]["photo"], run("status")[1]["view"]), (names[1], "photo"))
    check("current is that photo", run("set", "current", "exposure=0.7")[1]["photos"][0]["path"], names[1])
    check("a photo elsewhere in the folder", run("set", names[2], "look=cinema")[1]["photos"][0]["settings"], {"look": "Cinema"})
    check("a photo that isn't open", run("set", outside, "contrast=20")[1]["changed"], 1)
    check("all three are saved", len((home / "edits.tsv").read_text().splitlines()), 3)
    check("undo goes back through them", [run("undo")[1]["changed"] for _ in range(2)], [1, 1])
    check("and stops at the one before", (value(outside, "contrast"), value(names[2], "look"), value(names[1], "exposure")), (None, None, 0.7))
    check("marks count", (run("pick", "more")[1]["changed"], run("list", ".", "--picks")[1]["total"]), (len(names) - 2,) * 2)
    check("a second window gives way", subprocess.run([app, "--hidden", str(trip / "more")], env=env, timeout=20).returncode, 0)
    for _ in range(100):
        if run("status")[1]["photos"] == len(names) - 2: break
        time.sleep(0.05)
    check("and the first shows its folder", run("status")[1]["folder"], str(trip / "more"))
    run("open", trip)

    def dial():
        s = socket.socket(socket.AF_UNIX)
        s.connect(str(home / "control.sock"))
        s.settimeout(5)
        return s

    silent = [dial() for _ in range(3)]
    began = time.time()
    check("callers who say nothing don't stop the others", run("status")[0], 0)
    took = time.time() - began
    check(f"or hold them up ({took * 1000:.0f} ms)", took < 0.25)
    for junk in (b"hello\n", b"{}\n", b'{"v":99,"act":"quit"}\n', b"\xff\xfe\n", b"[" * 20000 + b"\n", b'{"act":"change","photos":[{"path":"/x","id":1}],"set":["nope=1"]}\n'):
        s = dial()
        s.sendall(junk)
        check(f"nonsense is refused: {junk[:24]!r}", b'"ok":false' in s.recv(4000))

    for _ in range(20): run("set", names[0], "exposure+=0.01")
    check("twenty small steps add up", value(names[0], "exposure"), 0.2)
    with ThreadPoolExecutor(12) as many:
        list(many.map(lambda _: run("set", names[0], "contrast+=1"), range(12)))
    check("twelve at once all count", value(names[0], "contrast"), 12)

    w.send_signal(signal.SIGKILL); w.wait()
    check("after a crash it is known to be gone", run("status")[0], 3)
    check("and changes still work", run("set", names[0], "tint=5")[0], 0)
    w = window(trip)
    check("it opens again over the dead socket, with everything saved", (value(names[0], "tint"), value(names[0], "contrast"), value(names[1], "exposure")), (5, 12, 0.7))
    with ThreadPoolExecutor(13) as many:
        busy = [many.submit(run, "set", names[0], "contrast+=1") for _ in range(12)]
        check("it closes while others are busy", many.submit(run, "quit").result()[0], 0)
        check("and none of them fail", [b.result()[0] for b in busy], [0] * 12)
    check("or get lost", value(names[0], "contrast"), 24)
    check("the window ended well", w.wait(20), 0)

    os.chmod(home, 0o500)
    check("looking works where nothing can be written", (run("list", names[0])[0], run("render", names[0])[0]), (0, 0))
    check("and changing says why not", run("set", names[0], "tint=9")[1].get("code"), "not-saved")
finally:
    if w and w.poll() is None: w.kill()
    if home.exists(): os.chmod(home, 0o700)
    shutil.rmtree(top)
sys.exit(1 if failed else 0)
