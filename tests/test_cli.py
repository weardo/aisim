import subprocess, os, tempfile


def test_cli_run():
    result = subprocess.run(
        [".venv/bin/python", "-m", "aisim", "run", "scenarios/sanctions_cascade.yaml",
         "--ticks", "30", "-q"],
        capture_output=True, text=True, cwd="/home/astra/aisim",
    )
    assert result.returncode == 0
    assert "FINAL STATE" in result.stdout


def test_cli_run_with_csv():
    path = tempfile.mktemp(suffix=".csv")
    try:
        result = subprocess.run(
            [".venv/bin/python", "-m", "aisim", "run", "scenarios/sanctions_cascade.yaml",
             "--ticks", "30", "-q", "--output", path],
            capture_output=True, text=True, cwd="/home/astra/aisim",
        )
        assert result.returncode == 0
        assert os.path.exists(path)
    finally:
        if os.path.exists(path):
            os.unlink(path)


def test_cli_run_with_parquet():
    tmpdir = tempfile.mkdtemp()
    result = subprocess.run(
        [".venv/bin/python", "-m", "aisim", "run", "scenarios/sanctions_cascade.yaml",
         "--ticks", "30", "-q", "--parquet-dir", tmpdir],
        capture_output=True, text=True, cwd="/home/astra/aisim",
    )
    assert result.returncode == 0
    assert any(f.endswith(".parquet") for f in os.listdir(tmpdir))


def test_cli_ingest_archive_flag_accepted(monkeypatch, tmp_path):
    """aisim ingest --archive <path> should not error (smoke)."""
    ad = str(tmp_path / "archive")
    result = subprocess.run(
        ["python", "-m", "aisim", "ingest", "--days", "1",
         "--archive", ad],
        capture_output=True, text=True, timeout=60,
    )
    # Accept return code 0 OR 1 (gdelt fetch may fail without network)
    # Just verify the flag is recognized (no "unrecognized arguments")
    assert "unrecognized" not in result.stderr.lower()


def test_cli_match_predictions_subcommand_exists():
    result = subprocess.run(
        ["python", "-m", "aisim", "match-predictions", "--help"],
        capture_output=True, text=True,
    )
    assert result.returncode == 0


def test_cli_recalibrate_subcommand_exists():
    result = subprocess.run(
        ["python", "-m", "aisim", "recalibrate", "--help"],
        capture_output=True, text=True,
    )
    assert result.returncode == 0
