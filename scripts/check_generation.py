"""Force both generation races at the real signed app's writer boundary."""
from concurrent.futures import ThreadPoolExecutor
import json
import os
from pathlib import Path
import shutil
import socket
import subprocess
import tempfile
import time


def check_generation(app, portrait, sony):
    # Short temporary paths also work under the macOS Unix socket length limit.
    with tempfile.TemporaryDirectory(dir="/tmp", prefix="hl-race-") as directory:
        root = Path(directory).resolve()
        home, roll = root / "home", root / "roll"
        roll.mkdir()
        photo = roll / portrait.name
        second = roll / sony.name
        shutil.copyfile(portrait, photo)
        shutil.copyfile(portrait.with_suffix(".size"), photo.with_suffix(".size"))
        env = dict(os.environ, HEMOLUMEN_HOME=str(home), HEMOLUMEN_ML_TRACE="1")

        def run(*args, ok=True):
            p = subprocess.run([app, *args, "--json"], env=env, timeout=120,
                               capture_output=True, text=True)
            assert (p.returncode == 0) == ok, (args, p.stdout[:500], p.stderr[-500:])
            if "--generate" in args:
                assert "Core ML LaMa" in p.stderr and "ms ok" in p.stderr
            return json.loads(p.stdout)

        remove, linear = root / "remove.json", root / "linear.json"
        remove.write_text('[{"kind":"remove","points":[{"x":0.4,"y":0.5,"radius":0.06}]}]')
        linear.write_text('[{"kind":"linear","exposure":1.25}]')
        control, live = home / "control.sock", home / "live.sock"

        def intercept(growing):
            # Pause at the initial save after folder enumeration or immediately
            # before the generated change reaches the writer. No inference timing
            # assumptions, test-only hooks or modifications to the executable.
            control.rename(live)
            try:
                with socket.socket(socket.AF_UNIX) as proxy, ThreadPoolExecutor(1) as worker:
                    proxy.bind(str(control))
                    proxy.listen(4)
                    proxy.settimeout(110)
                    task = worker.submit(run, "set", roll if growing else photo,
                                         "--generate", "1", ok=growing)
                    while True:
                        client, _ = proxy.accept()
                        with client, client.makefile("rb") as stream:
                            client.settimeout(20)
                            line = stream.readline()
                            act = json.loads(line)["act"]
                            reached = act == ("save" if growing else "change")
                            if reached:
                                live.replace(control)
                                if growing:
                                    shutil.copyfile(sony, second)
                                else:
                                    assert run("set", photo, "--masks", linear)["changed"] == 1
                            with socket.socket(socket.AF_UNIX) as upstream:
                                upstream.settimeout(20)
                                upstream.connect(str(control if reached else live))
                                upstream.sendall(line)
                                with upstream.makefile("rb") as reply:
                                    client.sendall(reply.readline())
                        if reached:
                            return task.result()
            finally:
                if live.exists():
                    live.replace(control)

        run("set", photo, "--masks", remove)
        window = subprocess.Popen([app, "--hidden", roll], env=env,
                                  stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        try:
            for _ in range(250):
                if control.exists():
                    break
                assert window.poll() is None
                time.sleep(.04)
            assert control.exists()
            assert intercept(True)["changed"] == 1
            assert run("masks", second)["masks"] == []
            assert len(run("masks", photo)["masks"][0]["fill"]["rgb"]) == 384**2*4
            run("set", photo, "--masks", remove)
            assert intercept(False)["code"] == "conflict"
            layer, = run("masks", photo)["masks"]
            assert layer["kind"] == "linear" and layer["exposure"] == 1.25
            run("quit")
            assert window.wait(timeout=30) == 0
            assert photo.read_bytes() == portrait.read_bytes() and second.read_bytes() == sony.read_bytes()
        finally:
            if window.poll() is None:
                window.kill()
                window.wait()
    print("Passed live generation with a growing folder and a competing mask change.")
