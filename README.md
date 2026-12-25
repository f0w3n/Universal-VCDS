# Universal VCDS

Offline analysis of VCDS measuring logs. The full specification is in [INFO/Plan.md](INFO/Plan.md).

**Status:** phases 1 to 4 are done: the importer, its data model, a command-line report, and a window
with graphs, statistics and CSV export. The Windows release comes next.

## Use

Install once, as described under [Develop](#develop), then open the window:

```powershell
.venv\Scripts\python main.py
```

**File > Open log** first shows a preview: how each column was read, the source rows and any
messages. The log opens when you accept it. If a setting is ambiguous, choose it in the preview;
importing is blocked until then. **File > Import settings** reopens the preview later.

Tick channels in the list to draw and measure them.

| To do this | Do this |
|---|---|
| Zoom, pan | mouse wheel, drag |
| Read values | move the mouse over a graph, or use the left and right arrow keys |
| Measure a part of the log | **Select range**, then drag its edges or type the ends |
| Save the ticked channels | **Export > Ticked channels as CSV**; a selected range limits it |

### Command line

With a file, the program prints a report instead. This needs only Python 3.10 or newer.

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
python -m venv .venv
.venv\Scripts\python -m pip install -r requirements-dev.txt
.venv\Scripts\python -m pytest
```

| Path | Contents |
|---|---|
| `app/core/models.py` | data model: document, segment, stream, channel, time axis, marker, diagnostic |
| `app/core/import_service.py` | `import_file()`, the entry point for the CLI and the window |
| `app/core/validation.py` | time axis and channel checks |
| `app/parsers/vcds/` | encoding, delimiter, headers, segments and values |
| `app/analysis/` | graph data and statistics, independent of the window |
| `app/export/` | CSV export |
| `app/ui/` | main window, import preview, channel explorer, graphs, tables |
| `app/report.py` | command-line report and wording shared with the window |
| `main.py` | starts the window or prints the report |
| `tools/anonymize_log.py` | cuts an anonymised test excerpt from a genuine log |

See [docs/analysis_definitions.md](docs/analysis_definitions.md) for how values are calculated,
[docs/supported_formats.md](docs/supported_formats.md),
[docs/import_warnings.md](docs/import_warnings.md) and
[tests/fixtures/README.md](tests/fixtures/README.md).
