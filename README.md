# Universal VCDS

Offline analysis of VCDS measuring logs. The full specification is in [INFO/Plan.md](INFO/Plan.md).

**Status:** version 1.2.0 is a Windows program with import, graphs, statistics, analysis profiles, calculated
channels, event search, notes, comparison of up to eight logs, and CSV and PDF export.

## Install

Needs 64-bit Windows 11, or Windows 10 version 1809 or later. Python is not needed.

`Universal VCDS.exe` is the whole program. Copy it anywhere and start it. It takes a few seconds,
because the program unpacks itself to the temporary folder, which it empties when it is closed.

The program is not digitally signed, so Windows may warn about it the first time. **Smart App
Control** in Windows 11 can block it completely. To remove the program, delete the file.
The list of recent files is in `%LOCALAPPDATA%\Universal VCDS`, which can be deleted too.

If it does not start, write down the exact message and the Windows version (Windows + R, `winver`).
"Failed to load Python DLL" can mean that Windows is too old.

## Use

See the [user guide](docs/user_guide.md), which is also in the program under **Help**.

### Command line

From the source code, the program can print an import report instead. This needs only Python 3.13,
no extra packages.

```powershell
python main.py "C:\Ross-Tech\VCDS\Logs\my_log.CSV"
```

Give several files to get a report about each. Add `--window` to open them in the window. Logs are only
read, never changed. These options
override detection:

| Option | Values |
|---|---|
| `--encoding` | any Python encoding name, e.g. `cp1250` |
| `--delimiter` | `comma`, `semicolon`, `tab` |
| `--decimal` | `point`, `comma` |

Exit codes, by the first file with a problem: 0 imported, 1 not imported, 2 wrong arguments, 3 imported or read but a decision is needed.

## Develop

```powershell
py -3.13 -m venv .venv
.venv\Scripts\python -m pip install -r requirements-dev.txt
.venv\Scripts\python -m pytest
.venv\Scripts\python main.py
```

### Release

Change `__version__` in `app/__init__.py`, then:

```powershell
.venv\Scripts\python release\build.py
powershell -ExecutionPolicy Bypass -File release\check.ps1
```

The first builds `dist\Universal VCDS.exe`. The second opens every test log in it, without Python on
the path. Test the file on a computer without Python before sharing it.

`release\build.py --folder` builds a version whose parts are separate files. Give it to anyone who wants
to replace Qt with their own build, which the LGPL allows.

| Path | Contents |
|---|---|
| `app/core/models.py` | data model: document, segment, stream, channel, time axis, marker, diagnostic |
| `app/core/import_service.py` | `import_file()`, the entry point for the CLI and the window |
| `app/core/validation.py` | time axis and channel checks |
| `app/parsers/vcds/` | encoding, delimiter, headers, segments and values |
| `app/analysis/` | graph data, statistics, calculated channels, events and comparison, independent of the window |
| `app/profiles/` | optional shortcuts for vehicle systems; nothing but their dialog depends on them |
| `app/export/` | CSV export |
| `app/ui/` | main window, import preview, channel explorer, graphs, tables |
| `app/report.py` | command-line report and wording shared with the window |
| `app/workfile.py` | saves the user's work to a `.uvcds` file and restores it |
| `app/recent.py` | list of the files that were opened last |
| `main.py` | starts the window or prints the report |
| `release/` | Windows build, package check and third-party licences |
| `tools/make_icon.py` | draws the program icon |
| `tools/anonymize_log.py` | cuts an anonymised test excerpt from a genuine log |

See [docs/analysis_definitions.md](docs/analysis_definitions.md) for how values are calculated,
[docs/profiles.md](docs/profiles.md) for how profiles find channels,
[docs/supported_formats.md](docs/supported_formats.md),
[docs/import_warnings.md](docs/import_warnings.md) and
[tests/fixtures/README.md](tests/fixtures/README.md).
