"""Build the Windows program and a zip of it into dist/.

Run with the project's own environment: .venv\\Scripts\\python release\\build.py
"""

import shutil
import subprocess
import sys
from importlib.metadata import distribution
from pathlib import Path

HERE = Path(__file__).parent
ROOT = HERE.parent
sys.path.insert(0, str(ROOT))
from app import __version__

NAME = "Universal VCDS"
DIST = ROOT / "dist"


def main() -> int:
    options = ["--noconfirm", "--distpath", DIST, "--workpath", ROOT / "build"]
    subprocess.run(
        [sys.executable, "-m", "PyInstaller", *options, HERE / "universal_vcds.spec"], check=True
    )
    program = DIST / NAME
    shutil.copytree(HERE / "licenses", program / "licenses")
    shutil.copy(Path(sys.base_prefix) / "LICENSE.txt", program / "licenses" / "Python.txt")
    for package in ("numpy", "pyqtgraph"):
        texts = [
            f for f in distribution(package).files or ()
            if f.parts[0].endswith(".dist-info") and f.parts[1] == "licenses"
        ]
        if not texts:
            raise SystemExit(f"No licence found for {package}.")
        for file in texts:
            target = program / "licenses" / package / Path(*file.parts[2:])
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy(file.locate(), target)
    archive = shutil.make_archive(
        str(DIST / f"Universal-VCDS-{__version__}-windows"), "zip", DIST, NAME
    )
    print(f"\nProgram: {program / (NAME + '.exe')}\nZip:     {archive}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
