"""Exercise the signed CLI with an isolated library and disposable photo copies."""
import json
import os
from pathlib import Path
import resource
import signal
import shutil
import subprocess
import sys
import tempfile

APP = Path(sys.argv[1]).resolve()
SONY = Path(sys.argv[2]).resolve()
CANON = Path(sys.argv[3]).resolve()


def check(root):
    home = root / "home"
    env = dict(os.environ, HEMOLUMEN_HOME=str(home))
    photos = root / "photos"
    photos.mkdir()

    def run(*args, ok=True):
        p = subprocess.run([APP, *map(str, args), "--json"], env=env,
                           capture_output=True, text=True, timeout=90)
        assert (p.returncode == 0) == ok, (args, p.stdout[:300], p.stderr[-300:])
        result = json.loads(p.stdout)
        assert result["ok"] == ok
        return result

    def exposure(path):
        return run("list", path)["photos"][0]["settings"].get("exposure")

    deep = photos.joinpath(*[str(i) for i in range(18)])
    deep.mkdir(parents=True)
    a, b = photos / "tab\tnewline\n.ARW", deep / "other.CR2"
    shutil.copyfile(SONY, a)
    shutil.copyfile(CANON, b)
    assert run("list", photos)["total"] == 2
    assert run("set", a, "exposure=1.25")["changed"] == 1
    assert exposure(a) == 1.25
    assert run("undo")["changed"] == 1 and exposure(a) is None
    run("set", a, "exposure=1.25")
    run("set", b, "exposure=0.75")
    edits = home / "edits.tsv"
    good = edits.read_bytes()
    assert b"exposure=1.25 " in good
    broken = good.replace(b"exposure=1.25 ", b"exposure=broken ")
    edits.write_bytes(broken)
    assert run("set", b, "contrast=5", ok=False)["code"] == "unreadable"
    assert edits.read_bytes() == broken
    assert "edits.tsv" in run("recover")["files"]
    assert run("recover", "edits.tsv", "--dry-run")["retained"] is None
    assert edits.read_bytes() == broken
    restored = run("recover", "edits.tsv")
    assert Path(restored["retained"]).read_bytes() == broken
    assert edits.read_bytes() == good
    edits.write_bytes(b"")
    run("backup", ok=False)
    run("set", a, "exposure=2", ok=False)
    run("recover", "edits.tsv")
    assert edits.read_bytes() == good
    assert exposure(a) == 1.25 and exposure(b) == .75
    # A remaining valid row must not be mistaken for an unprotected legacy book.
    single = good.splitlines(keepends=True)[1]
    edits.write_bytes(single)
    run("backup", ok=False)
    assert run("set", b, "contrast=5", ok=False)["code"] == "unreadable"
    assert edits.read_bytes() == single
    run("recover", "edits.tsv")
    assert edits.read_bytes() == good
    run("recover", "edits.tsv", "--previous")
    assert exposure(a) == 1.25 and exposure(b) is None
    run("recover", "edits.tsv")
    run("recover", "../edits.tsv", ok=False)

    # Exercise an actual short filesystem write with a process-local file
    # size limit. The parent and the user's free space are unaffected.
    def limit_writes():
        signal.signal(signal.SIGXFSZ, signal.SIG_IGN)
        resource.setrlimit(resource.RLIMIT_FSIZE, (64, 64))

    short = subprocess.run([APP, "set", b, "contrast=7", "--json"], env=env,
                           preexec_fn=limit_writes, capture_output=True, text=True, timeout=30)
    assert short.returncode == 1 and json.loads(short.stdout)["code"] == "not-saved"
    assert edits.read_bytes() == good and exposure(b) == .75

    mask = root / "gradient.json"
    mask.write_text('[{"kind":"linear","exposure":1}]')
    run("set", b, "--masks", mask)
    asset = next(home.glob("masks-v1-*.json"))
    run("presets", "--save", "Travel", a)
    assert run("backup")["saved"] >= 3
    presets = home / "presets.json"
    original = presets.read_bytes()
    presets.write_bytes(b"{")
    run("presets", "--save", "Cannot overwrite", a, ok=False)
    presets.write_bytes(b"[]")
    run("presets", "--save", "Cannot overwrite valid JSON either", a, ok=False)
    run("backup", ok=False)
    run("recover", "presets.json")
    assert presets.read_bytes() == original
    asset.unlink()
    run("backup", ok=False)
    # Simulate a missing asset from before backup support was added.
    archived = home / "backups-v1" / (asset.name + ".latest")
    archived.rename(root / "archived")
    run("backup", ok=False)
    (root / "archived").rename(archived)
    out = root / "export"
    args = ["export", photos, "--to", out, "--size", 256, "--resume"]
    report = run(*args, ok=False)
    assert report["failed"] == [str(b)] and len(report["files"]) == 1
    assert Path(report["files"][0]["file"]).is_file()
    run("recover", asset.name)
    assert run("masks", b)["masks"][0]["kind"] == "linear"
    assert run(*args)["reused"] == 1
    assert run(*args)["reused"] == 2
    assert len(list(out.glob("*.jpg"))) == 2

    run("versions", b, "--save", "Coast")
    run("versions", b, "--save", "Coast", ok=False)
    assert run("versions", b)["versions"] == ["Coast"]
    run("versions", b, "--save", "Dusk", "--variant", "Coast", "exposure-=1")
    run("versions", b, "--edit", "Dusk", "exposure-=0.5", "vertical=25")
    assert exposure(b) == .75
    def version(name):
        return run("render", b, "--variant", name, "--size", 128)["settings"]
    assert version("Coast")["exposure"] == .75
    dusk = version("Dusk")
    assert dusk["exposure"] == -.75 and dusk["vertical"] == 25
    run("versions", b, "--undo", "Dusk")
    assert version("Dusk")["exposure"] == -.25
    run("versions", b, "--undo", "Dusk", ok=False)
    out_copy = root / "copies"
    variant = ["export", b, "--variant", "Dusk", "--to", out_copy, "--size", 128, "--resume"]
    assert run(*variant)["reused"] == 0 and run(*variant)["reused"] == 1
    run("versions", b, "--edit", "Dusk", "exposure+=1")
    assert run(*variant)["reused"] == 0
    assert exposure(b) == .75
    run("backup")
    run("reset", b)
    run("render", b, "--variant", "Coast", "--size", 256, "-o", root / "preview.jpg")
    assert exposure(b) is None
    run("versions", b, "--apply", "Coast")
    assert exposure(b) == .75 and run("masks", b)["masks"][0]["kind"] == "linear"
    run("undo")
    assert exposure(b) is None and not run("masks", b)["masks"]
    run("undo")
    assert exposure(b) == .75

    sidecar = root / "input.xmp"
    sidecar.write_text("""<rdf:RDF xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#">
        <rdf:Description xmlns:xmp="http://ns.adobe.com/xap/1.0/" xmp:Rating="4"
        xmlns:dc="http://purl.org/dc/elements/1.1/"><dc:subject>
        <rdf:Bag><rdf:li>sea &amp; snow</rdf:li></rdf:Bag>
        </dc:subject></rdf:Description></rdf:RDF>""")
    run("xmp", a, "--import", sidecar)
    result = root / "result.xmp"
    run("xmp", a, "-o", result)
    run("xmp", b, "-o", result, ok=False)
    assert "sea &amp; snow" in result.read_text()
    run("xmp", b, "--import", result)
    sidecar.write_text('<!DOCTYPE root><root/>')
    run("xmp", b, "--import", sidecar, ok=False)
    assert run("library", "tag:snow", "--stars", 4)["total"] == 2
    assert run("library")["photos"][0]["faces"] == -1
    # The full Apple silicon suite runs Vision and checks its results.
    tags = run("tag", a, "--keyword", "Winter")["photos"][0]
    indexed = run("library", "tag:sea")["photos"][0]
    assert indexed["keywords"] == ["sea & snow", "Winter"] and indexed["stars"] == 4
    assert not indexed["tags"] and tags["tags"] == ["Winter"]
    print("Passed named versions, mask and undo round trips, XMP, local tags and search.")

    catalog = home / "library.json"
    original = catalog.read_bytes()
    catalog.write_bytes(b'{"photos":[{"path":"../escape"}]}')
    run("tag", a, "--keyword", "Blocked", ok=False)
    catalog.write_bytes(b'{}')
    run("tag", a, "--keyword", "Blocked", ok=False)
    run("backup", ok=False)
    run("recover", "library.json")
    assert catalog.read_bytes() == original

    # Remove the volume while its edits are saved, then reconnect.
    offline = root / "detached"
    photos.rename(offline)
    run("set", a, "contrast+=1", ok=False)
    run("relink", photos, root / "absent", ok=False)
    # Same filenames, one different original. A partial match must not
    # relocate even the first photo or alter any saved edits.
    wrong = root / "wrong"
    other = wrong / b.relative_to(photos)
    other.parent.mkdir(parents=True)
    os.link(offline / a.name, wrong / a.name)
    os.link(offline / a.name, other)
    unchanged = edits.read_bytes()
    assert run("relink", photos, wrong, ok=False)["code"] == "replaced"
    assert catalog.read_bytes() == original and edits.read_bytes() == unchanged
    assert run("relink", photos, offline, "--dry-run")["changed"] == 2
    assert run("library")["photos"][0]["path"] == str(a)
    assert run("relink", photos, offline)["changed"] == 2
    assert run("library")["photos"][0]["path"] == str(offline / a.name)
    assert exposure(offline / a.name) == 1.25
    run("set", offline / a.name, "exposure+=0.5")
    assert exposure(offline / a.name) == 1.75
    photos_backup = home / "backups-v1" / "edits.tsv.latest"
    photos_backup.write_bytes(b"corrupt backup")
    initial = edits.read_bytes()
    run("recover", "edits.tsv", ok=False)
    assert edits.read_bytes() == initial
    photos_backup.unlink()
    offline.rename(photos)
    run("relink", offline, photos)
    assert exposure(a) == 1.75
    run("undo")
    initial = edits.read_bytes()
    assert exposure(a) == 1.25
    run("backup")
    pending = home / "backups-v1" / "edits.tsv.latest.pending"
    pending.write_bytes(b"incomplete write")
    assert exposure(a) == 1.25
    pending.unlink()
    pending.mkdir()
    run("set", a, "exposure+=1", ok=False)
    assert edits.read_bytes() == initial and exposure(a) == 1.25
    pending.rmdir()
    run("set", a, "exposure+=1")
    assert exposure(a) == 2.25
    assert a.read_bytes() == SONY.read_bytes() and b.read_bytes() == CANON.read_bytes()
    print("Passed storage migration guards, recovery, interrupted writes, detach, deep scan and partial export.")


with tempfile.TemporaryDirectory(prefix="hl-recovery-") as directory:
    check(Path(directory).resolve())
