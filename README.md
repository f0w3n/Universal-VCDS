# Universal VCDS

Offline analysis of VCDS measuring logs. The full specification is in [INFO/Plan.md](INFO/Plan.md).

**Status:** version 1.0.0 is a Windows program with import, graphs, statistics and CSV export.
Calculated channels, event search, notes and the comparison of two logs have been added since and are
not in that package yet.

## Install

Needs 64-bit Windows 10 or 11. Python is not needed.

1. Extract the whole `Universal-VCDS-1.0.0-windows.zip`, for example to your Documents folder.
2. Start `Universal VCDS.exe`. Keep it in the same folder as `_internal`.

The program is not digitally signed, so Windows may warn about it the first time. To remove it,
delete the folder.

## Use

See the [user guide](docs/user_guide.md), which is also in the program under **Help**.

### Command line

From the source code, the program can print an import report instead. This needs only Python 3.13,
no extra packages.

```powershell
python main.py "C:\Ross-Tech\VCDS\Logs\my_log.CSV"
```

Add `--window` to open the file in the window. The log is only read, never changed. These options
override detection:

| Option | Values |
|---|---|
| `--encoding` | any Python encoding name, e.g. `cp1250` |
| `--delimiter` | `comma`, `semicolon`, `tab` |
| `--decimal` | `point`, `comma` |

Exit codes: 0 imported, 1 not imported, 2 wrong arguments, 3 imported or read but a decision is needed.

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

The first builds the program and its zip into `dist`. The second opens every test log in the built
program, without Python on the path. Test the zip on a computer without Python before sharing it.

| Path | Contents |
|---|---|
| `app/core/models.py` | data model: document, segment, stream, channel, time axis, marker, diagnostic |
| `app/core/import_service.py` | `import_file()`, the entry point for the CLI and the window |
| `app/core/validation.py` | time axis and channel checks |
| `app/parsers/vcds/` | encoding, delimiter, headers, segments and values |
| `app/analysis/` | graph data, statistics, calculated channels, events and comparison, independent of the window |
| `app/export/` | CSV export |
| `app/ui/` | main window, import preview, channel explorer, graphs, tables |
| `app/report.py` | command-line report and wording shared with the window |
| `main.py` | starts the window or prints the report |
| `release/` | Windows build, package check and third-party licences |
| `tools/make_icon.py` | draws the program icon |
| `tools/anonymize_log.py` | cuts an anonymised test excerpt from a genuine log |

See [docs/analysis_definitions.md](docs/analysis_definitions.md) for how values are calculated,
[docs/supported_formats.md](docs/supported_formats.md),
[docs/import_warnings.md](docs/import_warnings.md) and
[tests/fixtures/README.md](tests/fixtures/README.md).
