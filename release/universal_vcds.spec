"""PyInstaller build of the Windows program. Run through release/build.py."""

import sys
from pathlib import Path

from PyInstaller.utils.win32.versioninfo import (
    FixedFileInfo,
    StringFileInfo,
    StringStruct,
    StringTable,
    VarFileInfo,
    VarStruct,
    VSVersionInfo,
)

ROOT = Path(SPECPATH).parent
sys.path.insert(0, str(ROOT))
from app import __version__

NAME = "Universal VCDS"
numbers = tuple(int(n) for n in __version__.split(".")) + (0,)
version = VSVersionInfo(
    ffi=FixedFileInfo(filevers=numbers, prodvers=numbers),
    kids=[
        StringFileInfo(
            [
                StringTable(
                    "040904B0",
                    [
                        StringStruct("FileDescription", NAME),
                        StringStruct("FileVersion", __version__),
                        StringStruct("ProductName", NAME),
                        StringStruct("ProductVersion", __version__),
                        StringStruct("OriginalFilename", f"{NAME}.exe"),
                    ],
                )
            ]
        ),
        VarFileInfo([VarStruct("Translation", [0x0409, 1200])]),
    ],
)

analysis = Analysis(
    [str(ROOT / "main.py")],
    pathex=[str(ROOT)],
    datas=[
        (str(ROOT / "app" / "ui" / "icon.ico"), "app/ui"),
        (str(ROOT / "docs" / "user_guide.md"), "docs"),
        # Collected by build.py. Shown under Help, because there is no folder beside the program.
        (str(ROOT / "build" / "licenses"), "licenses"),
    ],
    excludes=["tkinter", "PySide6.QtNetwork", "PySide6.QtQml", "PySide6.QtQuick"],
)
# Everything is unpacked at every start, so large files that are never used only slow it down.
# This one draws OpenGL without a graphics card, and the program does not use OpenGL.
analysis.binaries = [b for b in analysis.binaries if not b[0].endswith("opengl32sw.dll")]
# Normally one file that contains everything: a program that needs a folder beside it failed when
# it was started inside the zip or copied alone. The folder version keeps Qt replaceable (LGPL).
folder = "--folder" in sys.argv
contents = [] if folder else [analysis.binaries, analysis.datas]
program = EXE(
    PYZ(analysis.pure),
    analysis.scripts,
    *contents,
    exclude_binaries=folder,
    name=NAME,
    icon=str(ROOT / "app" / "ui" / "icon.ico"),
    version=version,
    console=False,
    upx=False,
)
if folder:
    COLLECT(program, analysis.binaries, analysis.datas, name=f"{NAME} folder version", upx=False)
