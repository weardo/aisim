import os, tempfile
import duckdb
from aisim.engine.event_bus import StateChange
from aisim.analysis.provenance import ProvenanceStore


def _make_changes(n=5):
    return [
        StateChange(tick=float(i), entity_id=0, component="Economy", field="gdp",
                    old_value=25e12 + i * 1e9, new_value=25e12 + (i + 1) * 1e9,
                    domain="economics", trigger="ode:gdp_growth")
        for i in range(n)
    ]


def test_provenance_record_and_query_recent():
    store = ProvenanceStore(memory_depth=10)
    for c in _make_changes(5):
        store.record(c)
    recent = store.query_recent(entity_id=0, field="gdp", n=3)
    assert len(recent) == 3
    assert recent[-1].tick == 4.0


def test_provenance_parquet_flush():
    tmpdir = tempfile.mkdtemp()
    store = ProvenanceStore(memory_depth=5, parquet_dir=tmpdir, flush_threshold=3)
    for c in _make_changes(5):
        store.record(c)
    parquet_files = [f for f in os.listdir(tmpdir) if f.endswith(".parquet")]
    assert len(parquet_files) >= 1


def test_provenance_duckdb_query():
    tmpdir = tempfile.mkdtemp()
    store = ProvenanceStore(memory_depth=5, parquet_dir=tmpdir, flush_threshold=3)
    for c in _make_changes(10):
        store.record(c)
    store.flush()
    con = duckdb.connect()
    result = con.execute(
        f"SELECT tick, new_value FROM read_parquet('{tmpdir}/*.parquet') WHERE field='gdp' ORDER BY tick"
    ).fetchall()
    assert len(result) >= 5


def test_provenance_memory_eviction():
    store = ProvenanceStore(memory_depth=3)
    for c in _make_changes(10):
        store.record(c)
    recent = store.query_recent(entity_id=0, field="gdp", n=100)
    assert len(recent) <= 3
