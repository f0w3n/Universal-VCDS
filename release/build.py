"""Build the Windows program into dist/ as one file.

Run with the project's own environment: .venv\\Scripts\\python release\\build.py
With --folder, Qt and the other parts stay as separate files in a folder beside the program.
"""

import shutil
import subprocess
import sys
from importlib.metadata import distribution
from pathlib import Path

HERE = Path(__file__).parent
ROOT = HERE.parent
WORK = ROOT / "build"
DIST = ROOT / "dist"


def collect_licenses(target: Path) -> None:
    if target.exists():
        shutil.rmtree(target)
    shutil.copytree(HERE / "licenses", target)
    shutil.copy(Path(sys.base_prefix) / "LICENSE.txt", target / "Python.txt")
    for package in ("numpy", "pyqtgraph"):
        texts = [
            f for f in distribution(package).files or ()
            if f.parts[0].endswith(".dist-info") and f.parts[1] == "licenses"
        ]
        if not texts:
            raise SystemExit(f"No licence found for {package}.")
        for file in texts:
            copy = target / package / Path(*file.parts[2:])
            copy.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy(file.locate(), copy)


def main() -> int:
    collect_licenses(WORK / "licenses")
    folder = sys.argv[1:] == ["--folder"]
    options = ["--noconfirm", "--distpath", DIST, "--workpath", WORK]
    spec = [HERE / "universal_vcds.spec", *(["--", "--folder"] if folder else [])]
    subprocess.run([sys.executable, "-m", "PyInstaller", *options, *spec], check=True)
    program = DIST / ("Universal VCDS folder version" if folder else "Universal VCDS.exe")
    print(f"\nProgram: {program}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
