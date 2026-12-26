"""Install optional Core ML weights locally. No model or Python dependency at app build time."""
from pathlib import Path
import os
import subprocess
import tempfile
from model_assets import acquire
from scene_model import convert

dest = Path(os.getenv('HEMOLUMEN_MODELS', Path.home() / "Library/Application Support/Hemolumen/Models/v1"))
names = ("Landscape", "FaceParsing", "LaMa")
if all((dest / (n + ".mlmodelc/coremldata.bin")).is_file() for n in names):
    print("Models already installed in", dest)
    raise SystemExit()
dest.parent.mkdir(parents=True, exist_ok=True)
with tempfile.TemporaryDirectory(dir=dest.parent) as folder:
    root = Path(folder)
    acquire("models.tsv", root)
    convert(root / "pp-mobileseg-base.onnx", root / "Landscape.mlpackage")
    stage = root / "compiled"
    stage.mkdir()
    for name in names:
        subprocess.run(["xcrun", "coremlcompiler", "compile", root / (name + ".mlpackage"), stage], check=True)
    dest.mkdir(exist_ok=True)
    for name in names:
        output = dest / (name + '.mlmodelc')
        if not output.exists():
            (stage / output.name).rename(output)
        if not (output / "coremldata.bin").is_file():
            raise ValueError(f'Incomplete model already exists at {output}')
print('Installed in', dest)
