# Universal VCDS

Offline analysis of VCDS measuring logs. The full specification is in [INFO/Plan.md](INFO/Plan.md).

**Status:** phases 1 and 2 are done: the importer, its data model and a command-line report.
There is no graphical interface yet.

## Use

The importer needs only Python 3.10 or newer, no extra packages.

```powershell
python main.py "C:\Ross-Tech\VCDS\Logs\my_log.CSV"
```

The log is only read, never changed. If detection cannot settle a setting, the report says so and
you choose it yourself:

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
| `app/core/import_service.py` | `import_file()`, the entry point for the CLI and the future GUI |
| `app/core/validation.py` | time axis and channel checks |
| `app/parsers/vcds/` | encoding, delimiter, headers, segments and values |
| `app/report.py`, `main.py` | command-line report |
| `tools/anonymize_log.py` | cuts an anonymised test excerpt from a genuine log |

See [docs/supported_formats.md](docs/supported_formats.md),
[docs/import_warnings.md](docs/import_warnings.md) and
[tests/fixtures/README.md](tests/fixtures/README.md).
