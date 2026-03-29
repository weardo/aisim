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
