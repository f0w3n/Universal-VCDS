from conftest import fixture_path
from main import EXIT_DECISION_NEEDED, EXIT_NOT_IMPORTED, EXIT_OK, main


def test_report_for_a_genuine_log(capsys):
    assert main([str(fixture_path("cluster_time_gap.CSV"))]) == EXIT_OK
    output = capsys.readouterr().out
    assert "Classification: VCDS time-series log" in output
    assert "Measurement streams: 3" in output
    assert "Coolant Temperature [°C]" in output
    assert "Source file modified: No" in output


def test_vcid_is_not_printed(capsys):
    main([str(fixture_path("cluster_time_gap.CSV"))])
    assert "0" * 20 not in capsys.readouterr().out


def test_decision_needed_and_resolved(capsys):
    path = str(fixture_path("ambiguous_decimal.csv"))
    assert main([path]) == EXIT_DECISION_NEEDED
    assert "--decimal comma" in capsys.readouterr().out
    assert main([path, "--decimal", "comma"]) == EXIT_OK


def test_not_imported(capsys, tmp_path):
    assert main([str(fixture_path("adaptation_record.csv"))]) == EXIT_NOT_IMPORTED
    assert main([str(tmp_path / "missing.csv")]) == EXIT_NOT_IMPORTED
    assert "Cannot read the file" in capsys.readouterr().err
