import csv, os, tempfile
from aisim.engine.event_bus import StateChange
from aisim.output import CSVRecorder


def test_csv_recorder_writes_header():
    path = tempfile.mktemp(suffix=".csv")
    try:
        rec = CSVRecorder(path)
        rec.close()
        with open(path) as f:
            header = next(csv.reader(f))
            assert "tick" in header
            assert "entity_id" in header
    finally:
        if os.path.exists(path):
            os.unlink(path)


def test_csv_recorder_records_changes():
    path = tempfile.mktemp(suffix=".csv")
    try:
        rec = CSVRecorder(path)
        rec.record(StateChange(
            tick=1.0, entity_id=0, component="Economy", field="gdp",
            old_value=25e12, new_value=25.1e12, domain="economics",
            trigger="ode:gdp_growth",
        ))
        rec.close()
        with open(path) as f:
            rows = list(csv.DictReader(f))
            assert len(rows) == 1
            assert rows[0]["tick"] == "1.0"
            assert rows[0]["field"] == "gdp"
    finally:
        if os.path.exists(path):
            os.unlink(path)
