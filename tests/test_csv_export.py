import csv
import hashlib
import shutil

import pytest

from app.core.import_service import import_file
from app.export.csv_export import ExportError, export_csv
from conftest import fixture_path
from test_graph_data import all_series


def read(path, delimiter=","):
    with path.open(encoding="utf-8-sig", newline="") as file:
        return list(csv.reader(file, delimiter=delimiter))


def test_streams_keep_their_time_columns(load, tmp_path):
    document = load("markers.csv")
    target = tmp_path / "out.csv"
    assert export_csv(target, document, all_series(document)) == 5
    rows = read(target)
    assert rows[0][:4:3] == ["Source line", "Engine Speed [/min]"]
    assert rows[0][1] == "Marker"
    assert rows[0][2].startswith("Time [s] (") and rows[0][4].startswith("Time [s] (")
    assert [r[1:] for r in rows[2:3]] == [["1", "0.30", "900", "0.40", "22.0"]]


def test_range_leaves_out_samples_of_a_stream_together_with_their_time(load, tmp_path):
    document = load("markers.csv")
    target = tmp_path / "out.csv"
    assert export_csv(target, document, all_series(document), (0.35, 0.65)) == 2
    assert [r[2:] for r in read(target)[1:]] == [
        ["", "", "0.40", "22.0"],
        ["0.60", "1500", "", ""],
    ]


def test_cells_are_copied_exactly(load, tmp_path):
    document = load("semicolon_decimal_comma.csv")
    target = tmp_path / "out.csv"
    series = all_series(document)
    export_csv(target, document, series)
    rows = read(target, ";")
    for item in series:
        column = [i for i, h in enumerate(rows[0]) if h.startswith(item.name)][0]
        assert [r[column] for r in rows[1:]] == [v.raw.strip() for v in item.channel.values]


def test_text_and_damaged_values_are_kept(load, tmp_path):
    document = load("status_values.csv")
    target = tmp_path / "out.csv"
    export_csv(target, document, all_series(document))
    text = target.read_text(encoding="utf-8-sig")
    assert "Not Available" in text and "10.4.0" in text


def test_the_source_is_never_overwritten(tmp_path):
    source = tmp_path / "log.csv"
    shutil.copy(fixture_path("markers.csv"), source)
    before = hashlib.sha256(source.read_bytes()).digest()
    document = import_file(source)
    with pytest.raises(ExportError, match="never overwritten"):
        export_csv(tmp_path / "LOG.csv", document, all_series(document))
    assert hashlib.sha256(source.read_bytes()).digest() == before


def test_segments_are_not_mixed(load, tmp_path):
    document = load("resumed_same_layout.csv")
    with pytest.raises(ExportError, match="segments"):
        export_csv(tmp_path / "out.csv", document, all_series(document))
    with pytest.raises(ExportError, match="No channels"):
        export_csv(tmp_path / "out.csv", document, [])


def test_genuine_log_round_trip(load, tmp_path):
    document = load("cluster_time_gap.CSV")
    target = tmp_path / "out.csv"
    series = all_series(document)
    assert export_csv(target, document, series) == len(document.segments[0].data_rows)
    rows = read(target)
    assert len(rows[0]) == 1 + 3 + 12
    assert len(set(rows[0])) == len(rows[0])
