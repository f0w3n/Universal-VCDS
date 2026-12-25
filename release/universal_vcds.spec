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
    ],
    excludes=["tkinter", "PySide6.QtNetwork", "PySide6.QtQml", "PySide6.QtQuick"],
)
program = EXE(
    PYZ(analysis.pure),
    analysis.scripts,
    exclude_binaries=True,
    name=NAME,
    icon=str(ROOT / "app" / "ui" / "icon.ico"),
    version=version,
    console=False,
    upx=False,
)
COLLECT(program, analysis.binaries, analysis.datas, name=NAME, upx=False)
