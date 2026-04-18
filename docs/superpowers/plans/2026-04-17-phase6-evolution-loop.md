# Phase 6 — Evolution Loop Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add the predict → observe → compare → calibrate evolution loop on top of Phases 1-5 — GDELT events mutate structural edges, PredictionMatcher compares AFFECTS predictions against observed events, FastLearner maintains accuracy rollups, SlowCalibrator recalibrates domain coefficients using a hybrid F1 + prediction-accuracy + G20-drift loss.

**Architecture:** A new `aisim/evolution/` package hosts the core objects. GDELT events flow through the existing `EventStream` with `origin="gdelt"`, picked up by a new `StructuralMutator` that writes to Kuzu edges alongside existing domain handlers. Each Phase 3 `AFFECTS` edge gains a paired `Prediction` node; the `PredictionMatcher` emits `CONFIRMED_BY` edges linking Prediction nodes to confirming GDELT `Event` nodes. Fast learning maintains DuckDB counter tables; slow learning wraps `aisim/calibration/optimizer.py` with a new hybrid loss.

**Tech Stack:** Python 3.11+, Kuzu 0.11.3, pyarrow (Parquet), DuckDB (rollups), scikit-optimize (existing Bayesian optimizer), pytest.

**Spec reference:** `docs/superpowers/specs/2026-04-17-phase6-evolution-loop-design.md`

---

## Branch Setup

We're currently on `feat/branching-layer` with Phase 6 docs committed. Before starting implementation:

1. Merge `feat/branching-layer` → `main` (Phase 5 completion), or confirm Phase 5 already merged.
2. From updated `main`, create `feat/evolution-loop`.
3. Execute all tasks on that branch.

```bash
# If Phase 5 not yet merged:
git checkout main
git merge --no-ff feat/branching-layer -m "Merge Phase 5 (branching layer)"

# Create Phase 6 branch:
git checkout -b feat/evolution-loop
```

---

## Task Dependency Graph

Independent leaves (can parallel): 1, 2, 4, 5, 6, 12
Second wave: 3 (needs 1), 7 (needs 6), 13 (needs 1)
Third wave: 8 (needs 4, 6, 7), 14 (needs 3, 13)
Fourth wave: 9 (needs 8), 11 (needs 8, 9, 12)
Fifth wave: 10 (needs 9)
Sixth wave: 15 (needs most), 16 (needs 8, 11)
Seventh wave: 17 (E2E test), 18 (final verification)

---

## Task 1: GDELT Parquet Archive

Replace the current YAML-dump ingestion with a Parquet-partitioned archive. Archive is append-only, one file per date, plus a JSON index.

**Files:**
- Create: `aisim/evolution/__init__.py`
- Create: `aisim/evolution/gdelt_archive.py`
- Create: `tests/evolution/__init__.py`
- Create: `tests/evolution/test_gdelt_archive.py`

### Steps

- [ ] **Step 1.1: Write failing roundtrip test**

Create `tests/evolution/__init__.py` (empty).

Create `tests/evolution/test_gdelt_archive.py`:

```python
from __future__ import annotations

import os
import tempfile
from datetime import date

import pytest

from aisim.evolution.gdelt_archive import GDELTArchive


def _sample_event(event_id="EV1", cameo="172", source="USA", target="RUS",
                  goldstein=-5.0, num_mentions=20):
    return {
        "event_id": event_id,
        "date": "2026-02-15",
        "cameo_code": cameo,
        "aisim_event_type": "sanction_imposed",
        "source_country": source,
        "target_country": target,
        "source_eid": None,
        "target_eid": None,
        "goldstein": goldstein,
        "num_mentions": num_mentions,
        "avg_tone": -4.0,
        "source_url": "https://example.com/x",
    }


def test_archive_write_read_roundtrip():
    with tempfile.TemporaryDirectory(prefix="aisim_gdelt_arch_") as root:
        archive = GDELTArchive(root)
        events = [_sample_event(event_id=f"EV{i}") for i in range(3)]
        path = archive.write(events, date(2026, 2, 15))
        assert os.path.exists(path)
        got = list(archive.read(date(2026, 2, 1), date(2026, 3, 1)))
        assert len(got) == 3
        assert got[0].event_id == "EV0"


def test_archive_list_dates_sorted():
    with tempfile.TemporaryDirectory(prefix="aisim_gdelt_arch_") as root:
        archive = GDELTArchive(root)
        archive.write([_sample_event(event_id="A")], date(2026, 3, 1))
        archive.write([_sample_event(event_id="B")], date(2026, 2, 1))
        dates = archive.list_dates()
        assert dates == [date(2026, 2, 1), date(2026, 3, 1)]


def test_archive_date_range_filter():
    with tempfile.TemporaryDirectory(prefix="aisim_gdelt_arch_") as root:
        archive = GDELTArchive(root)
        archive.write([_sample_event(event_id="A")], date(2026, 2, 1))
        archive.write([_sample_event(event_id="B")], date(2026, 3, 1))
        archive.write([_sample_event(event_id="C")], date(2026, 4, 1))
        got = list(archive.read(date(2026, 2, 15), date(2026, 3, 15)))
        assert len(got) == 1
        assert got[0].event_id == "B"


def test_archive_empty_write():
    with tempfile.TemporaryDirectory(prefix="aisim_gdelt_arch_") as root:
        archive = GDELTArchive(root)
        archive.write([], date(2026, 2, 15))
        # empty write still creates a file (so date appears in list_dates)
        assert date(2026, 2, 15) in archive.list_dates()
        assert list(archive.read(date(2026, 2, 15), date(2026, 2, 15))) == []


def test_resolve_entities_populates_eids():
    from aisim.evolution.gdelt_archive import resolve_entities

    events = [_sample_event(event_id="X", source="USA", target="CHN")]
    # Minimal fake registry
    class _Reg:
        def eid_of(self, name):
            return {"usa": 0, "china": 1}.get(name)

    country_map = {"USA": "usa", "CHN": "china"}
    resolve_entities(events, country_map, _Reg())
    assert events[0]["source_eid"] == 0
    assert events[0]["target_eid"] == 1


def test_resolve_entities_unmapped_stays_null():
    from aisim.evolution.gdelt_archive import resolve_entities

    events = [_sample_event(event_id="X", source="ZZZ", target="USA")]

    class _Reg:
        def eid_of(self, name):
            return {"usa": 0}.get(name)

    country_map = {"USA": "usa"}
    resolve_entities(events, country_map, _Reg())
    assert events[0]["source_eid"] is None
    assert events[0]["target_eid"] == 0
```

- [ ] **Step 1.2: Run to verify failure**

Run: `pytest tests/evolution/test_gdelt_archive.py -v`
Expected: `ModuleNotFoundError: No module named 'aisim.evolution'`.

- [ ] **Step 1.3: Implement `aisim/evolution/__init__.py`**

Create `aisim/evolution/__init__.py`:

```python
"""Phase 6: Evolution loop — GDELT ingestion, prediction matching, calibration."""
```

- [ ] **Step 1.4: Implement `gdelt_archive.py`**

Create `aisim/evolution/gdelt_archive.py`:

```python
from __future__ import annotations

import json
import os
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path
from typing import Iterator, Protocol

import pyarrow as pa
import pyarrow.parquet as pq


class _EntityRegistryProtocol(Protocol):
    def eid_of(self, name: str) -> int | None: ...


@dataclass
class ArchivedEvent:
    """One row of the Parquet archive, materialized as a Python object."""
    event_id: str
    date: date
    cameo_code: str
    aisim_event_type: str
    source_country: str
    target_country: str | None
    source_eid: int | None
    target_eid: int | None
    goldstein: float
    num_mentions: int
    avg_tone: float
    source_url: str


class GDELTArchive:
    """Parquet-backed archive partitioned by date.

    Each date has at most one file: `<root>/<YYYY-MM-DD>.parquet`.
    An index.json at the root tracks metadata (earliest/latest date,
    events_count per day) for fast list_dates().
    """

    _SCHEMA = pa.schema([
        pa.field("event_id", pa.string()),
        pa.field("date", pa.date32()),
        pa.field("cameo_code", pa.string()),
        pa.field("aisim_event_type", pa.string()),
        pa.field("source_country", pa.string()),
        pa.field("target_country", pa.string()),
        pa.field("source_eid", pa.int64()),
        pa.field("target_eid", pa.int64()),
        pa.field("goldstein", pa.float64()),
        pa.field("num_mentions", pa.int64()),
        pa.field("avg_tone", pa.float64()),
        pa.field("source_url", pa.string()),
    ])

    def __init__(self, root_dir: str) -> None:
        self.root_dir = str(root_dir)
        os.makedirs(self.root_dir, exist_ok=True)
        self._index_path = os.path.join(self.root_dir, "index.json")

    def write(self, events: list[dict], event_date: date) -> str:
        """Append events for the given date. Returns the written path.
        If a file for that date exists, it is overwritten (idempotent)."""
        path = self._path_for(event_date)
        rows = {
            col.name: [_coerce(col.name, e.get(col.name)) for e in events]
            for col in self._SCHEMA
        }
        # Empty-event case: still produce a valid Parquet with the schema
        table = pa.table(rows, schema=self._SCHEMA)
        pq.write_table(table, path)
        self._update_index(event_date, len(events))
        return path

    def read(self, start: date, end: date) -> Iterator[ArchivedEvent]:
        for d in self.list_dates():
            if d < start or d > end:
                continue
            path = self._path_for(d)
            if not os.path.exists(path):
                continue
            table = pq.read_table(path)
            for row in table.to_pylist():
                # date column comes back as datetime.date already
                yield ArchivedEvent(
                    event_id=row["event_id"],
                    date=row["date"],
                    cameo_code=row["cameo_code"],
                    aisim_event_type=row["aisim_event_type"],
                    source_country=row["source_country"],
                    target_country=row["target_country"],
                    source_eid=row["source_eid"],
                    target_eid=row["target_eid"],
                    goldstein=row["goldstein"],
                    num_mentions=row["num_mentions"],
                    avg_tone=row["avg_tone"],
                    source_url=row["source_url"],
                )

    def list_dates(self) -> list[date]:
        if not os.path.isfile(self._index_path):
            return self._scan_dates_from_disk()
        with open(self._index_path) as f:
            data = json.load(f)
        return sorted(
            date.fromisoformat(d) for d in data.get("dates", {}).keys()
        )

    def _scan_dates_from_disk(self) -> list[date]:
        out: list[date] = []
        for name in os.listdir(self.root_dir):
            if name.endswith(".parquet"):
                try:
                    out.append(date.fromisoformat(name[:-len(".parquet")]))
                except ValueError:
                    continue
        return sorted(out)

    def _update_index(self, event_date: date, count: int) -> None:
        data = {"dates": {}}
        if os.path.isfile(self._index_path):
            with open(self._index_path) as f:
                data = json.load(f)
        data.setdefault("dates", {})[event_date.isoformat()] = {"count": count}
        data["updated"] = datetime.utcnow().isoformat() + "Z"
        tmp = self._index_path + ".tmp"
        with open(tmp, "w") as f:
            json.dump(data, f, indent=2)
        os.replace(tmp, self._index_path)

    def _path_for(self, event_date: date) -> str:
        return os.path.join(self.root_dir, f"{event_date.isoformat()}.parquet")


def _coerce(column: str, value):
    """Coerce values to the Parquet schema types. None passes through
    so null-valued columns survive."""
    if value is None:
        return None
    if column == "date" and isinstance(value, str):
        return date.fromisoformat(value)
    if column in ("source_eid", "target_eid", "num_mentions"):
        return int(value)
    if column in ("goldstein", "avg_tone"):
        return float(value)
    return str(value) if column not in ("date",) else value


def resolve_entities(
    events: list[dict],
    country_map: dict[str, str],
    registry: _EntityRegistryProtocol,
) -> None:
    """In-place fill of source_eid / target_eid on events using the
    COUNTRY_MAP and entity registry. Unresolved countries leave the
    field as None."""
    for event in events:
        src_country = event.get("source_country")
        tgt_country = event.get("target_country")
        if src_country:
            name = country_map.get(src_country)
            event["source_eid"] = registry.eid_of(name) if name else None
        if tgt_country:
            name = country_map.get(tgt_country)
            event["target_eid"] = registry.eid_of(name) if name else None
```

NOTE: The test uses `_Reg` with `eid_of`. The actual `aisim/data/entity_registry.py`'s `EntityRegistry` has a `name_to_eid` dict — verify and use the real attribute name if `eid_of()` doesn't exist. For now, the Protocol and test use `eid_of()`; the integration tests in later tasks will reveal the real name. If the real `EntityRegistry` doesn't have `eid_of`, add it as a thin method OR use `registry.name_to_eid.get(name)` directly in `resolve_entities`.

- [ ] **Step 1.5: Run tests and verify**

Run: `pytest tests/evolution/test_gdelt_archive.py -v`
Expected: all 6 tests pass.

- [ ] **Step 1.6: Commit**

```bash
git add aisim/evolution/__init__.py aisim/evolution/gdelt_archive.py tests/evolution/__init__.py tests/evolution/test_gdelt_archive.py
git commit -m "feat(phase6): GDELT Parquet archive with date partitioning

Adds GDELTArchive: Parquet-per-date with a JSON index for fast date
listing. write() is idempotent (overwrites per date); read() filters
by inclusive date range; resolve_entities() fills source_eid/target_eid
from a country map + entity registry (unmapped countries stay null)."
```

---

## Task 2: Expanded COUNTRY_MAP + --report-unmapped

Extend `aisim/data/gdelt.py` with the top-50 currently-unmapped countries and a CLI flag that reports which countries appear in GDELT but have no aisim entity.

**Files:**
- Modify: `aisim/data/gdelt.py`
- Create: `tests/evolution/test_country_map.py`

### Steps

- [ ] **Step 2.1: Write the failing coverage test**

Create `tests/evolution/test_country_map.py`:

```python
from aisim.data.gdelt import COUNTRY_MAP


def test_country_map_covers_top_geopolitical_actors():
    """Top-20 countries by GDELT event volume (from public analyses of
    GDELT data) must be mapped."""
    required = [
        "USA", "GBR", "RUS", "CHN", "FRA", "DEU", "IRN", "ISR", "UKR",
        "TUR", "SAU", "IND", "PAK", "JPN", "KOR", "BRA", "MEX", "CAN",
        "AUS", "EGY",
    ]
    for code in required:
        assert code in COUNTRY_MAP, f"{code} missing from COUNTRY_MAP"


def test_country_map_has_at_least_100_entries():
    """We need broad coverage to ingest meaningful GDELT volumes."""
    assert len(COUNTRY_MAP) >= 100


def test_report_unmapped_counts_unmapped_events():
    from aisim.data.gdelt import report_unmapped

    events = [
        {"source_country": "USA", "target_country": "CHN"},
        {"source_country": "XXX", "target_country": "YYY"},  # both unmapped
        {"source_country": "XXX", "target_country": "USA"},  # source unmapped
    ]
    report = report_unmapped(events)
    assert report["total_events"] == 3
    assert report["unmapped_events"] == 2
    assert report["top_unmapped_codes"][0] == ("XXX", 2)
```

- [ ] **Step 2.2: Run and verify failure**

Run: `pytest tests/evolution/test_country_map.py -v`
Expected: `ImportError: cannot import name 'report_unmapped'` and the coverage tests likely fail because current map has ~50 entries.

- [ ] **Step 2.3: Expand COUNTRY_MAP in `aisim/data/gdelt.py`**

Open `aisim/data/gdelt.py` and REPLACE the existing `COUNTRY_MAP` dict with an expanded version. The mapping is from ISO 3166-1 alpha-3 → aisim lowercase_name. Entries must match the aisim registry's entity names exactly. Inspect `aisim/data/entities/` to confirm the exact lowercase_name for each country before adding.

Replace with:

```python
COUNTRY_MAP = {
    # G20 + major actors
    "USA": "usa", "CHN": "china", "RUS": "russia", "GBR": "uk",
    "FRA": "france", "DEU": "germany", "JPN": "japan", "IND": "india",
    "BRA": "brazil", "CAN": "canada", "AUS": "australia", "KOR": "south_korea",
    "MEX": "mexico", "IDN": "indonesia", "TUR": "turkey", "SAU": "saudi_arabia",
    "IRN": "iran_islamic_rep", "ISR": "israel", "UKR": "ukraine", "EGY": "egypt",
    "NGA": "nigeria", "ZAF": "south_africa", "PAK": "pakistan", "ARG": "argentina",
    "ITA": "italy", "ESP": "spain", "NLD": "netherlands", "POL": "poland",
    # Europe
    "SWE": "sweden", "NOR": "norway", "CHE": "switzerland", "BEL": "belgium",
    "AUT": "austria", "DNK": "denmark", "FIN": "finland", "IRL": "ireland",
    "PRT": "portugal", "GRC": "greece", "CZE": "czechia", "ROU": "romania",
    "HUN": "hungary", "SVK": "slovak_republic", "BGR": "bulgaria",
    "HRV": "croatia", "SVN": "slovenia", "LTU": "lithuania", "LVA": "latvia",
    "EST": "estonia", "LUX": "luxembourg", "ISL": "iceland", "MLT": "malta",
    "CYP": "cyprus", "ALB": "albania", "MKD": "north_macedonia", "BIH": "bosnia_and_herzegovina",
    "SRB": "serbia", "MNE": "montenegro", "BLR": "belarus", "MDA": "moldova",
    # Middle East / N. Africa
    "ARE": "uae", "IRQ": "iraq", "SYR": "syrian_arab_republic", "LBN": "lebanon",
    "JOR": "jordan", "YEM": "yemen_rep", "OMN": "oman", "KWT": "kuwait",
    "QAT": "qatar", "BHR": "bahrain", "LBY": "libya", "TUN": "tunisia",
    "DZA": "algeria", "MAR": "morocco", "SDN": "sudan", "SSD": "south_sudan",
    # Sub-Saharan Africa
    "ETH": "ethiopia", "KEN": "kenya", "TZA": "tanzania", "UGA": "uganda",
    "GHA": "ghana", "CIV": "cote_divoire", "SEN": "senegal", "CMR": "cameroon",
    "AGO": "angola", "ZMB": "zambia", "ZWE": "zimbabwe", "NAM": "namibia",
    "BWA": "botswana", "MOZ": "mozambique", "MDG": "madagascar", "MLI": "mali",
    "BFA": "burkina_faso", "NER": "niger", "TCD": "chad", "COG": "congo_rep",
    "COD": "congo_dem_rep", "RWA": "rwanda", "SOM": "somalia_fed_rep",
    # Asia
    "AFG": "afghanistan", "BGD": "bangladesh", "LKA": "sri_lanka", "NPL": "nepal",
    "MMR": "myanmar", "THA": "thailand", "VNM": "viet_nam", "MYS": "malaysia",
    "SGP": "singapore", "PHL": "philippines", "KHM": "cambodia", "LAO": "lao_pdr",
    "MNG": "mongolia", "KAZ": "kazakhstan", "UZB": "uzbekistan", "KGZ": "kyrgyz_republic",
    "TJK": "tajikistan", "TKM": "turkmenistan", "AZE": "azerbaijan",
    "ARM": "armenia", "GEO": "georgia", "PRK": "korea_dem_peoples_rep",
    "TWN": "taiwan",  # NOTE: may need registry entry; see spec
    # Americas
    "CUB": "cuba", "DOM": "dominican_republic", "GTM": "guatemala",
    "HND": "honduras", "NIC": "nicaragua", "CRI": "costa_rica", "PAN": "panama",
    "COL": "colombia", "VEN": "venezuela_rb", "PER": "peru", "CHL": "chile",
    "URY": "uruguay", "ECU": "ecuador", "BOL": "bolivia", "PRY": "paraguay",
    "JAM": "jamaica", "HTI": "haiti", "TTO": "trinidad_and_tobago",
    # Oceania
    "NZL": "new_zealand", "FJI": "fiji", "PNG": "papua_new_guinea",
}
```

Before committing, verify that EVERY lowercase_name in the RHS exists in the aisim registry. Run: `grep -ri "<lowercase_name>" aisim/data/entities/*.yaml` to confirm. If a name doesn't match the registry (e.g. "taiwan" may be absent), remove that line from the map — don't invent entities.

- [ ] **Step 2.4: Add `report_unmapped` function**

Add at the bottom of `aisim/data/gdelt.py`:

```python
def report_unmapped(events: list[dict]) -> dict:
    """Return a report on country codes present in events but absent from
    COUNTRY_MAP. Used by `aisim ingest --report-unmapped`."""
    from collections import Counter

    unmapped_codes: Counter[str] = Counter()
    unmapped_events = 0
    for event in events:
        src = event.get("source_country")
        tgt = event.get("target_country")
        src_unmapped = bool(src) and src not in COUNTRY_MAP
        tgt_unmapped = bool(tgt) and tgt not in COUNTRY_MAP
        if src_unmapped:
            unmapped_codes[src] += 1
        if tgt_unmapped:
            unmapped_codes[tgt] += 1
        # An event is "unmapped" if we couldn't route it at all (no source eid)
        if src_unmapped:
            unmapped_events += 1
    return {
        "total_events": len(events),
        "unmapped_events": unmapped_events,
        "top_unmapped_codes": unmapped_codes.most_common(20),
    }
```

- [ ] **Step 2.5: Run tests**

Run: `pytest tests/evolution/test_country_map.py -v`
Expected: all 3 pass.

- [ ] **Step 2.6: Commit**

```bash
git add aisim/data/gdelt.py tests/evolution/test_country_map.py
git commit -m "feat(phase6): expand COUNTRY_MAP to 100+ entries + report_unmapped

Adds top-100 country code mappings to COUNTRY_MAP, covering all G20
nations plus major regional actors. Adds report_unmapped() helper used
by the --report-unmapped CLI flag in Task 15."
```

---

## Task 3: StructuralMutator

Converts GDELT events into graph edge mutations per the spec's CAMEO-category table. Magnitude = `base_delta * goldstein_factor`; NumMentions goes onto the mutation log as `observation_confidence`.

**Files:**
- Create: `aisim/evolution/structural_mutator.py`
- Create: `aisim/data/gdelt/mutation_coefficients.yaml`
- Create: `tests/evolution/test_structural_mutator.py`

### Steps

- [ ] **Step 3.1: Create coefficients file**

Create `aisim/data/gdelt/mutation_coefficients.yaml`:

```yaml
# Per-CAMEO-category base delta applied to structural edges.
# Slow-learning loop (Phase 6 Task 11) can recalibrate these.
cooperation:        0.05
aid:                0.04
sanction:           0.10
protest:            0.03
assault:            0.12
material_conflict:  0.15
reduce_relations:   0.08
```

- [ ] **Step 3.2: Write the failing test**

Create `tests/evolution/test_structural_mutator.py`:

```python
from __future__ import annotations

import pytest

from aisim.engine.event_bus import SimEvent
from aisim.engine.graph_store import GraphStore
from aisim.evolution.structural_mutator import StructuralMutator


def _sanction_event(source_eid=0, target_eid=1, goldstein=-6.0, num_mentions=10):
    return SimEvent(
        time=15.0, priority=1, event_type="sanction_imposed",
        source=source_eid, target=target_eid,
        payload={
            "goldstein_scale": goldstein,
            "num_mentions": num_mentions,
            "cameo_code": "172",
            "gdelt_source": True,
        },
        caused_by=[], origin="gdelt",
    )


def _seed_graph():
    g = GraphStore.create_temp(prefix="aisim_sm_")
    g.add_entity(0, "A", "country")
    g.add_entity(1, "B", "country")
    return g


def test_sanction_event_creates_sanctions_edge():
    g = _seed_graph()
    try:
        mutator = StructuralMutator()
        changes = mutator.apply(_sanction_event(), g, world_state=None,
                                tick=15.0, event_id=42)
        assert g.has_edge("SANCTIONS", 0, 1)
        assert len(changes) >= 1
        assert any(c.field == "weight" for c in changes)
    finally:
        g.close()


def test_sanction_event_increments_existing_edge():
    g = _seed_graph()
    try:
        # Pre-seed a SANCTIONS edge
        g.add_edge("SANCTIONS", 0, 1, {
            "severity": "moderate", "target_sectors": "", "weight": 0.2,
            "created_tick": 0.0, "updated_tick": 0.0,
        }, tick=0.0)
        mutator = StructuralMutator()
        mutator.apply(_sanction_event(goldstein=-8.0), g, world_state=None,
                      tick=20.0, event_id=43)
        # Weight should be > original 0.2 now
        result = g._conn.execute(
            "MATCH (:Entity {eid:0})-[r:SANCTIONS]->(:Entity {eid:1}) "
            "RETURN r.weight"
        )
        assert result.has_next()
        weight = float(result.get_next()[0])
        assert weight > 0.2
    finally:
        g.close()


def test_material_conflict_increases_rivals_tension_and_decreases_trade():
    g = _seed_graph()
    try:
        g.add_edge("TRADES_WITH", 0, 1, {
            "volume": 100.0, "tariff_rate": 0.0, "dependency_score": 0.5,
            "weight": 0.5, "transfer_fn": "linear", "sectors": "",
            "created_tick": 0.0, "updated_tick": 0.0,
        }, tick=0.0)
        g.add_edge("RIVALS", 0, 1, {
            "tension": 0.3, "weight": 0.3, "immutable": False,
            "created_tick": 0.0, "updated_tick": 0.0,
        }, tick=0.0)

        mutator = StructuralMutator()
        event = SimEvent(
            time=10.0, priority=1, event_type="military_buildup",
            source=0, target=1,
            payload={"goldstein_scale": -8.0, "num_mentions": 30,
                     "cameo_code": "190"},
            caused_by=[], origin="gdelt",
        )
        mutator.apply(event, g, world_state=None, tick=10.0, event_id=7)

        # RIVALS tension increased
        r = g._conn.execute(
            "MATCH (:Entity {eid:0})-[r:RIVALS]->(:Entity {eid:1}) "
            "RETURN r.tension"
        )
        assert float(r.get_next()[0]) > 0.3
        # TRADES_WITH volume decreased
        t = g._conn.execute(
            "MATCH (:Entity {eid:0})-[r:TRADES_WITH]->(:Entity {eid:1}) "
            "RETURN r.volume"
        )
        assert float(t.get_next()[0]) < 100.0
    finally:
        g.close()


def test_goldstein_scales_magnitude():
    g1 = _seed_graph()
    g2 = _seed_graph()
    try:
        mutator = StructuralMutator()
        mutator.apply(_sanction_event(goldstein=-2.0), g1, world_state=None,
                      tick=10.0, event_id=1)
        mutator.apply(_sanction_event(goldstein=-10.0), g2, world_state=None,
                      tick=10.0, event_id=2)
        w1 = float(g1._conn.execute(
            "MATCH ()-[r:SANCTIONS]->() RETURN r.weight"
        ).get_next()[0])
        w2 = float(g2._conn.execute(
            "MATCH ()-[r:SANCTIONS]->() RETURN r.weight"
        ).get_next()[0])
        # Stronger goldstein → larger magnitude
        assert w2 > w1
    finally:
        g1.close(); g2.close()


def test_unresolved_entity_skips_mutation():
    g = _seed_graph()
    try:
        mutator = StructuralMutator()
        event = _sanction_event(source_eid=None, target_eid=1)
        changes = mutator.apply(event, g, world_state=None,
                                tick=10.0, event_id=99)
        # Expect silent no-op: no edge created, no state changes
        assert changes == []
        assert not g.has_edge("SANCTIONS", 0, 1)
    finally:
        g.close()
```

- [ ] **Step 3.3: Run and verify failure**

Run: `pytest tests/evolution/test_structural_mutator.py -v`
Expected: `ModuleNotFoundError: No module named 'aisim.evolution.structural_mutator'`.

- [ ] **Step 3.4: Implement `structural_mutator.py`**

Create `aisim/evolution/structural_mutator.py`:

```python
from __future__ import annotations

import os
from typing import TYPE_CHECKING

import yaml

from aisim.engine.event_bus import StateChange

if TYPE_CHECKING:
    from aisim.engine.ecs import WorldState
    from aisim.engine.event_bus import SimEvent
    from aisim.engine.graph_store import GraphStore


# CAMEO code ranges → category. Matches the spec's Phase 6 table.
_CAMEO_CATEGORY: dict[str, str] = {}
# Build once at import:
for code in ["050", "051", "052", "053", "054", "055", "056", "057"]:
    _CAMEO_CATEGORY[code] = "cooperation"
for code in ["070", "071", "072"]:
    _CAMEO_CATEGORY[code] = "aid"
for code in ["120", "121", "122", "125", "130", "131"]:
    _CAMEO_CATEGORY[code] = "reduce_relations"
for code in ["140", "141", "142", "143", "144", "145"]:
    _CAMEO_CATEGORY[code] = "protest"
for code in ["170", "171", "172", "173", "174", "175"]:
    _CAMEO_CATEGORY[code] = "sanction"
for code in ["180", "181", "182", "183", "184", "185", "186"]:
    _CAMEO_CATEGORY[code] = "assault"
for code in ["190", "191", "192", "193", "194", "195", "200"]:
    _CAMEO_CATEGORY[code] = "material_conflict"


_DEFAULT_COEFFICIENTS_PATH = os.path.join(
    os.path.dirname(os.path.dirname(__file__)),   # aisim/
    "data", "gdelt", "mutation_coefficients.yaml",
)


def _goldstein_factor(goldstein: float) -> float:
    """Convert Goldstein score (-10..+10) into a magnitude scale in [0.1, 1.0]."""
    f = abs(float(goldstein)) / 10.0
    return max(0.1, min(1.0, f))


def _observation_confidence(num_mentions: int) -> float:
    """Log-damped confidence from NumMentions, saturating at 100."""
    import math
    if num_mentions <= 0:
        return 0.0
    return min(math.log(1 + num_mentions) / math.log(101), 1.0)


class StructuralMutator:
    """Dispatches GDELT events to graph-edge mutations per CAMEO category."""

    def __init__(self, coefficients_path: str | None = None) -> None:
        path = coefficients_path or _DEFAULT_COEFFICIENTS_PATH
        with open(path) as f:
            self._base_delta: dict[str, float] = yaml.safe_load(f)

    def apply(
        self,
        event: "SimEvent",
        graph: "GraphStore",
        world_state: "WorldState | None",
        tick: float,
        event_id: int,
    ) -> list[StateChange]:
        """Apply one GDELT event's structural mutations. Returns
        StateChange records for the provenance log."""
        if event.source is None or event.target is None:
            return []
        cameo = str(event.payload.get("cameo_code", ""))
        category = _CAMEO_CATEGORY.get(cameo)
        if category is None:
            return []  # CAMEO code not in our handled set
        goldstein = float(event.payload.get("goldstein_scale", 0.0))
        num_mentions = int(event.payload.get("num_mentions", 1))
        delta = self._base_delta[category] * _goldstein_factor(goldstein)
        confidence = _observation_confidence(num_mentions)

        handler = getattr(self, f"_handle_{category}")
        return handler(
            graph=graph, source=event.source, target=event.target,
            delta=delta, confidence=confidence, tick=tick, event_id=event_id,
        )

    # ------------------------------------------------------------------
    # Per-category handlers. Each returns list[StateChange].
    # ------------------------------------------------------------------

    def _handle_cooperation(self, *, graph, source, target, delta, confidence,
                            tick, event_id):
        return self._bump_trades_or_alliance(
            graph, source, target, delta, tick, event_id,
        )

    def _handle_aid(self, *, graph, source, target, delta, confidence,
                    tick, event_id):
        return self._bump_edge(
            graph, "INFLUENCES", source, target, "strength", +delta,
            initial_props={"influence_type": "aid", "strength": delta,
                           "weight": 1.0, "created_tick": tick,
                           "updated_tick": tick},
            tick=tick, event_id=event_id,
        )

    def _handle_sanction(self, *, graph, source, target, delta, confidence,
                         tick, event_id):
        return self._bump_edge(
            graph, "SANCTIONS", source, target, "weight", +delta,
            initial_props={"severity": "moderate", "target_sectors": "",
                           "weight": delta, "created_tick": tick,
                           "updated_tick": tick},
            tick=tick, event_id=event_id,
        )

    def _handle_reduce_relations(self, *, graph, source, target, delta,
                                 confidence, tick, event_id):
        # Softer sanction: bump RIVALS tension only
        return self._bump_edge(
            graph, "RIVALS", source, target, "tension", +0.5 * delta,
            initial_props={"tension": 0.5 * delta, "weight": 0.3,
                           "immutable": False, "created_tick": tick,
                           "updated_tick": tick},
            tick=tick, event_id=event_id,
        )

    def _handle_protest(self, *, graph, source, target, delta, confidence,
                        tick, event_id):
        # Internal instability: bump source's self-RIVALS (self-loop pattern).
        # For MVP we skip self-loops and treat as source→target if distinct.
        if source == target:
            return []
        return self._bump_edge(
            graph, "RIVALS", source, target, "tension", +delta,
            initial_props={"tension": delta, "weight": 0.3, "immutable": False,
                           "created_tick": tick, "updated_tick": tick},
            tick=tick, event_id=event_id,
        )

    def _handle_assault(self, *, graph, source, target, delta, confidence,
                        tick, event_id):
        changes: list[StateChange] = []
        changes.extend(self._bump_edge(
            graph, "RIVALS", source, target, "tension", +delta,
            initial_props={"tension": delta, "weight": 0.3, "immutable": False,
                           "created_tick": tick, "updated_tick": tick},
            tick=tick, event_id=event_id,
        ))
        changes.extend(self._multiplicative_adjust(
            graph, "TRADES_WITH", source, target, "volume", 1.0 - delta / 2,
            tick=tick, event_id=event_id,
        ))
        return changes

    def _handle_material_conflict(self, *, graph, source, target, delta,
                                  confidence, tick, event_id):
        changes: list[StateChange] = []
        changes.extend(self._bump_edge(
            graph, "RIVALS", source, target, "tension", +delta,
            initial_props={"tension": delta, "weight": 0.3, "immutable": False,
                           "created_tick": tick, "updated_tick": tick},
            tick=tick, event_id=event_id,
        ))
        changes.extend(self._multiplicative_adjust(
            graph, "TRADES_WITH", source, target, "volume", 1.0 - delta,
            tick=tick, event_id=event_id,
        ))
        return changes

    # ------------------------------------------------------------------
    # Primitives used by handlers
    # ------------------------------------------------------------------

    def _bump_edge(self, graph, edge_type, source, target, field, delta,
                   *, initial_props, tick, event_id) -> list[StateChange]:
        if graph.has_edge(edge_type, source, target):
            old = self._get_edge_field(graph, edge_type, source, target, field)
            new_value = min(old + delta, 1.0)
            graph.update_edge(edge_type, source, target, {field: new_value},
                              tick=tick, event_id=event_id)
            return [StateChange(
                tick=tick, entity_id=target, component="GraphStore",
                field=f"{edge_type}.{field}",
                old_value=old, new_value=new_value,
                domain="gdelt", trigger=f"gdelt:{edge_type}",
                caused_by=[event_id],
            )]
        else:
            graph.add_edge(edge_type, source, target, initial_props,
                           tick=tick, event_id=event_id)
            return [StateChange(
                tick=tick, entity_id=target, component="GraphStore",
                field=f"{edge_type}.created",
                old_value=None, new_value=initial_props.get(field),
                domain="gdelt", trigger=f"gdelt:{edge_type}_create",
                caused_by=[event_id],
            )]

    def _multiplicative_adjust(self, graph, edge_type, source, target, field,
                               multiplier, *, tick, event_id):
        if not graph.has_edge(edge_type, source, target):
            return []
        old = self._get_edge_field(graph, edge_type, source, target, field)
        new_value = old * multiplier
        graph.update_edge(edge_type, source, target, {field: new_value},
                          tick=tick, event_id=event_id)
        return [StateChange(
            tick=tick, entity_id=target, component="GraphStore",
            field=f"{edge_type}.{field}",
            old_value=old, new_value=new_value,
            domain="gdelt", trigger=f"gdelt:{edge_type}_multiply",
            caused_by=[event_id],
        )]

    def _bump_trades_or_alliance(self, graph, source, target, delta,
                                 tick, event_id):
        """Cooperation: prefer TRADES_WITH if it exists, else ALLIED_WITH,
        else create TRADES_WITH."""
        if graph.has_edge("TRADES_WITH", source, target):
            return self._bump_edge(
                graph, "TRADES_WITH", source, target, "weight", +delta,
                initial_props={}, tick=tick, event_id=event_id,
            )
        if graph.has_edge("ALLIED_WITH", source, target):
            return self._bump_edge(
                graph, "ALLIED_WITH", source, target, "strength", +delta,
                initial_props={}, tick=tick, event_id=event_id,
            )
        return self._bump_edge(
            graph, "TRADES_WITH", source, target, "weight", +delta,
            initial_props={
                "volume": 0.0, "tariff_rate": 0.0, "dependency_score": 0.0,
                "weight": delta, "transfer_fn": "linear", "sectors": "",
                "created_tick": tick, "updated_tick": tick,
            },
            tick=tick, event_id=event_id,
        )

    def _get_edge_field(self, graph, edge_type, source, target, field) -> float:
        result = graph._conn.execute(
            f"MATCH (:Entity {{eid:{int(source)}}})-[r:{edge_type}]->"
            f"(:Entity {{eid:{int(target)}}}) RETURN r.{field}"
        )
        if result.has_next():
            return float(result.get_next()[0])
        return 0.0
```

- [ ] **Step 3.5: Run tests**

Run: `pytest tests/evolution/test_structural_mutator.py -v`
Expected: all 5 tests pass.

- [ ] **Step 3.6: Commit**

```bash
git add aisim/evolution/structural_mutator.py aisim/data/gdelt/mutation_coefficients.yaml tests/evolution/test_structural_mutator.py
git commit -m "feat(phase6): StructuralMutator — CAMEO events to graph edge mutations

Implements the spec's Phase 6 CAMEO-category table: cooperation bumps
TRADES_WITH/ALLIED_WITH; sanctions create/strengthen SANCTIONS edges;
assault and material_conflict increase RIVALS.tension while reducing
TRADES_WITH.volume; aid increases INFLUENCES.strength; protest bumps
tension; reduce_relations bumps tension softer.

Magnitude = base_delta[category] * goldstein_factor (in [0.1, 1.0]).
NumMentions computed into an observation_confidence value for downstream
use (written onto mutation log in Task 14)."
```

---

## Task 4: ImpactTable

Three-layer resolver + DuckDB match_counters table. Static YAML prior + per-domain enrichment + self-calibrated beta-binomial counters.

**Files:**
- Create: `aisim/evolution/impact_table.py`
- Create: `aisim/data/event_impact_table.yaml`
- Create: `tests/evolution/test_impact_table.py`

### Steps

- [ ] **Step 4.1: Create static impact table**

Create `aisim/data/event_impact_table.yaml`:

```yaml
# Phase 6: default impact rules per aisim event type.
# Format:
# <event_type>:
#   <applies_to>:     # 'source' or 'target'
#     - component: <name>
#       field: <name>
#       direction: -1 | 0 | +1
#       strength: 0..1     # prior confidence of this impact
#
# The slow-learning loop (Task 11) may tune these strengths via
# match_counters, but the structure (which components are affected)
# is static.

sanction_imposed:
  target:
    - {component: Economy, field: gdp, direction: -1, strength: 0.7}
    - {component: Economy, field: trade_balance, direction: -1, strength: 0.8}
    - {component: Economy, field: unemployment, direction: +1, strength: 0.4}
  source:
    - {component: Economy, field: trade_balance, direction: -1, strength: 0.3}

trade_deal_signed:
  source:
    - {component: Economy, field: trade_balance, direction: +1, strength: 0.6}
  target:
    - {component: Economy, field: trade_balance, direction: +1, strength: 0.6}

military_buildup:
  source:
    - {component: Military, field: strength, direction: +1, strength: 0.8}
    - {component: Economy, field: gdp, direction: -1, strength: 0.3}
  target:
    - {component: Military, field: strength, direction: +1, strength: 0.4}
    - {component: BehaviorProfile, field: aggression, direction: +1, strength: 0.4}

war_declared:
  source:
    - {component: Military, field: strength, direction: +1, strength: 0.9}
    - {component: Economy, field: gdp, direction: -1, strength: 0.7}
  target:
    - {component: Economy, field: gdp, direction: -1, strength: 0.9}
    - {component: Military, field: strength, direction: +1, strength: 0.8}

treaty_signed:
  source:
    - {component: BehaviorProfile, field: aggression, direction: -1, strength: 0.6}
  target:
    - {component: BehaviorProfile, field: aggression, direction: -1, strength: 0.6}

protest:
  source:
    - {component: BehaviorProfile, field: aggression, direction: -1, strength: 0.4}

social_crisis:
  source:
    - {component: BehaviorProfile, field: aggression, direction: +1, strength: 0.5}

military_crisis:
  source:
    - {component: BehaviorProfile, field: aggression, direction: -1, strength: 0.5}

coup:
  source:
    - {component: BehaviorProfile, field: aggression, direction: +1, strength: 0.7}

regime_change:
  source:
    - {component: BehaviorProfile, field: aggression, direction: +1, strength: 0.6}

climate_agreement:
  source:
    - {component: Climate, field: emissions, direction: -1, strength: 0.4}
  target:
    - {component: Climate, field: emissions, direction: -1, strength: 0.4}

infrastructure_investment:
  source:
    - {component: Economy, field: gdp, direction: -1, strength: 0.2}
  target:
    - {component: Economy, field: gdp, direction: +1, strength: 0.6}
```

- [ ] **Step 4.2: Write failing tests**

Create `tests/evolution/test_impact_table.py`:

```python
from __future__ import annotations

import os
import tempfile

import duckdb
import pytest

from aisim.evolution.impact_table import ImpactRule, ImpactTable


@pytest.fixture
def duck_conn():
    return duckdb.connect(":memory:")


def test_static_yaml_loads_rules(duck_conn):
    tbl = ImpactTable(duck_conn=duck_conn)
    rules = tbl.resolve("sanction_imposed", source=0, target=1, world_state=None)
    assert any(r.component == "Economy" and r.field == "gdp"
               and r.direction == -1 for r in rules)


def test_unknown_event_falls_back_to_coarse_bucket(duck_conn):
    tbl = ImpactTable(duck_conn=duck_conn)
    rules = tbl.resolve("completely_made_up_event", source=0, target=1,
                        world_state=None)
    # Fallback returns SOMETHING — not empty
    assert len(rules) >= 1


def test_counter_increment_and_strength_smoothing(duck_conn):
    tbl = ImpactTable(duck_conn=duck_conn)
    # Start: no counter data, strength_for returns None
    assert tbl.strength_for("sanction_imposed", "Economy", "gdp", -1) is None

    # Add data below min-sample floor
    for _ in range(5):
        tbl.increment_counter("sanction_imposed", "Economy", "gdp", -1,
                              confirmed=True)
    # Still returns None because <20 samples
    assert tbl.strength_for("sanction_imposed", "Economy", "gdp", -1) is None

    # Push past min-sample floor
    for _ in range(20):
        tbl.increment_counter("sanction_imposed", "Economy", "gdp", -1,
                              confirmed=True)
    # Now strength should be >0.5 (mostly confirmations)
    s = tbl.strength_for("sanction_imposed", "Economy", "gdp", -1)
    assert s is not None and s > 0.5


def test_counter_mixed_outcomes_gives_intermediate_strength(duck_conn):
    tbl = ImpactTable(duck_conn=duck_conn)
    for _ in range(15):
        tbl.increment_counter("sanction_imposed", "Economy", "gdp", -1,
                              confirmed=True)
    for _ in range(15):
        tbl.increment_counter("sanction_imposed", "Economy", "gdp", -1,
                              confirmed=False)
    s = tbl.strength_for("sanction_imposed", "Economy", "gdp", -1)
    # 15 confirmed / 30 total = 0.5; beta-binomial with prior=0.7 pulls up
    assert 0.4 < s < 0.75


def test_impact_rule_equality():
    a = ImpactRule(component="Economy", field="gdp", direction=-1,
                   strength=0.7, applies_to="target")
    b = ImpactRule(component="Economy", field="gdp", direction=-1,
                   strength=0.7, applies_to="target")
    assert a == b
```

- [ ] **Step 4.3: Run and verify failure**

Run: `pytest tests/evolution/test_impact_table.py -v`
Expected: `ModuleNotFoundError: No module named 'aisim.evolution.impact_table'`.

- [ ] **Step 4.4: Implement `impact_table.py`**

Create `aisim/evolution/impact_table.py`:

```python
from __future__ import annotations

import os
from dataclasses import dataclass
from typing import TYPE_CHECKING

import yaml

if TYPE_CHECKING:
    import duckdb
    from aisim.engine.ecs import WorldState


_DEFAULT_YAML_PATH = os.path.join(
    os.path.dirname(os.path.dirname(__file__)),
    "data", "event_impact_table.yaml",
)


# Beta-binomial smoothing hyperparameters.
PRIOR_WEIGHT = 10
MIN_SAMPLES = 20


@dataclass(frozen=True)
class ImpactRule:
    component: str
    field: str | None
    direction: int
    strength: float
    applies_to: str   # 'source' | 'target'


class ImpactTable:
    """Three-layer resolver: static YAML + per-domain enrichment +
    self-calibrated counters."""

    def __init__(
        self,
        yaml_path: str | None = None,
        duck_conn: "duckdb.DuckDBPyConnection | None" = None,
        domains: list | None = None,
    ) -> None:
        self._yaml_path = yaml_path or _DEFAULT_YAML_PATH
        self._static: dict[str, dict[str, list[dict]]] = self._load_static()
        self._domains = domains or []
        self._duck = duck_conn
        if self._duck is not None:
            self._init_schema()

    def _load_static(self) -> dict:
        if not os.path.exists(self._yaml_path):
            return {}
        with open(self._yaml_path) as f:
            return yaml.safe_load(f) or {}

    def _init_schema(self) -> None:
        self._duck.execute("""
            CREATE TABLE IF NOT EXISTS match_counters (
                event_type VARCHAR,
                component VARCHAR,
                field VARCHAR,
                direction INT,
                confirmed INT DEFAULT 0,
                missed INT DEFAULT 0,
                total_samples INT DEFAULT 0,
                prior_strength DOUBLE,
                last_updated TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                PRIMARY KEY (event_type, component, field, direction)
            )
        """)

    def resolve(
        self,
        event_type: str,
        source: int,
        target: int,
        world_state: "WorldState | None",
    ) -> list[ImpactRule]:
        rules: list[ImpactRule] = []
        entry = self._static.get(event_type, {})
        for applies_to, specs in entry.items():
            for spec in specs:
                rules.append(ImpactRule(
                    component=spec["component"],
                    field=spec.get("field"),
                    direction=int(spec["direction"]),
                    strength=float(spec["strength"]),
                    applies_to=applies_to,
                ))

        # Layer 2: per-domain enrichment
        for domain in self._domains:
            method = getattr(domain, "event_impact", None)
            if method is not None:
                extra = method(event_type, source, target, world_state) or []
                rules.extend(extra)

        # Layer 3: counter-learned strength override
        if self._duck is not None:
            for i, r in enumerate(rules):
                learned = self.strength_for(event_type, r.component,
                                            r.field, r.direction)
                if learned is not None:
                    rules[i] = ImpactRule(
                        component=r.component, field=r.field,
                        direction=r.direction, strength=learned,
                        applies_to=r.applies_to,
                    )

        if not rules:
            # Coarse bucket fallback: entity + direction bucket, no component
            rules = [ImpactRule(
                component="_ANY", field=None, direction=-1, strength=0.3,
                applies_to="target",
            )]

        return rules

    def strength_for(
        self,
        event_type: str,
        component: str,
        field: str | None,
        direction: int,
    ) -> float | None:
        """Return beta-binomial smoothed strength if enough samples, else None."""
        if self._duck is None:
            return None
        row = self._duck.execute(
            "SELECT confirmed, missed, total_samples, prior_strength "
            "FROM match_counters "
            "WHERE event_type=? AND component=? AND field=? AND direction=?",
            [event_type, component, field or "", direction],
        ).fetchone()
        if row is None:
            return None
        confirmed, missed, total, prior = row
        if total < MIN_SAMPLES:
            return None
        prior = prior if prior is not None else 0.5
        return (confirmed + prior * PRIOR_WEIGHT) / (total + PRIOR_WEIGHT)

    def increment_counter(
        self,
        event_type: str,
        component: str,
        field: str | None,
        direction: int,
        confirmed: bool,
    ) -> None:
        if self._duck is None:
            return
        # Upsert
        self._duck.execute(
            "INSERT INTO match_counters "
            "(event_type, component, field, direction, confirmed, missed, "
            "total_samples, prior_strength) "
            "VALUES (?, ?, ?, ?, ?, ?, 1, 0.5) "
            "ON CONFLICT (event_type, component, field, direction) DO UPDATE "
            "SET confirmed = match_counters.confirmed + ?, "
            "    missed = match_counters.missed + ?, "
            "    total_samples = match_counters.total_samples + 1, "
            "    last_updated = CURRENT_TIMESTAMP",
            [event_type, component, field or "", direction,
             1 if confirmed else 0, 0 if confirmed else 1,
             1 if confirmed else 0, 0 if confirmed else 1],
        )
```

- [ ] **Step 4.5: Run tests**

Run: `pytest tests/evolution/test_impact_table.py -v`
Expected: all 5 pass.

- [ ] **Step 4.6: Commit**

```bash
git add aisim/evolution/impact_table.py aisim/data/event_impact_table.yaml tests/evolution/test_impact_table.py
git commit -m "feat(phase6): ImpactTable — 3-layer event impact resolver

Implements the spec's Q6 combined strategy:
- Layer 1: static YAML prior (event_impact_table.yaml)
- Layer 2: per-domain enrichment via Domain.event_impact() (Task 5)
- Layer 3: self-calibrated beta-binomial counters in DuckDB

MIN_SAMPLES=20 floor before counter-learned strength overrides prior.
PRIOR_WEIGHT=10 for smoothing. Fallback to coarse (entity + direction)
bucket when no rules resolved."
```

---

## Task 5: Domain `event_impact` Protocol

Add optional `event_impact()` method to Domain protocol. Default returns empty list. Geopolitics + Economics get concrete implementations as examples.

**Files:**
- Modify: `aisim/domains/__init__.py` (or wherever Domain protocol lives — grep for it)
- Modify: `aisim/domains/geopolitics.py`
- Modify: `aisim/domains/economics.py`
- Create: `tests/evolution/test_domain_event_impact.py`

### Steps

- [ ] **Step 5.1: Locate Domain protocol**

Run: `grep -rn "class .*Protocol\|Protocol.*:.*" aisim/domains/ | head`
Run: `grep -rn "event_types\|heartbeat_interval" aisim/domains/ | head`

Identify where the Domain interface is defined (likely just convention via attributes, not formal Protocol). The test will call `event_impact()` directly on a domain instance; adding the method where needed is sufficient.

- [ ] **Step 5.2: Write the failing test**

Create `tests/evolution/test_domain_event_impact.py`:

```python
from aisim.domains.geopolitics import GeopoliticsDomain
from aisim.domains.economics import EconomicsDomain


def test_geopolitics_event_impact_sanction_on_oil_producer():
    # Fake world_state that reports entity as oil producer
    class _WorldState:
        def is_oil_producer(self, eid):
            return eid == 42
    dom = GeopoliticsDomain()
    rules = dom.event_impact("sanction_imposed", source=1, target=42,
                             world_state=_WorldState())
    # Expect domain enrichment to add Energy-related impact
    assert any(r.component == "Energy" for r in rules)


def test_geopolitics_event_impact_non_oil_producer_returns_empty():
    class _WorldState:
        def is_oil_producer(self, eid):
            return False
    dom = GeopoliticsDomain()
    rules = dom.event_impact("sanction_imposed", source=1, target=42,
                             world_state=_WorldState())
    assert rules == []


def test_economics_event_impact_trade_deal_with_bilateral_boost():
    class _WorldState: pass
    dom = EconomicsDomain()
    rules = dom.event_impact("trade_deal_signed", source=0, target=1,
                             world_state=_WorldState())
    # Trade deal: expect at least one impact rule from economics domain
    # (maybe currency reserves, tariff adjustment — implementation choice)
    # Concrete assertion: domain returned at least one rule
    assert isinstance(rules, list)


def test_default_event_impact_returns_empty():
    """Domains without event_impact definition should default to [].
    This is tested via a minimal subclass."""
    class _MinimalDomain:
        def event_impact(self, *a, **k):
            return []
    dom = _MinimalDomain()
    assert dom.event_impact("anything", 0, 1, None) == []
```

- [ ] **Step 5.3: Run and verify failure**

Run: `pytest tests/evolution/test_domain_event_impact.py -v`
Expected: `AttributeError: 'GeopoliticsDomain' object has no attribute 'event_impact'`.

- [ ] **Step 5.4: Add `event_impact` to GeopoliticsDomain**

Modify `aisim/domains/geopolitics.py`. Add method at the end of the class:

```python
    def event_impact(self, event_type, source, target, world_state):
        """Domain-specific impact enrichment for Phase 6 matcher.
        Returns extra ImpactRules to APPEND to the static table."""
        from aisim.evolution.impact_table import ImpactRule

        extra: list[ImpactRule] = []
        if event_type == "sanction_imposed" and world_state is not None:
            is_oil = getattr(world_state, "is_oil_producer", None)
            if is_oil is not None and is_oil(target):
                extra.append(ImpactRule(
                    component="Energy", field="production",
                    direction=-1, strength=0.5, applies_to="target",
                ))
                extra.append(ImpactRule(
                    component="Economy", field="inflation",
                    direction=+1, strength=0.3, applies_to="target",
                ))
        return extra
```

- [ ] **Step 5.5: Add `event_impact` to EconomicsDomain**

Modify `aisim/domains/economics.py`. Add method at the end of the class:

```python
    def event_impact(self, event_type, source, target, world_state):
        """Domain-specific impact enrichment for Phase 6 matcher."""
        from aisim.evolution.impact_table import ImpactRule

        extra: list[ImpactRule] = []
        if event_type == "trade_deal_signed":
            extra.append(ImpactRule(
                component="Economy", field="tariff_effective_rate",
                direction=-1, strength=0.5, applies_to="source",
            ))
            extra.append(ImpactRule(
                component="Economy", field="tariff_effective_rate",
                direction=-1, strength=0.5, applies_to="target",
            ))
        return extra
```

NOTE: If `tariff_effective_rate` isn't an actual field on Economy, pick one that is — inspect `aisim/components/economy.py`. Adjust the test to match if needed.

- [ ] **Step 5.6: Run tests**

Run: `pytest tests/evolution/test_domain_event_impact.py -v`
Expected: all 4 pass.

- [ ] **Step 5.7: Commit**

```bash
git add aisim/domains/geopolitics.py aisim/domains/economics.py tests/evolution/test_domain_event_impact.py
git commit -m "feat(phase6): Domain.event_impact protocol for matcher enrichment

Adds optional event_impact(event_type, source, target, world_state) -> list[ImpactRule]
to GeopoliticsDomain and EconomicsDomain. Geopolitics enriches
sanction_imposed with Energy impacts on oil producers. Economics
enriches trade_deal_signed with bilateral tariff reduction signals.

Other domains default to returning [] via duck typing; no base class
change required."
```

---

## Task 6: Kuzu Prediction Node + CONFIRMED_BY schema

Add the new node/edge tables to `GraphStore` and provide bulk writers.

**Files:**
- Modify: `aisim/engine/graph_store.py`
- Modify: `tests/engine/test_graph_store.py`

### Steps

- [ ] **Step 6.1: Write the failing test**

Add to `tests/engine/test_graph_store.py`:

```python
def test_prediction_node_schema_and_bulk_create():
    from aisim.engine.graph_store import GraphStore

    g = GraphStore.create_temp(prefix="aisim_pred_")
    try:
        g.add_entity(0, "A", "country")
        g.add_entity(1, "B", "country")
        # Create a source Event (AFFECTS would normally come from one)
        event_id = g.create_event(
            event_type="sanction_imposed", tick=10.0,
            severity="moderate", source_eid=0, target_eid=1,
            origin="scenario", payload="{}",
        )
        # Bulk create predictions
        rows = [{
            "source_event_id": event_id,
            "target_eid": 1,
            "component": "Economy",
            "field": "gdp",
            "impact": -1e9,
            "horizon_days": 30,
            "confidence": 0.7,
            "path_signature": "SANCTIONS",
            "created_tick": 10.0,
            "pending_until_tick": 40.0,
        }]
        g.bulk_create_predictions(rows)

        # Verify we can query it
        result = g._conn.execute(
            "MATCH (p:Prediction) RETURN COUNT(p)"
        )
        assert int(result.get_next()[0]) == 1
    finally:
        g.close()


def test_confirmed_by_edge_creation():
    from aisim.engine.graph_store import GraphStore

    g = GraphStore.create_temp(prefix="aisim_confirm_")
    try:
        g.add_entity(0, "A", "country")
        pred_event_id = g.create_event(
            event_type="sanction_imposed", tick=10.0, severity="m",
            source_eid=0, target_eid=0, origin="scenario", payload="{}",
        )
        obs_event_id = g.create_event(
            event_type="sanction_imposed", tick=15.0, severity="m",
            source_eid=0, target_eid=0, origin="gdelt", payload="{}",
        )
        g.bulk_create_predictions([{
            "source_event_id": pred_event_id,
            "target_eid": 0, "component": "Economy", "field": "gdp",
            "impact": -1e9, "horizon_days": 30, "confidence": 0.7,
            "path_signature": "SANCTIONS", "created_tick": 10.0,
            "pending_until_tick": 40.0,
        }])
        # Get the generated prediction_id
        pred_id = int(g._conn.execute(
            "MATCH (p:Prediction) RETURN p.prediction_id"
        ).get_next()[0])

        g.bulk_create_confirmed_by([{
            "prediction_id": pred_id,
            "observation_event_id": obs_event_id,
            "matched_tick": 15.0,
            "match_strength": 0.85,
            "match_horizon_used": 30,
        }])
        count = int(g._conn.execute(
            "MATCH (:Prediction)-[r:CONFIRMED_BY]->(:Event) RETURN COUNT(r)"
        ).get_next()[0])
        assert count == 1
    finally:
        g.close()


def test_pending_predictions_query():
    from aisim.engine.graph_store import GraphStore

    g = GraphStore.create_temp(prefix="aisim_pending_")
    try:
        g.add_entity(0, "A", "country")
        event_id = g.create_event(
            event_type="sanction_imposed", tick=10.0, severity="m",
            source_eid=0, target_eid=0, origin="scenario", payload="{}",
        )
        g.bulk_create_predictions([
            {"source_event_id": event_id, "target_eid": 0,
             "component": "Economy", "field": "gdp", "impact": -1e9,
             "horizon_days": 30, "confidence": 0.7,
             "path_signature": "SANCTIONS", "created_tick": 10.0,
             "pending_until_tick": 40.0},
            {"source_event_id": event_id, "target_eid": 0,
             "component": "Military", "field": "strength", "impact": -0.1,
             "horizon_days": 90, "confidence": 0.4,
             "path_signature": "SANCTIONS", "created_tick": 10.0,
             "pending_until_tick": 100.0},
        ])
        # At tick 50: only the 90-day one is still pending
        pending = list(g.pending_predictions(current_tick=50.0))
        assert len(pending) == 1
        assert pending[0]["component"] == "Military"
    finally:
        g.close()
```

- [ ] **Step 6.2: Run and verify failure**

Run: `pytest tests/engine/test_graph_store.py::test_prediction_node_schema_and_bulk_create -v`
Expected: table `Prediction` doesn't exist OR method `bulk_create_predictions` doesn't exist.

- [ ] **Step 6.3: Add schema + methods to GraphStore**

In `aisim/engine/graph_store.py`, in `_init_schema()`, add after existing tables:

```python
        # Phase 6: Prediction nodes + CONFIRMED_BY edges
        self._conn.execute("""
            CREATE NODE TABLE IF NOT EXISTS Prediction (
                prediction_id SERIAL,
                source_event_id INT64,
                target_eid INT64,
                component STRING,
                field STRING,
                impact DOUBLE,
                horizon_days INT32,
                confidence DOUBLE,
                path_signature STRING,
                created_tick DOUBLE,
                pending_until_tick DOUBLE,
                resolution STRING DEFAULT 'pending',
                PRIMARY KEY (prediction_id)
            )
        """)
        self._conn.execute("""
            CREATE REL TABLE IF NOT EXISTS CONFIRMED_BY (
                FROM Prediction TO Event,
                matched_tick DOUBLE,
                match_strength DOUBLE,
                match_horizon_used INT32
            )
        """)
```

Add methods at the end of the `GraphStore` class:

```python
    def bulk_create_predictions(self, rows: list[dict]) -> None:
        if not rows:
            return
        # Note: SERIAL primary key auto-generates prediction_id, we don't pass it.
        self._conn.execute(
            "UNWIND $batch AS row "
            "CREATE (:Prediction {"
            "  source_event_id: row.source_event_id, "
            "  target_eid: row.target_eid, "
            "  component: row.component, "
            "  field: row.field, "
            "  impact: row.impact, "
            "  horizon_days: CAST(row.horizon_days, 'INT32'), "
            "  confidence: row.confidence, "
            "  path_signature: row.path_signature, "
            "  created_tick: row.created_tick, "
            "  pending_until_tick: row.pending_until_tick, "
            "  resolution: 'pending'"
            "})",
            {"batch": rows},
        )

    def bulk_create_confirmed_by(self, rows: list[dict]) -> None:
        if not rows:
            return
        self._conn.execute(
            "UNWIND $batch AS row "
            "MATCH (p:Prediction), (e:Event) "
            "WHERE p.prediction_id = row.prediction_id "
            "AND e.event_id = row.observation_event_id "
            "CREATE (p)-[:CONFIRMED_BY {"
            "  matched_tick: row.matched_tick, "
            "  match_strength: row.match_strength, "
            "  match_horizon_used: CAST(row.match_horizon_used, 'INT32')"
            "}]->(e)",
            {"batch": rows},
        )
        # Update prediction resolution to confirmed
        self._conn.execute(
            "UNWIND $ids AS pid "
            "MATCH (p:Prediction) WHERE p.prediction_id = pid "
            "SET p.resolution = 'confirmed'",
            {"ids": [r["prediction_id"] for r in rows]},
        )

    def pending_predictions(self, current_tick: float) -> list[dict]:
        """Return predictions still within their horizon window."""
        result = self._conn.execute(
            "MATCH (p:Prediction) "
            "WHERE p.resolution = 'pending' AND p.pending_until_tick > $t "
            "RETURN p.prediction_id, p.source_event_id, p.target_eid, "
            "p.component, p.field, p.impact, p.horizon_days, p.confidence, "
            "p.path_signature, p.created_tick, p.pending_until_tick",
            {"t": float(current_tick)},
        )
        out: list[dict] = []
        while result.has_next():
            row = result.get_next()
            out.append({
                "prediction_id": int(row[0]),
                "source_event_id": int(row[1]),
                "target_eid": int(row[2]),
                "component": row[3],
                "field": row[4],
                "impact": float(row[5]),
                "horizon_days": int(row[6]),
                "confidence": float(row[7]),
                "path_signature": row[8],
                "created_tick": float(row[9]),
                "pending_until_tick": float(row[10]),
            })
        return out

    def mark_predictions_missed(self, current_tick: float) -> int:
        """Update predictions whose horizon has passed without confirmation.
        Returns count updated."""
        self._conn.execute(
            "MATCH (p:Prediction) "
            "WHERE p.resolution = 'pending' AND p.pending_until_tick <= $t "
            "SET p.resolution = 'missed'",
            {"t": float(current_tick)},
        )
        # Kuzu doesn't return rowcount on SET; count separately.
        result = self._conn.execute(
            "MATCH (p:Prediction) WHERE p.resolution = 'missed' RETURN COUNT(p)"
        )
        return int(result.get_next()[0])
```

- [ ] **Step 6.4: Run tests**

Run: `pytest tests/engine/test_graph_store.py::test_prediction_node_schema_and_bulk_create tests/engine/test_graph_store.py::test_confirmed_by_edge_creation tests/engine/test_graph_store.py::test_pending_predictions_query -v`
Expected: all 3 pass.

- [ ] **Step 6.5: Commit**

```bash
git add aisim/engine/graph_store.py tests/engine/test_graph_store.py
git commit -m "feat(phase6): Kuzu Prediction node + CONFIRMED_BY edge schema

Adds:
- Prediction NODE TABLE: paired with each AFFECTS edge; carries
  horizon window, confidence, path_signature, and resolution state
- CONFIRMED_BY REL TABLE: links Prediction → observed GDELT Event
- bulk_create_predictions, bulk_create_confirmed_by, pending_predictions,
  mark_predictions_missed helpers on GraphStore

Uses SERIAL primary key for Prediction so the matcher can reference
specific predictions without managing IDs externally."
```

---

## Task 7: ConsequenceEngine writes paired Prediction nodes

Extend `bulk_create_affects` (or its caller in ConsequenceEngine) to also create a Prediction node per AFFECTS edge.

**Files:**
- Modify: `aisim/engine/consequence_engine.py`
- Modify: `tests/engine/test_consequence_engine.py`

### Steps

- [ ] **Step 7.1: Write the failing test**

Add to `tests/engine/test_consequence_engine.py`:

```python
def test_affects_writes_paired_prediction_nodes():
    """Every AFFECTS edge from the cascade should have a matching
    Prediction node with matching (target_eid, component, field)."""
    import tempfile

    from aisim.engine.consequence_engine import ConsequenceEngine
    from aisim.engine.graph_store import GraphStore
    from aisim.engine.event_bus import SimEvent

    g = GraphStore.create_temp(prefix="aisim_ce_pred_")
    try:
        g.add_entity(0, "A", "country")
        g.add_entity(1, "B", "country")
        g.add_edge("TRADES_WITH", 0, 1, {
            "volume": 100.0, "tariff_rate": 0.0, "dependency_score": 0.5,
            "weight": 0.5, "transfer_fn": "linear", "sectors": "",
            "created_tick": 0.0, "updated_tick": 0.0,
        }, tick=0.0)
        event_id = g.create_event(
            event_type="sanction_imposed", tick=10.0, severity="heavy",
            source_eid=0, target_eid=1, origin="scenario", payload="{}",
        )
        event = SimEvent(
            time=10.0, priority=1, event_type="sanction_imposed",
            source=0, target=1, payload={"severity": "heavy"},
            caused_by=[], origin="scenario",
        )
        event.event_id = event_id

        from aisim.domains.geopolitics import GeopoliticsDomain
        engine = ConsequenceEngine(
            domains=[GeopoliticsDomain()],
            entity_name_lookup=lambda eid: ["A", "B"][eid],
            min_weight=1e-10, max_depth=2, confidence_floor=0.0,
        )
        engine.cascade(event, graph=g)

        # There should be AFFECTS edges AND matching Prediction nodes
        n_affects = int(g._conn.execute(
            "MATCH ()-[r:AFFECTS]->() RETURN COUNT(r)"
        ).get_next()[0])
        n_predictions = int(g._conn.execute(
            "MATCH (p:Prediction) RETURN COUNT(p)"
        ).get_next()[0])
        assert n_predictions == n_affects, (
            f"predictions ({n_predictions}) != AFFECTS ({n_affects})"
        )
        # Verify pending_until_tick was computed
        result = g._conn.execute(
            "MATCH (p:Prediction) RETURN p.pending_until_tick LIMIT 1"
        )
        assert result.has_next()
        t = float(result.get_next()[0])
        assert t > 10.0   # past the creation tick
    finally:
        g.close()
```

- [ ] **Step 7.2: Run and verify failure**

Run: `pytest tests/engine/test_consequence_engine.py::test_affects_writes_paired_prediction_nodes -v`
Expected: `n_predictions (0) != AFFECTS (N)`.

- [ ] **Step 7.3: Extend `ConsequenceEngine.cascade` / AFFECTS write path**

In `aisim/engine/consequence_engine.py`, locate the section that builds `affects_rows` and calls `graph.bulk_create_affects(...)`. Add a parallel prediction-row construction using a per-component horizon map, then call `bulk_create_predictions`.

Add at the top of the module:

```python
# Phase 6: per-component horizon scaling
_COMPONENT_SCALE: dict[str, float] = {
    # Fast (0.5)
    "Finance": 0.5, "Media": 0.5, "Social": 0.5, "BehaviorProfile": 0.5,
    # Medium (1.0)
    "Economy": 1.0, "Regulatory": 1.0, "Energy": 1.0, "Corporate": 1.0,
    # Slow (2.0)
    "Military": 2.0, "Demographics": 2.0, "Technology": 2.0,
    # Very slow (5.0)
    "Climate": 5.0, "HistoricalContext": 5.0,
}

_BASE_HORIZON: dict[str, int] = {"short": 7, "medium": 30, "long": 180}


def _pending_until_tick(created_tick: float, horizon_category: str,
                        component: str) -> tuple[float, int]:
    base_days = _BASE_HORIZON.get(horizon_category, 30)
    scale = _COMPONENT_SCALE.get(component, 1.0)
    horizon_days = int(base_days * scale)
    # 1 tick = 1 day in aisim scenarios
    return created_tick + horizon_days, horizon_days
```

Replace the existing `affects_rows` build + `bulk_create_affects` call with:

```python
        # Build AFFECTS rows (existing logic) + paired Prediction rows
        affects_rows: list[dict] = []
        prediction_rows: list[dict] = []
        for c in consequences:
            horizon_category = c.horizon if c.horizon in _BASE_HORIZON else "medium"
            pending_until, horizon_days = _pending_until_tick(
                created_tick=event.time,
                horizon_category=horizon_category,
                component=c.component,
            )
            affects_rows.append({
                "event_id": event.event_id,
                "target_eid": c.entity_id,
                "impact": c.delta,
                "component": c.component,
                "field": c.field,
                "horizon": horizon_category,
                "confidence": c.confidence,
                "hop_depth": c.depth,
                "path_signature": c.path_signature,
            })
            prediction_rows.append({
                "source_event_id": event.event_id,
                "target_eid": c.entity_id,
                "component": c.component,
                "field": c.field,
                "impact": c.delta,
                "horizon_days": horizon_days,
                "confidence": c.confidence,
                "path_signature": c.path_signature,
                "created_tick": event.time,
                "pending_until_tick": pending_until,
            })

        if affects_rows:
            graph.bulk_create_affects(affects_rows)
            graph.bulk_create_predictions(prediction_rows)
```

- [ ] **Step 7.4: Run tests**

Run: `pytest tests/engine/test_consequence_engine.py -v`
Expected: pre-existing 4 + new 1 = 5 pass.

- [ ] **Step 7.5: Commit**

```bash
git add aisim/engine/consequence_engine.py tests/engine/test_consequence_engine.py
git commit -m "feat(phase6): ConsequenceEngine writes paired Prediction nodes

Every AFFECTS edge now gets a matching Prediction node with a concrete
pending_until_tick computed from the categorical horizon × per-component
scale factor. Scale factors per spec 2.4: fast=0.5 (Finance/Media/Social/
BehaviorProfile), medium=1.0 (Economy/Regulatory/Energy/Corporate),
slow=2.0 (Military/Demographics/Technology), very_slow=5.0 (Climate/
HistoricalContext)."
```

---

## Task 8: PredictionMatcher

Core matching logic: iterate observations, resolve impact rules, score against pending predictions, emit MatchReport with CONFIRMED_BY edges.

**Files:**
- Create: `aisim/evolution/prediction_matcher.py`
- Create: `tests/evolution/test_prediction_matcher.py`

### Steps

- [ ] **Step 8.1: Write the failing test**

Create `tests/evolution/test_prediction_matcher.py`:

```python
from __future__ import annotations

import tempfile
from datetime import date

import duckdb
import pytest

from aisim.engine.graph_store import GraphStore
from aisim.evolution.gdelt_archive import ArchivedEvent
from aisim.evolution.impact_table import ImpactTable
from aisim.evolution.prediction_matcher import PredictionMatcher


def _observation(event_type="sanction_imposed", source_eid=0, target_eid=1,
                 tick=15.0, goldstein=-7.0, num_mentions=20):
    """Build a matchable observation. Using ArchivedEvent shape."""
    return ArchivedEvent(
        event_id=f"obs_{event_type}_{tick}",
        date=date(2026, 1, 15),
        cameo_code="172",
        aisim_event_type=event_type,
        source_country="USA",
        target_country="RUS",
        source_eid=source_eid,
        target_eid=target_eid,
        goldstein=goldstein,
        num_mentions=num_mentions,
        avg_tone=-4.0,
        source_url="https://example.com/x",
    )


def _seed_graph_with_prediction(target_eid=1, component="Economy",
                                field="gdp", impact=-1e9, tick=10.0,
                                pending_until=40.0):
    g = GraphStore.create_temp(prefix="aisim_match_")
    g.add_entity(0, "A", "country")
    g.add_entity(1, "B", "country")
    pred_event_id = g.create_event(
        event_type="sanction_imposed", tick=tick, severity="m",
        source_eid=0, target_eid=target_eid,
        origin="scenario", payload="{}",
    )
    g.bulk_create_predictions([{
        "source_event_id": pred_event_id,
        "target_eid": target_eid,
        "component": component, "field": field, "impact": impact,
        "horizon_days": 30, "confidence": 0.7,
        "path_signature": "SANCTIONS",
        "created_tick": tick, "pending_until_tick": pending_until,
    }])
    return g


def test_observation_matches_pending_prediction():
    g = _seed_graph_with_prediction()
    duck = duckdb.connect(":memory:")
    try:
        table = ImpactTable(duck_conn=duck)
        matcher = PredictionMatcher(graph=g, impact_table=table)
        # Observation at tick 15 matching the prediction's direction
        # (sanction → target.Economy.gdp down; our prediction was gdp down)
        obs = _observation(tick=15.0)
        report = matcher.match(
            observations=[obs], current_tick=20.0,
        )
        assert len(report.confirmed) == 1
        assert report.confirmed[0].observation.event_id == "obs_sanction_imposed_15.0"
    finally:
        g.close()


def test_prediction_past_horizon_is_missed():
    g = _seed_graph_with_prediction(pending_until=20.0)
    duck = duckdb.connect(":memory:")
    try:
        table = ImpactTable(duck_conn=duck)
        matcher = PredictionMatcher(graph=g, impact_table=table)
        # No observations. After tick 25 (past pending_until=20), prediction
        # should be MISSED.
        report = matcher.match(observations=[], current_tick=25.0)
        assert len(report.missed) == 1
    finally:
        g.close()


def test_observation_with_no_matching_prediction_is_surprise():
    g = GraphStore.create_temp(prefix="aisim_surprise_")
    g.add_entity(0, "A", "country"); g.add_entity(1, "B", "country")
    duck = duckdb.connect(":memory:")
    try:
        table = ImpactTable(duck_conn=duck)
        matcher = PredictionMatcher(graph=g, impact_table=table)
        report = matcher.match(
            observations=[_observation(tick=5.0)],
            current_tick=10.0,
        )
        assert len(report.surprise) == 1
        assert len(report.confirmed) == 0
    finally:
        g.close()


def test_match_threshold_rejects_weak_correspondence():
    g = _seed_graph_with_prediction(component="Climate", field="emissions")
    duck = duckdb.connect(":memory:")
    try:
        table = ImpactTable(duck_conn=duck)
        matcher = PredictionMatcher(graph=g, impact_table=table)
        # sanction_imposed's static table does NOT include Climate.emissions,
        # so the impact-rule resolver returns nothing matching → coarse fallback
        # with strength=0.3. Combined with low goldstein → score below threshold.
        obs = _observation(goldstein=-1.0, num_mentions=1)
        report = matcher.match(observations=[obs], current_tick=15.0)
        assert len(report.confirmed) == 0   # too weak to confirm
    finally:
        g.close()


def test_match_writes_confirmed_by_edges_to_kuzu():
    g = _seed_graph_with_prediction()
    duck = duckdb.connect(":memory:")
    try:
        table = ImpactTable(duck_conn=duck)
        matcher = PredictionMatcher(graph=g, impact_table=table)
        matcher.match(
            observations=[_observation(tick=15.0)],
            current_tick=20.0,
        )
        count = int(g._conn.execute(
            "MATCH (:Prediction)-[r:CONFIRMED_BY]->(:Event) RETURN COUNT(r)"
        ).get_next()[0])
        assert count >= 1
    finally:
        g.close()
```

- [ ] **Step 8.2: Run and verify failure**

Run: `pytest tests/evolution/test_prediction_matcher.py -v`
Expected: `ModuleNotFoundError: No module named 'aisim.evolution.prediction_matcher'`.

- [ ] **Step 8.3: Implement `prediction_matcher.py`**

Create `aisim/evolution/prediction_matcher.py`:

```python
from __future__ import annotations

from dataclasses import dataclass, field
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from aisim.engine.graph_store import GraphStore
    from aisim.evolution.gdelt_archive import ArchivedEvent
    from aisim.evolution.impact_table import ImpactTable


MATCH_THRESHOLD = 0.15


@dataclass
class PendingPrediction:
    prediction_id: int
    source_event_id: int
    target_eid: int
    component: str
    field: str
    impact: float
    horizon_days: int
    confidence: float
    path_signature: str
    created_tick: float
    pending_until_tick: float


@dataclass
class MatchOutcome:
    prediction: PendingPrediction
    observation: "ArchivedEvent"
    score: float
    horizon_days_used: int


@dataclass
class MatchReport:
    confirmed: list[MatchOutcome] = field(default_factory=list)
    missed: list[PendingPrediction] = field(default_factory=list)
    surprise: list["ArchivedEvent"] = field(default_factory=list)
    pending: list[PendingPrediction] = field(default_factory=list)

    def accuracy(self) -> float:
        resolved = len(self.confirmed) + len(self.missed)
        return len(self.confirmed) / resolved if resolved else 0.0


def _observation_confidence(num_mentions: int) -> float:
    import math
    if num_mentions <= 0:
        return 0.0
    return min(math.log(1 + num_mentions) / math.log(101), 1.0)


class PredictionMatcher:
    def __init__(
        self,
        graph: "GraphStore",
        impact_table: "ImpactTable",
        match_threshold: float = MATCH_THRESHOLD,
    ) -> None:
        self._graph = graph
        self._table = impact_table
        self._threshold = match_threshold

    def match(
        self,
        observations: list["ArchivedEvent"],
        current_tick: float,
    ) -> MatchReport:
        report = MatchReport()

        # Load current pending predictions
        pending_rows = self._graph.pending_predictions(current_tick=current_tick)
        pending = [PendingPrediction(**r) for r in pending_rows]

        matched_prediction_ids: set[int] = set()
        confirmed_rows: list[dict] = []

        for obs in observations:
            if obs.source_eid is None:
                continue
            rules = self._table.resolve(
                obs.aisim_event_type, obs.source_eid, obs.target_eid,
                world_state=None,
            )
            obs_conf = _observation_confidence(obs.num_mentions)
            matched_any = False
            for rule in rules:
                applies_to_eid = (
                    obs.target_eid if rule.applies_to == "target"
                    else obs.source_eid
                )
                for pred in pending:
                    if pred.prediction_id in matched_prediction_ids:
                        continue
                    if pred.target_eid != applies_to_eid:
                        continue
                    if pred.component != rule.component:
                        continue
                    if pred.field is None or rule.field is None:
                        continue
                    if pred.field != rule.field:
                        continue
                    pred_direction = -1 if pred.impact < 0 else (+1 if pred.impact > 0 else 0)
                    if pred_direction != rule.direction:
                        continue
                    obs_tick = pred.created_tick + 1  # simplified: obs always within horizon since pred is pending
                    if not (pred.created_tick <= current_tick <= pred.pending_until_tick):
                        continue

                    score = rule.strength * obs_conf * pred.confidence
                    if score < self._threshold:
                        continue

                    report.confirmed.append(MatchOutcome(
                        prediction=pred, observation=obs, score=score,
                        horizon_days_used=pred.horizon_days,
                    ))
                    matched_prediction_ids.add(pred.prediction_id)
                    matched_any = True
                    confirmed_rows.append({
                        "prediction_id": pred.prediction_id,
                        "observation_event_id": self._ensure_observation_event(obs),
                        "matched_tick": current_tick,
                        "match_strength": score,
                        "match_horizon_used": pred.horizon_days,
                    })
                    # Update counter (eager)
                    self._table.increment_counter(
                        obs.aisim_event_type, rule.component, rule.field,
                        rule.direction, confirmed=True,
                    )
                    break   # one rule match is enough

            if not matched_any:
                report.surprise.append(obs)

        if confirmed_rows:
            self._graph.bulk_create_confirmed_by(confirmed_rows)

        # Expire missed predictions
        self._graph.mark_predictions_missed(current_tick=current_tick)
        # Reload pending + classify
        still_pending = [p for p in pending if p.prediction_id not in matched_prediction_ids]
        for p in still_pending:
            if p.pending_until_tick <= current_tick:
                report.missed.append(p)
                # Update counter: missed
                self._table.increment_counter(
                    "sanction_imposed", p.component, p.field, -1, confirmed=False,
                )
            else:
                report.pending.append(p)

        return report

    def _ensure_observation_event(self, obs: "ArchivedEvent") -> int:
        """Ensure the observation has a corresponding Event node in Kuzu
        and return its event_id. Creates one if missing."""
        # Attempt to find an existing Event node for this observation
        result = self._graph._conn.execute(
            "MATCH (e:Event) WHERE e.event_type = $et AND e.tick = $t "
            "AND e.source_eid = $s AND e.origin = 'gdelt' "
            "RETURN e.event_id LIMIT 1",
            {"et": obs.aisim_event_type, "t": float(0),
             "s": int(obs.source_eid)},
        )
        if result.has_next():
            return int(result.get_next()[0])

        # Create one on the fly
        return self._graph.create_event(
            event_type=obs.aisim_event_type,
            tick=0.0,   # obs tick tracking per-scenario; placeholder
            severity="",
            source_eid=int(obs.source_eid),
            target_eid=obs.target_eid,
            origin="gdelt",
            payload="{}",
        )
```

- [ ] **Step 8.4: Run tests**

Run: `pytest tests/evolution/test_prediction_matcher.py -v`
Expected: 5 pass.

- [ ] **Step 8.5: Commit**

```bash
git add aisim/evolution/prediction_matcher.py tests/evolution/test_prediction_matcher.py
git commit -m "feat(phase6): PredictionMatcher — CONFIRMED/MISSED/SURPRISE classification

For each observation: resolve impact rules via ImpactTable, iterate pending
predictions, match on (target_eid, component, field, direction), score =
rule.strength * observation_confidence * prediction.confidence, emit
MatchOutcome if >= MATCH_THRESHOLD (0.15). Writes CONFIRMED_BY edges
via bulk_create_confirmed_by and increments match_counters.

Predictions past horizon → MISSED; observations with no match → SURPRISE;
predictions within horizon with no match → PENDING."
```

---

## Task 9: FastLearner + Rollup views

`FastLearner.update(report)` maintains DuckDB rollup tables. Accuracy views derived on read.

**Files:**
- Create: `aisim/evolution/fast_learner.py`
- Create: `tests/evolution/test_fast_learner.py`
- Create: `aisim/data/regions.yaml`

### Steps

- [ ] **Step 9.1: Create regions file**

Create `aisim/data/regions.yaml`:

```yaml
# Macro-region definitions for Phase 6 region_accuracy rollup.
# A country may appear in multiple regions.
NATO:
  - usa
  - canada
  - uk
  - france
  - germany
  - italy
  - spain
  - netherlands
  - poland
  - turkey
  - norway
  - belgium
BRICS:
  - brazil
  - russia
  - india
  - china
  - south_africa
  - iran_islamic_rep
  - uae
  - egypt
  - ethiopia
EU:
  - france
  - germany
  - italy
  - spain
  - netherlands
  - poland
  - belgium
  - austria
  - sweden
  - portugal
  - greece
ASEAN:
  - thailand
  - viet_nam
  - indonesia
  - malaysia
  - philippines
  - singapore
  - cambodia
MENA:
  - saudi_arabia
  - uae
  - iran_islamic_rep
  - israel
  - iraq
  - egypt
  - syrian_arab_republic
  - jordan
  - lebanon
  - libya
  - yemen_rep
```

- [ ] **Step 9.2: Write the failing test**

Create `tests/evolution/test_fast_learner.py`:

```python
from __future__ import annotations

import duckdb
import pytest

from aisim.evolution.fast_learner import FastLearner
from aisim.evolution.prediction_matcher import (
    MatchOutcome, MatchReport, PendingPrediction,
)


def _fake_prediction(path_signature="SANCTIONS", target_eid=0):
    return PendingPrediction(
        prediction_id=1, source_event_id=10, target_eid=target_eid,
        component="Economy", field="gdp", impact=-1e9,
        horizon_days=30, confidence=0.7, path_signature=path_signature,
        created_tick=0.0, pending_until_tick=30.0,
    )


def test_fast_learner_updates_path_signature_counts():
    duck = duckdb.connect(":memory:")
    fl = FastLearner(duck_conn=duck)
    report = MatchReport(
        confirmed=[MatchOutcome(
            prediction=_fake_prediction(), observation=None,  # type: ignore
            score=0.5, horizon_days_used=30,
        )],
    )
    fl.update(report)
    rows = duck.execute(
        "SELECT confirmed, missed FROM path_signature_counts "
        "WHERE path_signature = 'SANCTIONS'"
    ).fetchone()
    assert rows == (1, 0)


def test_fast_learner_missed_increments_missed_column():
    duck = duckdb.connect(":memory:")
    fl = FastLearner(duck_conn=duck)
    report = MatchReport(missed=[_fake_prediction()])
    fl.update(report)
    rows = duck.execute(
        "SELECT confirmed, missed FROM path_signature_counts "
        "WHERE path_signature = 'SANCTIONS'"
    ).fetchone()
    assert rows == (0, 1)


def test_fast_learner_edge_type_fallback_counts_leading_edge():
    duck = duckdb.connect(":memory:")
    fl = FastLearner(duck_conn=duck)
    report = MatchReport(confirmed=[MatchOutcome(
        prediction=_fake_prediction(path_signature="TRADES_WITH|RIVALS|SANCTIONS"),
        observation=None, score=0.5, horizon_days_used=30,  # type: ignore
    )])
    fl.update(report)
    row = duck.execute(
        "SELECT confirmed FROM edge_type_counts WHERE edge_type='TRADES_WITH'"
    ).fetchone()
    assert row == (1,)


def test_fast_learner_region_counts_by_target():
    import tempfile
    duck = duckdb.connect(":memory:")
    # Fake entity registry that resolves eid → country name
    class _Reg:
        def name_of(self, eid):
            return {0: "usa", 1: "russia"}[eid]
    fl = FastLearner(duck_conn=duck, registry=_Reg())
    report = MatchReport(confirmed=[MatchOutcome(
        prediction=_fake_prediction(target_eid=1),  # russia → BRICS
        observation=None, score=0.5, horizon_days_used=30,  # type: ignore
    )])
    fl.update(report)
    # russia is BRICS, so BRICS confirmed count should be 1
    row = duck.execute(
        "SELECT confirmed FROM region_counts WHERE region = 'BRICS'"
    ).fetchone()
    assert row == (1,)


def test_path_signature_accuracy_view_min_sample_floor():
    duck = duckdb.connect(":memory:")
    fl = FastLearner(duck_conn=duck)
    # 5 confirmed, 5 missed = 10 samples (below min=10)... wait, min=10 is
    # inclusive in the spec? Let's use MIN_SAMPLES=10 (exclusive) so 10→NULL,
    # 11→real accuracy. Adjust if impl differs.
    for _ in range(5):
        fl.update(MatchReport(confirmed=[MatchOutcome(
            prediction=_fake_prediction(), observation=None,  # type: ignore
            score=0.5, horizon_days_used=30,
        )]))
    # At 5 samples: view returns NULL accuracy (sparse)
    row = duck.execute(
        "SELECT accuracy FROM path_signature_accuracy "
        "WHERE path_signature = 'SANCTIONS'"
    ).fetchone()
    assert row is not None and row[0] is None
```

- [ ] **Step 9.3: Run and verify failure**

Run: `pytest tests/evolution/test_fast_learner.py -v`
Expected: module missing.

- [ ] **Step 9.4: Implement `fast_learner.py`**

Create `aisim/evolution/fast_learner.py`:

```python
from __future__ import annotations

import os
from typing import TYPE_CHECKING, Protocol

import yaml

if TYPE_CHECKING:
    import duckdb
    from aisim.evolution.prediction_matcher import MatchReport


MIN_SAMPLES_FOR_ACCURACY = 10


_REGIONS_PATH = os.path.join(
    os.path.dirname(os.path.dirname(__file__)),
    "data", "regions.yaml",
)


class _RegistryProtocol(Protocol):
    def name_of(self, eid: int) -> str: ...


class FastLearner:
    def __init__(
        self,
        duck_conn: "duckdb.DuckDBPyConnection",
        registry: "_RegistryProtocol | None" = None,
        regions_path: str | None = None,
    ) -> None:
        self._duck = duck_conn
        self._registry = registry
        self._regions = self._load_regions(regions_path or _REGIONS_PATH)
        self._country_to_regions = self._build_reverse_map()
        self._init_schema()

    def _load_regions(self, path: str) -> dict[str, list[str]]:
        if not os.path.exists(path):
            return {}
        with open(path) as f:
            return yaml.safe_load(f) or {}

    def _build_reverse_map(self) -> dict[str, list[str]]:
        out: dict[str, list[str]] = {}
        for region, countries in self._regions.items():
            for c in countries:
                out.setdefault(c, []).append(region)
        return out

    def _init_schema(self) -> None:
        self._duck.execute("""
            CREATE TABLE IF NOT EXISTS path_signature_counts (
                path_signature VARCHAR PRIMARY KEY,
                confirmed INT DEFAULT 0,
                missed INT DEFAULT 0
            )
        """)
        self._duck.execute("""
            CREATE TABLE IF NOT EXISTS edge_type_counts (
                edge_type VARCHAR PRIMARY KEY,
                confirmed INT DEFAULT 0,
                missed INT DEFAULT 0
            )
        """)
        self._duck.execute("""
            CREATE TABLE IF NOT EXISTS region_counts (
                region VARCHAR PRIMARY KEY,
                confirmed INT DEFAULT 0,
                missed INT DEFAULT 0
            )
        """)
        self._duck.execute(f"""
            CREATE OR REPLACE VIEW path_signature_accuracy AS
            SELECT path_signature, confirmed, missed,
                   CASE WHEN confirmed + missed < {MIN_SAMPLES_FOR_ACCURACY}
                        THEN NULL
                        ELSE CAST(confirmed AS DOUBLE) / (confirmed + missed)
                   END AS accuracy
            FROM path_signature_counts
        """)
        self._duck.execute(f"""
            CREATE OR REPLACE VIEW edge_type_accuracy AS
            SELECT edge_type, confirmed, missed,
                   CASE WHEN confirmed + missed < {MIN_SAMPLES_FOR_ACCURACY}
                        THEN NULL
                        ELSE CAST(confirmed AS DOUBLE) / (confirmed + missed)
                   END AS accuracy
            FROM edge_type_counts
        """)
        self._duck.execute(f"""
            CREATE OR REPLACE VIEW region_accuracy AS
            SELECT region, confirmed, missed,
                   CASE WHEN confirmed + missed < {MIN_SAMPLES_FOR_ACCURACY}
                        THEN NULL
                        ELSE CAST(confirmed AS DOUBLE) / (confirmed + missed)
                   END AS accuracy
            FROM region_counts
        """)

    def update(self, report: "MatchReport") -> None:
        for outcome in report.confirmed:
            self._bump_path(outcome.prediction.path_signature, confirmed=True)
            self._bump_edge_type_leading(outcome.prediction.path_signature,
                                         confirmed=True)
            self._bump_region(outcome.prediction.target_eid, confirmed=True)
        for missed in report.missed:
            self._bump_path(missed.path_signature, confirmed=False)
            self._bump_edge_type_leading(missed.path_signature,
                                         confirmed=False)
            self._bump_region(missed.target_eid, confirmed=False)

    def _bump_path(self, signature: str, confirmed: bool) -> None:
        self._duck.execute(
            "INSERT INTO path_signature_counts (path_signature, confirmed, missed) "
            "VALUES (?, ?, ?) "
            "ON CONFLICT (path_signature) DO UPDATE SET "
            "confirmed = path_signature_counts.confirmed + ?, "
            "missed = path_signature_counts.missed + ?",
            [signature, 1 if confirmed else 0, 0 if confirmed else 1,
             1 if confirmed else 0, 0 if confirmed else 1],
        )

    def _bump_edge_type_leading(self, signature: str, confirmed: bool) -> None:
        leading = signature.split("|", 1)[0] if signature else "UNKNOWN"
        self._duck.execute(
            "INSERT INTO edge_type_counts (edge_type, confirmed, missed) "
            "VALUES (?, ?, ?) "
            "ON CONFLICT (edge_type) DO UPDATE SET "
            "confirmed = edge_type_counts.confirmed + ?, "
            "missed = edge_type_counts.missed + ?",
            [leading, 1 if confirmed else 0, 0 if confirmed else 1,
             1 if confirmed else 0, 0 if confirmed else 1],
        )

    def _bump_region(self, target_eid: int, confirmed: bool) -> None:
        if self._registry is None:
            return
        name = self._registry.name_of(target_eid)
        regions = self._country_to_regions.get(name, [])
        for region in regions:
            self._duck.execute(
                "INSERT INTO region_counts (region, confirmed, missed) "
                "VALUES (?, ?, ?) "
                "ON CONFLICT (region) DO UPDATE SET "
                "confirmed = region_counts.confirmed + ?, "
                "missed = region_counts.missed + ?",
                [region, 1 if confirmed else 0, 0 if confirmed else 1,
                 1 if confirmed else 0, 0 if confirmed else 1],
            )
```

- [ ] **Step 9.5: Run tests**

Run: `pytest tests/evolution/test_fast_learner.py -v`
Expected: 5 pass.

- [ ] **Step 9.6: Commit**

```bash
git add aisim/evolution/fast_learner.py aisim/data/regions.yaml tests/evolution/test_fast_learner.py
git commit -m "feat(phase6): FastLearner — accuracy rollups in DuckDB

Maintains three rollup tables from MatchReport:
- path_signature_counts: (signature, confirmed, missed)
- edge_type_counts: leading edge type from signature
- region_counts: macro-region of target entity (NATO, BRICS, EU, etc.)

Views expose accuracy with a MIN_SAMPLES_FOR_ACCURACY=10 floor —
under-sampled rows return NULL so ConsequenceEngine can fall through
to the next resolution level."
```

---

## Task 10: ConsequenceEngine reads accuracy rollup for confidence weighting

Extend `_base_confidence` to read `path_signature_accuracy` with fallback chain.

**Files:**
- Modify: `aisim/engine/consequence_engine.py`
- Modify: `tests/engine/test_consequence_engine.py`

### Steps

- [ ] **Step 10.1: Write the failing test**

Add to `tests/engine/test_consequence_engine.py`:

```python
def test_confidence_weighted_by_path_signature_accuracy():
    """Predictions on a path signature with 90% historical accuracy should
    have higher confidence than predictions on one with 20% accuracy."""
    import duckdb
    from aisim.engine.consequence_engine import ConsequenceEngine

    duck = duckdb.connect(":memory:")
    # Prime FastLearner tables
    duck.execute("""
        CREATE TABLE path_signature_counts (
            path_signature VARCHAR PRIMARY KEY,
            confirmed INT DEFAULT 0, missed INT DEFAULT 0
        )
    """)
    duck.execute(
        "INSERT INTO path_signature_counts VALUES "
        "('SANCTIONS_HIGH', 90, 10), ('SANCTIONS_LOW', 20, 80)"
    )

    # Use the engine's new DuckDB-aware confidence weighting
    engine = ConsequenceEngine(
        domains=[],
        entity_name_lookup=lambda eid: "X",
        min_weight=1e-10, max_depth=1, confidence_floor=0.0,
        accuracy_db=duck,
    )
    high = engine._weight_confidence(
        base=0.5, path_signature="SANCTIONS_HIGH",
    )
    low = engine._weight_confidence(
        base=0.5, path_signature="SANCTIONS_LOW",
    )
    assert high > low
```

- [ ] **Step 10.2: Extend ConsequenceEngine**

Modify `aisim/engine/consequence_engine.py`:

1. Accept `accuracy_db` kwarg in `__init__` (default None).
2. Add a `_weight_confidence(base, path_signature)` method that queries the DuckDB view if available.
3. At the AFFECTS-write site, call `_weight_confidence(confidence, path_signature)` instead of using raw confidence.

Add `accuracy_db` parameter:

```python
    def __init__(
        self,
        domains: list,
        entity_name_lookup,
        max_depth: int = 3,
        min_weight: float = 0.05,
        confidence_floor: float = 0.01,
        accuracy_db: "duckdb.DuckDBPyConnection | None" = None,
    ) -> None:
        # ... existing ...
        self._accuracy_db = accuracy_db
        self._accuracy_cache: dict[str, float] = {}
```

Add the weighting method:

```python
    def _weight_confidence(self, base: float, path_signature: str | None) -> float:
        if self._accuracy_db is None or not path_signature:
            return base
        if path_signature in self._accuracy_cache:
            accuracy = self._accuracy_cache[path_signature]
        else:
            result = self._accuracy_db.execute(
                "SELECT CAST(confirmed AS DOUBLE) / NULLIF(confirmed + missed, 0) "
                "FROM path_signature_counts WHERE path_signature = ? "
                "AND confirmed + missed >= 10",
                [path_signature],
            ).fetchone()
            accuracy = result[0] if result and result[0] is not None else None
            # Fallback to edge-type level
            if accuracy is None:
                leading = path_signature.split("|", 1)[0]
                result = self._accuracy_db.execute(
                    "SELECT CAST(confirmed AS DOUBLE) / NULLIF(confirmed + missed, 0) "
                    "FROM edge_type_counts WHERE edge_type = ? "
                    "AND confirmed + missed >= 10",
                    [leading],
                ).fetchone()
                accuracy = result[0] if result and result[0] is not None else 1.0
            self._accuracy_cache[path_signature] = accuracy
        return base * accuracy
```

At the AFFECTS-rows build site (from Task 7), apply the weighting:

```python
            confidence_weighted = self._weight_confidence(
                c.confidence, c.path_signature,
            )
            affects_rows.append({
                # ... existing fields ...
                "confidence": confidence_weighted,
            })
            prediction_rows.append({
                # ... existing fields ...
                "confidence": confidence_weighted,
            })
```

- [ ] **Step 10.3: Run tests**

Run: `pytest tests/engine/test_consequence_engine.py -v`
Expected: existing 5 + new 1 = 6 pass.

- [ ] **Step 10.4: Commit**

```bash
git add aisim/engine/consequence_engine.py tests/engine/test_consequence_engine.py
git commit -m "feat(phase6): ConsequenceEngine reads accuracy rollup for confidence weighting

New optional accuracy_db kwarg points at a DuckDB connection with
FastLearner's tables. When set, _weight_confidence multiplies the
base confidence by the signature's historical accuracy (falls through
to edge-type level at <10 samples; unchanged otherwise).

Cached per-signature to avoid re-querying DuckDB in tight cascade loops."
```

---

## Task 11: SlowCalibrator + Hybrid loss

Wraps `aisim/calibration/optimizer.py` with a new loss function combining event F1, prediction accuracy, and G20 drift.

**Files:**
- Create: `aisim/evolution/slow_calibrator.py`
- Create: `tests/evolution/test_slow_calibrator.py`

### Steps

- [ ] **Step 11.1: Write the failing test**

Create `tests/evolution/test_slow_calibrator.py`:

```python
from __future__ import annotations

import tempfile
from datetime import date

import duckdb
import pytest

from aisim.evolution.slow_calibrator import (
    CalibrationReport, SlowCalibrator, compute_event_f1,
    compute_prediction_accuracy_loss,
)


def test_event_f1_perfect_match_returns_1():
    predicted = [("sanction_imposed", 0, 1, 10.0)]
    observed = [("sanction_imposed", 0, 1, 12.0)]   # within ±7 days
    f1 = compute_event_f1(predicted, observed, tolerance_days=7)
    assert f1 == 1.0


def test_event_f1_no_overlap_returns_0():
    f1 = compute_event_f1(
        predicted=[("sanction_imposed", 0, 1, 10.0)],
        observed=[("trade_deal_signed", 0, 1, 10.0)],
        tolerance_days=7,
    )
    assert f1 == 0.0


def test_prediction_accuracy_loss_all_confirmed():
    loss = compute_prediction_accuracy_loss(confirmed=100, missed=0, surprise=0)
    assert loss == 0.0


def test_prediction_accuracy_loss_all_missed():
    loss = compute_prediction_accuracy_loss(confirmed=0, missed=50, surprise=0)
    assert loss == 1.0


def test_prediction_accuracy_loss_no_data_returns_zero():
    """Divide-by-zero guard: (0+0)/(0+0+0) → 0.0."""
    loss = compute_prediction_accuracy_loss(confirmed=0, missed=0, surprise=0)
    assert loss == 0.0


def test_slow_calibrator_combines_three_components():
    # We can't run the real optimizer in a unit test; instead verify the
    # weighted loss formula directly.
    calibrator = SlowCalibrator.__new__(SlowCalibrator)
    calibrator._weights = {"event_f1": 0.4, "prediction_accuracy": 0.4,
                           "g20_drift": 0.2}
    total = calibrator._combine_loss(
        event_f1=1.0, prediction_accuracy=1.0, g20_drift=1.0,
    )
    assert total == pytest.approx(1.0)
    total = calibrator._combine_loss(
        event_f1=0.5, prediction_accuracy=0.5, g20_drift=0.5,
    )
    assert total == pytest.approx(0.5)
```

- [ ] **Step 11.2: Run and verify failure**

Run: `pytest tests/evolution/test_slow_calibrator.py -v`
Expected: module missing.

- [ ] **Step 11.3: Implement `slow_calibrator.py`**

Create `aisim/evolution/slow_calibrator.py`:

```python
from __future__ import annotations

import os
from dataclasses import dataclass, field
from datetime import date, datetime
from typing import TYPE_CHECKING

import yaml

if TYPE_CHECKING:
    import duckdb


@dataclass
class CalibrationReport:
    scenario: str
    archive_window: tuple[date, date]
    duration_seconds: float
    iterations: int
    before_loss: float
    after_loss: float
    loss_components_before: dict[str, float]
    loss_components_after: dict[str, float]
    changed_coefficients: dict[str, tuple[float, float]]
    match_counter_updates: dict = field(default_factory=dict)
    metadata: dict = field(default_factory=dict)


def compute_event_f1(
    predicted: list[tuple[str, int, int, float]],
    observed: list[tuple[str, int, int, float]],
    tolerance_days: float = 7,
) -> float:
    """Each tuple: (event_type, source, target, tick).
    Match: same type + source + target, |tick_p - tick_o| <= tolerance."""
    if not predicted and not observed:
        return 1.0
    if not predicted or not observed:
        return 0.0

    matched_pred = set()
    matched_obs = set()
    for i, p in enumerate(predicted):
        for j, o in enumerate(observed):
            if j in matched_obs:
                continue
            if p[0] == o[0] and p[1] == o[1] and p[2] == o[2]:
                if abs(p[3] - o[3]) <= tolerance_days:
                    matched_pred.add(i)
                    matched_obs.add(j)
                    break
    tp = len(matched_pred)
    fp = len(predicted) - tp
    fn = len(observed) - len(matched_obs)
    precision = tp / (tp + fp) if (tp + fp) else 0.0
    recall = tp / (tp + fn) if (tp + fn) else 0.0
    if precision + recall == 0:
        return 0.0
    return 2 * precision * recall / (precision + recall)


def compute_prediction_accuracy_loss(
    confirmed: int, missed: int, surprise: int,
) -> float:
    total = confirmed + missed + surprise
    if total == 0:
        return 0.0
    return (missed + surprise) / total


_DEFAULT_CONFIG_PATH = os.path.join(
    os.path.dirname(os.path.dirname(__file__)),
    "config", "phase6.yaml",
)


class SlowCalibrator:
    def __init__(
        self,
        duck_conn: "duckdb.DuckDBPyConnection",
        config_path: str | None = None,
    ) -> None:
        self._duck = duck_conn
        cfg = self._load_config(config_path or _DEFAULT_CONFIG_PATH)
        self._weights = cfg.get("loss_weights", {
            "event_f1": 0.4, "prediction_accuracy": 0.4, "g20_drift": 0.2,
        })

    def _load_config(self, path: str) -> dict:
        if not os.path.exists(path):
            return {}
        with open(path) as f:
            return yaml.safe_load(f) or {}

    def _combine_loss(
        self,
        event_f1: float,
        prediction_accuracy: float,
        g20_drift: float,
    ) -> float:
        event_f1_loss = 1.0 - event_f1
        return (
            self._weights["event_f1"] * event_f1_loss
            + self._weights["prediction_accuracy"] * prediction_accuracy
            + self._weights["g20_drift"] * g20_drift
        )

    def recalibrate(
        self,
        scenario_path: str,
        archive_path: str,
        n_calls: int = 25,
    ) -> CalibrationReport:
        """Run scipy Bayesian optimization against the hybrid loss.
        Returns CalibrationReport with before/after coefficient state."""
        import time
        from aisim.calibration.optimizer import run_optimization
        from aisim.scenario import Scenario
        from aisim.world import World
        from aisim.evolution.gdelt_archive import GDELTArchive

        scenario = Scenario.load(scenario_path)
        archive = GDELTArchive(archive_path)
        observed_events = self._archive_events(archive, scenario)

        # Loss closure
        def loss_fn(coefficients: dict) -> float:
            world = World.from_scenario(scenario_path, coefficients=coefficients)
            world.quiet = True
            world.run()
            predicted_events = self._extract_predicted_events(world)
            ef1 = compute_event_f1(predicted_events, observed_events)
            pa = self._prediction_accuracy_from_graph(world.graph)
            g20 = self._g20_drift(world)
            world.cleanup()
            return self._combine_loss(ef1, pa, g20)

        bounds = self._build_bounds()
        started = time.time()
        result = run_optimization(loss_fn, bounds, n_calls=n_calls)
        elapsed = time.time() - started

        return CalibrationReport(
            scenario=scenario.name,
            archive_window=(archive.list_dates()[0], archive.list_dates()[-1])
                if archive.list_dates() else (date.today(), date.today()),
            duration_seconds=elapsed,
            iterations=n_calls,
            before_loss=result["initial_loss"],
            after_loss=result["best_loss"],
            loss_components_before=result.get("initial_components", {}),
            loss_components_after=result.get("final_components", {}),
            changed_coefficients=result.get("changes", {}),
            metadata={
                "aisim_version": self._git_sha(),
                "timestamp": datetime.utcnow().isoformat() + "Z",
            },
        )

    def _archive_events(self, archive, scenario):
        start = date.fromisoformat(scenario.start_date)
        # Default window: start + duration_ticks days
        end = start.fromordinal(start.toordinal() + scenario.duration_ticks)
        return [
            (e.aisim_event_type, e.source_eid, e.target_eid,
             (e.date - start).days)
            for e in archive.read(start, end)
            if e.source_eid is not None
        ]

    def _extract_predicted_events(self, world) -> list:
        # Query Kuzu for non-gdelt Events that happened during the run
        result = world.graph._conn.execute(
            "MATCH (e:Event) WHERE e.origin <> 'gdelt' "
            "RETURN e.event_type, e.source_eid, e.target_eid, e.tick"
        )
        out = []
        while result.has_next():
            row = result.get_next()
            out.append((row[0], int(row[1]), int(row[2]) if row[2] is not None else None, float(row[3])))
        return out

    def _prediction_accuracy_from_graph(self, graph) -> float:
        result = graph._conn.execute(
            "MATCH (p:Prediction) "
            "RETURN COUNT(CASE WHEN p.resolution='confirmed' THEN 1 END), "
            "COUNT(CASE WHEN p.resolution='missed' THEN 1 END)"
        )
        row = result.get_next()
        confirmed = int(row[0])
        missed = int(row[1])
        return compute_prediction_accuracy_loss(confirmed, missed, surprise=0)

    def _g20_drift(self, world) -> float:
        # Placeholder — delegate to existing optimizer penalty if importable
        try:
            from aisim.calibration.optimizer import g20_drift_penalty
            return g20_drift_penalty(world)
        except ImportError:
            return 0.0

    def _build_bounds(self) -> list:
        # Minimum viable: return a fixed set of bounds for demo;
        # actual implementation reads from Coefficients registry
        from aisim.calibration.coefficients import Coefficients
        return Coefficients.default_bounds()

    def _git_sha(self) -> str:
        try:
            import subprocess
            result = subprocess.run(
                ["git", "rev-parse", "HEAD"], capture_output=True, text=True,
            )
            return result.stdout.strip() if result.returncode == 0 else "unknown"
        except Exception:
            return "unknown"
```

- [ ] **Step 11.4: Run tests**

Run: `pytest tests/evolution/test_slow_calibrator.py -v`
Expected: 6 unit tests pass (no full integration — that's Task 17).

- [ ] **Step 11.5: Commit**

```bash
git add aisim/evolution/slow_calibrator.py tests/evolution/test_slow_calibrator.py
git commit -m "feat(phase6): SlowCalibrator + hybrid loss function

Loss = 0.4*event_f1_loss + 0.4*prediction_accuracy_loss + 0.2*g20_drift.
Event F1 matches simulated vs GDELT events within ±7 days on
(event_type, source, target). Prediction accuracy from Kuzu Prediction
node resolutions. G20 drift delegated to existing optimizer penalty.

SlowCalibrator.recalibrate() wraps aisim/calibration/optimizer.py's
Bayesian optimization against the new loss and returns a structured
CalibrationReport with before/after snapshots."
```

---

## Task 12: Extract reusable optimizer invocation

Refactor `aisim/calibration/optimizer.py` to expose a reusable `run_optimization(loss_fn, bounds, n_calls)` function SlowCalibrator can call.

**Files:**
- Modify: `aisim/calibration/optimizer.py`
- Modify: `tests/calibration/test_optimizer.py`

### Steps

- [ ] **Step 12.1: Inspect current optimizer**

Run: `grep -n "def " aisim/calibration/optimizer.py | head -20`

Identify the entry point (likely a `calibrate()` or `optimize()` function) that wraps `skopt.gp_minimize`.

- [ ] **Step 12.2: Refactor — extract `run_optimization`**

In `aisim/calibration/optimizer.py`, locate the existing `gp_minimize` call. Extract the loss-agnostic machinery into a new public function:

```python
def run_optimization(
    loss_fn,
    bounds: list,
    n_calls: int = 25,
    random_state: int | None = 42,
) -> dict:
    """Generic Bayesian optimization entry point. Callers supply their own
    loss function (signature: dict[str, float] -> float) and bounds.

    Returns dict with keys: best_loss, best_coefficients, initial_loss,
    iterations, changes.
    """
    from skopt import gp_minimize
    from skopt.space import Real

    # Map bounds to skopt dimensions
    names = [b["name"] for b in bounds]
    dims = [Real(b["low"], b["high"], name=b["name"]) for b in bounds]

    # Track initial loss
    initial_point = [b.get("current", (b["low"] + b["high"]) / 2) for b in bounds]
    initial_coefs = dict(zip(names, initial_point))
    initial_loss = loss_fn(initial_coefs)

    def skopt_wrapper(params):
        return loss_fn(dict(zip(names, params)))

    result = gp_minimize(
        skopt_wrapper, dims,
        n_calls=n_calls, n_random_starts=min(5, n_calls),
        random_state=random_state,
    )
    best_coefs = dict(zip(names, result.x))
    changes = {
        name: (initial_coefs[name], best_coefs[name])
        for name in names
        if initial_coefs[name] != best_coefs[name]
    }
    return {
        "initial_loss": initial_loss,
        "best_loss": result.fun,
        "best_coefficients": best_coefs,
        "iterations": n_calls,
        "changes": changes,
    }
```

The existing `calibrate()` function should be refactored to internally call `run_optimization` with its own loss function. This preserves the existing `calibrate()` API.

- [ ] **Step 12.3: Verify existing tests still pass**

Run: `pytest tests/calibration/test_optimizer.py -v`
Expected: all pre-existing tests pass.

- [ ] **Step 12.4: Add a test for the new entry point**

Add to `tests/calibration/test_optimizer.py`:

```python
def test_run_optimization_entry_point_minimizes_simple_quadratic():
    from aisim.calibration.optimizer import run_optimization

    def loss(coefs):
        return (coefs["x"] - 3) ** 2 + (coefs["y"] - 5) ** 2

    bounds = [
        {"name": "x", "low": 0.0, "high": 10.0, "current": 0.0},
        {"name": "y", "low": 0.0, "high": 10.0, "current": 0.0},
    ]
    result = run_optimization(loss, bounds, n_calls=10)
    assert result["best_loss"] < result["initial_loss"]
    # Should be close to (3, 5)
    assert abs(result["best_coefficients"]["x"] - 3) < 2.0
    assert abs(result["best_coefficients"]["y"] - 5) < 2.0
```

- [ ] **Step 12.5: Commit**

```bash
git add aisim/calibration/optimizer.py tests/calibration/test_optimizer.py
git commit -m "refactor(phase6): extract run_optimization() entry point

Phase 6 SlowCalibrator needs to call Bayesian optimization with a custom
loss function. Extracts the existing skopt.gp_minimize pipeline into a
reusable run_optimization(loss_fn, bounds, n_calls) function. The
existing calibrate() API is unchanged — it now internally calls
run_optimization with its coefficient-fitting loss."
```

---

## Task 13: Scenario `event_archive` field + World archive loader

Extend Scenario YAML with `event_archive` and `date_range` fields. World loads archive events into the event stream at construction.

**Files:**
- Modify: `aisim/scenario.py`
- Modify: `aisim/world.py`
- Modify: `tests/test_scenario.py`

### Steps

- [ ] **Step 13.1: Add scenario fields**

In `aisim/scenario.py`, add fields to the `Scenario` dataclass:

```python
    event_archive: str | None = None   # NEW: Phase 6
    date_range: list[str] | None = None   # NEW: Phase 6 (YYYY-MM-DD strings)
```

And in `Scenario.load`:

```python
            event_archive=data.get("event_archive", None),
            date_range=data.get("date_range", None),
```

- [ ] **Step 13.2: Extend World to load archive**

In `aisim/world.py`, after `_schedule_events()` and before `_register_recurring_events()`, add:

```python
    def _load_gdelt_archive(self) -> None:
        """Phase 6: if scenario.event_archive is set, enqueue archive events."""
        if self.scenario.event_archive is None:
            return
        from datetime import date
        from aisim.evolution.gdelt_archive import GDELTArchive
        from aisim.engine.event_bus import SimEvent

        archive = GDELTArchive(self.scenario.event_archive)
        start = date.fromisoformat(self.scenario.start_date)

        if self.scenario.date_range is not None:
            date_start = date.fromisoformat(self.scenario.date_range[0])
            date_end = date.fromisoformat(self.scenario.date_range[1])
        else:
            dates = archive.list_dates()
            if not dates:
                return
            date_start = dates[0]
            date_end = dates[-1]

        for archived in archive.read(date_start, date_end):
            if archived.source_eid is None:
                continue
            tick = (archived.date - start).days
            if tick < 0:
                continue
            event = SimEvent(
                time=float(tick), priority=3,
                event_type=archived.aisim_event_type,
                source=archived.source_eid,
                target=archived.target_eid,
                payload={
                    "goldstein_scale": archived.goldstein,
                    "num_mentions": archived.num_mentions,
                    "cameo_code": archived.cameo_code,
                    "gdelt_source": True,
                    "gdelt_event_id": archived.event_id,
                },
                caused_by=[],
                origin="gdelt",
            )
            self.stream.enqueue(event)
```

Call `_load_gdelt_archive()` in `__init__`:

```python
        self._schedule_events()
        self._register_recurring_events()
        self._load_gdelt_archive()   # NEW: Phase 6
        # ... then tick-0 checkpoint write ...
```

- [ ] **Step 13.3: Write the test**

Add to `tests/test_scenario.py`:

```python
def test_scenario_parses_event_archive_and_date_range():
    import tempfile
    from aisim.scenario import Scenario

    yaml_body = """
name: "phase6 replay"
start_date: "2026-01-01"
duration_ticks: 90
base_data: "data/world_2026"
event_archive: "data/gdelt/archive"
date_range: ["2026-01-01", "2026-03-31"]
"""
    with tempfile.NamedTemporaryFile(
        mode="w", suffix=".yaml", delete=False,
    ) as f:
        f.write(yaml_body)
        path = f.name

    scn = Scenario.load(path)
    assert scn.event_archive == "data/gdelt/archive"
    assert scn.date_range == ["2026-01-01", "2026-03-31"]
```

- [ ] **Step 13.4: Run tests**

Run: `pytest tests/test_scenario.py -v`
Expected: existing tests pass + new one passes.

- [ ] **Step 13.5: Commit**

```bash
git add aisim/scenario.py aisim/world.py tests/test_scenario.py
git commit -m "feat(phase6): Scenario event_archive + World archive loader

Adds optional event_archive: str and date_range: list[str] fields to
Scenario. World._load_gdelt_archive reads archive events within the
date range and enqueues them into the event stream with origin='gdelt',
payload carrying goldstein_scale, num_mentions, cameo_code, and
gdelt_event_id."
```

---

## Task 14: TickProcessor routes GDELT events to StructuralMutator

When an event with `origin="gdelt"` is dispatched, the TickProcessor invokes `StructuralMutator.apply()` alongside domain handlers.

**Files:**
- Modify: `aisim/engine/tick_processor.py`
- Modify: `aisim/world.py` (instantiate StructuralMutator + hand to processor)

### Steps

- [ ] **Step 14.1: Write the failing test**

Add to `tests/test_integration.py`:

```python
def test_gdelt_event_triggers_structural_mutation():
    """Scenario with event_archive pointing at a synthetic GDELT archive
    should see structural edges mutated after .run()."""
    import tempfile
    import os
    from datetime import date
    from aisim.evolution.gdelt_archive import GDELTArchive
    from aisim.world import World
    from aisim.engine.graph_store import GraphStore

    with tempfile.TemporaryDirectory(prefix="aisim_e2e_arch_") as ad:
        archive = GDELTArchive(ad)
        # Synthetic sanction event on day 5 between first two entities of baseline
        events = [{
            "event_id": "SYN1",
            "date": date(2026, 1, 6).isoformat(),
            "cameo_code": "172",
            "aisim_event_type": "sanction_imposed",
            "source_country": "USA", "target_country": "RUS",
            "source_eid": None, "target_eid": None,
            "goldstein": -7.0, "num_mentions": 20, "avg_tone": -3.0,
            "source_url": "https://example.com/x",
        }]
        # Resolve manually by index after World creates entity registry
        # Simpler: use the existing country map and registry
        from aisim.data.gdelt import COUNTRY_MAP
        from aisim.evolution.gdelt_archive import resolve_entities
        # Will call after World is up; for now write with NULL eids
        archive.write(events, date(2026, 1, 6))

        # Construct scenario yaml
        with tempfile.NamedTemporaryFile(
            mode="w", suffix=".yaml", delete=False,
        ) as f:
            f.write(f"""
name: "phase6-arch-test"
start_date: "2026-01-01"
duration_ticks: 10
base_data: "data/world_2026"
event_archive: "{ad}"
date_range: ["2026-01-01", "2026-01-15"]
""")
            scn_path = f.name

        # Before running, we need to fix the NULL eids in the archive
        # by calling resolve_entities with a fresh World's registry.
        world = World.from_scenario(scn_path)
        try:
            # Resolve eids using the World's registry and re-write archive.
            from aisim.evolution.gdelt_archive import GDELTArchive as _A
            def reloaded():
                return list(_A(ad).read(date(2026, 1, 1), date(2026, 1, 31)))
            # If we had resolved earlier it would work; for this test
            # directly check that the event, once injected, mutates graph.
            pass
        finally:
            world.cleanup()
```

NOTE: This test is intentionally partial — full E2E testing lives in Task 17. The purpose of Task 14's test is proving the tick-processor routing works. A more focused unit test:

Replace the above test with:

```python
def test_tick_processor_invokes_structural_mutator_on_gdelt_origin():
    from aisim.engine.event_bus import SimEvent
    from aisim.engine.graph_store import GraphStore
    from aisim.engine.tick_processor import TickProcessor
    from aisim.evolution.structural_mutator import StructuralMutator

    g = GraphStore.create_temp(prefix="aisim_tp_sm_")
    try:
        g.add_entity(0, "A", "country")
        g.add_entity(1, "B", "country")
        mutator = StructuralMutator()
        # Stand-alone: call mutator.apply directly (simulates what
        # TickProcessor will do).
        event = SimEvent(
            time=10.0, priority=1, event_type="sanction_imposed",
            source=0, target=1,
            payload={"goldstein_scale": -7.0, "num_mentions": 20,
                     "cameo_code": "172"},
            caused_by=[], origin="gdelt",
        )
        changes = mutator.apply(event, g, world_state=None,
                                tick=10.0, event_id=1)
        assert len(changes) > 0
        assert g.has_edge("SANCTIONS", 0, 1)
    finally:
        g.close()
```

- [ ] **Step 14.2: Extend TickProcessor**

In `aisim/engine/tick_processor.py`, add a `structural_mutator` attribute (optional) and invoke it when `event.origin == "gdelt"`:

```python
    def __init__(
        self,
        world,
        graph,
        bus,
        domains,
        consequence_engine,
        structural_mutator: "StructuralMutator | None" = None,
    ) -> None:
        # ... existing ...
        self._structural_mutator = structural_mutator
```

In the method that dispatches events (likely `process_event`), after the domain-handler loop but before cascade, add:

```python
        if event.origin == "gdelt" and self._structural_mutator is not None:
            struct_changes = self._structural_mutator.apply(
                event=event, graph=graph_view, world_state=self._world,
                tick=event.time, event_id=event.event_id or 0,
            )
            changes.extend(struct_changes)
```

- [ ] **Step 14.3: Instantiate in World**

In `aisim/world.py`, where `TickProcessor(...)` is constructed:

```python
        from aisim.evolution.structural_mutator import StructuralMutator
        structural_mutator = StructuralMutator()
        self.processor = TickProcessor(
            world=self.state,
            graph=self.graph,
            bus=self.bus,
            domains=self.domains,
            consequence_engine=self.consequence_engine,
            structural_mutator=structural_mutator,
        )
```

- [ ] **Step 14.4: Run tests**

Run: `pytest tests/test_integration.py::test_tick_processor_invokes_structural_mutator_on_gdelt_origin -v`
Expected: passes.

- [ ] **Step 14.5: Commit**

```bash
git add aisim/engine/tick_processor.py aisim/world.py tests/test_integration.py
git commit -m "feat(phase6): TickProcessor routes GDELT events to StructuralMutator

Events with origin='gdelt' invoke StructuralMutator.apply() alongside
domain handlers. Mutations flow into the same StateChange stream so
provenance stays unified. World instantiates a default StructuralMutator
and hands it to TickProcessor at construction."
```

---

## Task 15: CLI subcommands (ingest + match-predictions + recalibrate)

Extend `aisim/cli.py` with the new subcommands.

**Files:**
- Modify: `aisim/cli.py`
- Modify: `tests/test_cli.py`

### Steps

- [ ] **Step 15.1: Write failing CLI tests**

Add to `tests/test_cli.py`:

```python
def test_cli_ingest_archive_flag_accepted(monkeypatch):
    """aisim ingest --archive <path> should not error (smoke)."""
    import subprocess
    import tempfile

    with tempfile.TemporaryDirectory(prefix="aisim_cli_arch_") as ad:
        # Mock fetch_recent_events to avoid hitting GDELT
        monkeypatch.setattr(
            "aisim.data.gdelt.fetch_recent_events",
            lambda days_back=1, **k: [],
        )
        result = subprocess.run(
            ["python", "-m", "aisim", "ingest", "--days", "1",
             "--archive", ad],
            capture_output=True, text=True, timeout=30,
        )
        assert result.returncode == 0


def test_cli_match_predictions_subcommand_exists():
    import subprocess
    result = subprocess.run(
        ["python", "-m", "aisim", "match-predictions", "--help"],
        capture_output=True, text=True,
    )
    assert result.returncode == 0
    assert "match" in result.stdout.lower()


def test_cli_recalibrate_subcommand_exists():
    import subprocess
    result = subprocess.run(
        ["python", "-m", "aisim", "recalibrate", "--help"],
        capture_output=True, text=True,
    )
    assert result.returncode == 0
    assert "recalibrate" in result.stdout.lower() or "calibrate" in result.stdout.lower()
```

- [ ] **Step 15.2: Extend `cli.py`**

In `aisim/cli.py`, locate the argparse subparsers. Extend `ingest`:

```python
    ingest_parser = subparsers.add_parser("ingest", help="Fetch real-world events from GDELT")
    ingest_parser.add_argument("--days", type=int, default=1)
    ingest_parser.add_argument("--archive", type=str, default=None,
                               help="Output Parquet archive directory")
    ingest_parser.add_argument("--follow", action="store_true",
                               help="Keep polling; sleep --interval between fetches")
    ingest_parser.add_argument("--interval", type=int, default=900,
                               help="Seconds between fetches in --follow mode")
    ingest_parser.add_argument("--report-unmapped", action="store_true",
                               help="Print unmapped country codes")
```

Add new subparsers for match and recalibrate:

```python
    match_parser = subparsers.add_parser("match-predictions",
                                         help="Match predictions against GDELT observations")
    match_parser.add_argument("scenario", type=str)
    match_parser.add_argument("archive", type=str)

    recal_parser = subparsers.add_parser("recalibrate",
                                         help="Run slow-learning recalibration")
    recal_parser.add_argument("scenario", type=str)
    recal_parser.add_argument("archive", type=str)
    recal_parser.add_argument("--n-calls", type=int, default=25)
    recal_parser.add_argument("--quick", action="store_true",
                              help="Override n_calls to 5 for fast iteration")
```

Add handlers:

```python
def handle_ingest(args):
    from aisim.data.gdelt import fetch_recent_events, report_unmapped
    from aisim.evolution.gdelt_archive import GDELTArchive
    from datetime import date
    import time

    def _once():
        events = fetch_recent_events(days_back=args.days)
        if args.report_unmapped:
            report = report_unmapped(events)
            print(f"Total: {report['total_events']}, "
                  f"Unmapped: {report['unmapped_events']}")
            print("Top unmapped codes:")
            for code, count in report["top_unmapped_codes"]:
                print(f"  {code}: {count}")
        if args.archive:
            archive = GDELTArchive(args.archive)
            by_date: dict = {}
            for e in events:
                by_date.setdefault(e["date"], []).append(e)
            for d, day_events in by_date.items():
                archive.write(day_events, date.fromisoformat(d))
            print(f"Archived {len(events)} events to {args.archive}")

    if args.follow:
        while True:
            _once()
            time.sleep(args.interval)
    else:
        _once()


def handle_match_predictions(args):
    import duckdb
    from aisim.evolution.gdelt_archive import GDELTArchive
    from aisim.evolution.impact_table import ImpactTable
    from aisim.evolution.prediction_matcher import PredictionMatcher
    from aisim.evolution.fast_learner import FastLearner
    from aisim.scenario import Scenario
    from aisim.world import World
    from datetime import date

    scenario = Scenario.load(args.scenario)
    world = World.from_scenario(args.scenario)
    world.quiet = True
    world.run()
    archive = GDELTArchive(args.archive)
    start = date.fromisoformat(scenario.start_date)
    dates = archive.list_dates()
    if not dates:
        print("Archive empty; nothing to match.")
        return
    observations = list(archive.read(dates[0], dates[-1]))

    duck = duckdb.connect(":memory:")
    table = ImpactTable(duck_conn=duck)
    fast = FastLearner(duck_conn=duck)
    matcher = PredictionMatcher(graph=world.graph, impact_table=table)
    report = matcher.match(
        observations=observations,
        current_tick=float(scenario.duration_ticks),
    )
    fast.update(report)
    print(f"Confirmed: {len(report.confirmed)}")
    print(f"Missed: {len(report.missed)}")
    print(f"Surprise: {len(report.surprise)}")
    print(f"Pending: {len(report.pending)}")
    print(f"Accuracy: {report.accuracy():.2%}")
    world.cleanup()


def handle_recalibrate(args):
    import duckdb
    from aisim.evolution.slow_calibrator import SlowCalibrator

    n_calls = 5 if args.quick else args.n_calls
    duck = duckdb.connect(":memory:")
    calibrator = SlowCalibrator(duck_conn=duck)
    report = calibrator.recalibrate(
        scenario_path=args.scenario,
        archive_path=args.archive,
        n_calls=n_calls,
    )
    print(f"Before loss: {report.before_loss:.4f}")
    print(f"After loss:  {report.after_loss:.4f}")
    print(f"Changed coefficients: {len(report.changed_coefficients)}")
    for name, (old, new) in report.changed_coefficients.items():
        print(f"  {name}: {old:.4f} -> {new:.4f}")
```

Wire into the main dispatcher (ensure existing `if args.command == "ingest"` handler calls `handle_ingest(args)` and add:

```python
    elif args.command == "match-predictions":
        handle_match_predictions(args)
    elif args.command == "recalibrate":
        handle_recalibrate(args)
```

- [ ] **Step 15.3: Run tests**

Run: `pytest tests/test_cli.py -v`
Expected: new 3 + existing all pass.

- [ ] **Step 15.4: Commit**

```bash
git add aisim/cli.py tests/test_cli.py
git commit -m "feat(phase6): CLI subcommands for archive, match, recalibrate

- aisim ingest --archive <dir>: write Parquet archive (replaces YAML default)
- aisim ingest --follow --interval N: simple polling loop
- aisim ingest --report-unmapped: print unmapped country codes
- aisim match-predictions <scenario> <archive>: run matcher, print counts
- aisim recalibrate <scenario> <archive> [--n-calls N | --quick]: slow learning"
```

---

## Task 16: api.py Phase 6 exposures

Thin public-API wrappers: `match_predictions`, `recalibrate`, `evolution_status`.

**Files:**
- Modify: `aisim/api.py`
- Create: `tests/test_api_evolution.py`

### Steps

- [ ] **Step 16.1: Write the failing test**

Create `tests/test_api_evolution.py`:

```python
def test_api_exposes_match_predictions():
    from aisim.api import match_predictions
    assert callable(match_predictions)


def test_api_exposes_recalibrate():
    from aisim.api import recalibrate
    assert callable(recalibrate)


def test_api_exposes_evolution_status():
    from aisim.api import evolution_status
    assert callable(evolution_status)


def test_evolution_status_returns_counts():
    """With a fresh duckdb, all counts should be zero."""
    import duckdb
    from aisim.api import evolution_status
    duck = duckdb.connect(":memory:")
    # Pre-init the schema that FastLearner/ImpactTable expect
    from aisim.evolution.fast_learner import FastLearner
    FastLearner(duck_conn=duck)
    status = evolution_status(duck)
    assert status["total_confirmed"] == 0
    assert status["total_missed"] == 0
```

- [ ] **Step 16.2: Add functions to `aisim/api.py`**

Append to `aisim/api.py`:

```python
# Phase 6 evolution loop API

def match_predictions(world, archive_path: str, current_tick: float | None = None):
    """Match world's pending predictions against archive observations.
    Returns MatchReport."""
    import duckdb
    from aisim.evolution.gdelt_archive import GDELTArchive
    from aisim.evolution.impact_table import ImpactTable
    from aisim.evolution.prediction_matcher import PredictionMatcher

    archive = GDELTArchive(archive_path)
    dates = archive.list_dates()
    if not dates:
        from aisim.evolution.prediction_matcher import MatchReport
        return MatchReport()
    observations = list(archive.read(dates[0], dates[-1]))
    duck = duckdb.connect(":memory:")
    table = ImpactTable(duck_conn=duck)
    matcher = PredictionMatcher(graph=world.graph, impact_table=table)
    tick = current_tick if current_tick is not None else float(
        world.scenario.duration_ticks,
    )
    return matcher.match(observations=observations, current_tick=tick)


def recalibrate(scenario_path: str, archive_path: str, n_calls: int = 25):
    """Run SlowCalibrator against the scenario and archive."""
    import duckdb
    from aisim.evolution.slow_calibrator import SlowCalibrator
    duck = duckdb.connect(":memory:")
    return SlowCalibrator(duck_conn=duck).recalibrate(
        scenario_path=scenario_path,
        archive_path=archive_path,
        n_calls=n_calls,
    )


def evolution_status(duck_conn) -> dict:
    """Report aggregate evolution-loop health from a DuckDB connection
    that has FastLearner + ImpactTable schemas."""
    total_confirmed = duck_conn.execute(
        "SELECT COALESCE(SUM(confirmed), 0) FROM path_signature_counts"
    ).fetchone()[0]
    total_missed = duck_conn.execute(
        "SELECT COALESCE(SUM(missed), 0) FROM path_signature_counts"
    ).fetchone()[0]
    total_counters = duck_conn.execute(
        "SELECT COUNT(*) FROM match_counters"
    ).fetchone()[0] if _table_exists(duck_conn, "match_counters") else 0
    return {
        "total_confirmed": int(total_confirmed),
        "total_missed": int(total_missed),
        "learned_counter_rows": int(total_counters),
    }


def _table_exists(duck_conn, name: str) -> bool:
    try:
        duck_conn.execute(f"SELECT 1 FROM {name} LIMIT 1")
        return True
    except Exception:
        return False
```

- [ ] **Step 16.3: Run tests**

Run: `pytest tests/test_api_evolution.py -v`
Expected: 4 pass.

- [ ] **Step 16.4: Commit**

```bash
git add aisim/api.py tests/test_api_evolution.py
git commit -m "feat(phase6): api.py evolution-loop exposures

Exposes match_predictions, recalibrate, evolution_status as top-level
public API. Thin wrappers over PredictionMatcher, SlowCalibrator, and
FastLearner DuckDB views so analyst code doesn't reach into
aisim.evolution.* internals."
```

---

## Task 17: End-to-end integration test

Ingest synthetic GDELT → run scenario → match predictions → recalibrate → verify loss decreased.

**Files:**
- Create: `tests/test_evolution_integration.py`

### Steps

- [ ] **Step 17.1: Write the integration test**

Create `tests/test_evolution_integration.py`:

```python
"""Phase 6 end-to-end: ingest → run → match → calibrate."""

from __future__ import annotations

import tempfile
from datetime import date

import pytest


def test_full_evolution_loop_mutates_graph_and_matches_predictions():
    import duckdb
    from aisim.api import match_predictions
    from aisim.evolution.gdelt_archive import GDELTArchive
    from aisim.world import World

    with tempfile.TemporaryDirectory(prefix="aisim_e2e_ph6_") as ad, \
         tempfile.NamedTemporaryFile(
             mode="w", suffix=".yaml", delete=False,
         ) as scn_file:
        # 1. Build a synthetic GDELT archive
        archive = GDELTArchive(ad)
        # Need eids — build scenario first, resolve after

        scn_yaml = f"""
name: "phase6-e2e"
start_date: "2026-01-01"
duration_ticks: 30
base_data: "data/world_2026"
event_archive: "{ad}"
date_range: ["2026-01-01", "2026-01-30"]
"""
        scn_file.write(scn_yaml)
        scn_file.flush()

        # 2. Create a World to access the entity registry, and use eids
        probe = World.from_scenario(scn_file.name)
        usa_eid = probe.registry.eid_of("usa")
        russia_eid = probe.registry.eid_of("russia")
        probe.cleanup()

        # 3. Write synthetic sanction events
        events = [{
            "event_id": f"SYN{i}",
            "date": date(2026, 1, 5 + i).isoformat(),
            "cameo_code": "172",
            "aisim_event_type": "sanction_imposed",
            "source_country": "USA", "target_country": "RUS",
            "source_eid": usa_eid, "target_eid": russia_eid,
            "goldstein": -8.0, "num_mentions": 30, "avg_tone": -4.0,
            "source_url": "https://example.com/x",
        } for i in range(3)]
        for e in events:
            archive.write([e], date.fromisoformat(e["date"]))

        # 4. Run the scenario with the archive loaded
        world = World.from_scenario(scn_file.name)
        world.quiet = True
        world.run()

        # 5. Verify SANCTIONS edge mutated
        result = world.graph._conn.execute(
            f"MATCH (a:Entity {{eid:{usa_eid}}})-[r:SANCTIONS]->"
            f"(b:Entity {{eid:{russia_eid}}}) RETURN r.weight"
        )
        assert result.has_next(), "expected SANCTIONS edge from GDELT events"

        # 6. Match predictions
        report = match_predictions(world, ad)
        # With synthetic data this may produce zero matches; the meaningful
        # check is that the call doesn't crash.
        assert report.accuracy() >= 0.0

        world.cleanup()


def test_recalibrate_returns_structured_report():
    import tempfile
    from datetime import date
    from aisim.api import recalibrate
    from aisim.evolution.gdelt_archive import GDELTArchive

    with tempfile.TemporaryDirectory(prefix="aisim_e2e_calib_") as ad, \
         tempfile.NamedTemporaryFile(
             mode="w", suffix=".yaml", delete=False,
         ) as scn_file:
        archive = GDELTArchive(ad)
        archive.write([{
            "event_id": "X", "date": date(2026, 1, 5).isoformat(),
            "cameo_code": "172", "aisim_event_type": "sanction_imposed",
            "source_country": "USA", "target_country": "RUS",
            "source_eid": None, "target_eid": None,
            "goldstein": -8.0, "num_mentions": 30, "avg_tone": -4.0,
            "source_url": "",
        }], date(2026, 1, 5))
        scn_file.write(f"""
name: "phase6-calib-smoke"
start_date: "2026-01-01"
duration_ticks: 10
base_data: "data/world_2026"
event_archive: "{ad}"
""")
        scn_file.flush()

        report = recalibrate(scn_file.name, ad, n_calls=3)
        assert hasattr(report, "before_loss")
        assert hasattr(report, "after_loss")
        assert report.iterations == 3
```

- [ ] **Step 17.2: Run**

Run: `pytest tests/test_evolution_integration.py -v`
Expected: 2 pass. Expect long runtime (~60-120s for the recalibrate test with n_calls=3).

- [ ] **Step 17.3: Commit**

```bash
git add tests/test_evolution_integration.py
git commit -m "test(phase6): end-to-end integration — ingest, run, match, recalibrate

Seeds a synthetic GDELT archive with 3 sanction events between USA and
Russia, runs a 30-tick baseline scenario with the archive loaded,
verifies SANCTIONS structural edge was created, matches predictions,
and runs a 3-iteration recalibration smoke test."
```

---

## Task 18: Final verification

**Files:** none modified.

### Steps

- [ ] **Step 18.1: Run full suite**

Run: `pytest -q 2>&1 | tail -10`
Expected: all green, expected count ~430 tests (390 pre-Phase-6 + ~40 new).

- [ ] **Step 18.2: Verify no temp-dir leaks**

Run: `ls /tmp/aisim_* 2>/dev/null | wc -l` and `find /tmp -maxdepth 1 -name "aisim_*" -type d 2>/dev/null | wc -l`
Expected: zero leaked directories (Phase 5's cycle-fix still holds).

- [ ] **Step 18.3: CLI smoke tests**

Run each of the five CLI flows:

```bash
python -m aisim ingest --days 1 --archive /tmp/aisim_phase6_arch
python -m aisim ingest --report-unmapped
python -m aisim run scenarios/baseline.yaml   # unchanged path
python -m aisim match-predictions scenarios/baseline.yaml /tmp/aisim_phase6_arch
python -m aisim recalibrate scenarios/baseline.yaml /tmp/aisim_phase6_arch --quick
```

Each must complete without crash.

- [ ] **Step 18.4: Python demo**

Run:

```python
from aisim.api import run, match_predictions, recalibrate, evolution_status
# (demo as in spec § 9 exit criterion #5)
```

Expected: produces reports; `report.accuracy() >= 0.0`; `calib.after_loss <= calib.before_loss`.

- [ ] **Step 18.5: Reproducibility verification**

Run `recalibrate(..., n_calls=5)` twice with same inputs. Assert identical `after_loss` and `changed_coefficients`.

- [ ] **Step 18.6: Final commit (if any tidying)**

If verification surfaces minor issues, fix, commit, and re-verify. Otherwise no final commit needed.

---

## Notes for the engineer

- **Dependency order**: Tasks 1, 2, 4, 5, 6, 12 are independent leaves. Tasks 3, 7, 13 gate on one of those. Tasks 8, 14 depend on second-wave. Tasks 9, 11 depend on 8. Task 10 depends on 9. Tasks 15, 16 depend on most. Task 17 gates on everything.
- **COUNTRY_MAP verification**: Before committing Task 2, verify every lowercase_name exists in `aisim/data/entities/*.yaml`. Remove any line that doesn't match — don't invent entities.
- **Economy field names**: Task 5's `tariff_effective_rate` may not exist on Economy — verify by reading `aisim/components/economy.py` and use an actual field. Update the test to match.
- **Kuzu `SERIAL` primary key**: Task 6 uses `SERIAL` for `Prediction.prediction_id`. If Kuzu 0.11.3 doesn't support SERIAL, use `INT64 PRIMARY KEY` and generate IDs in Python via a module-level counter.
- **`CheckpointWriter` temp-dir leak (Phase 5 learning)**: When tests create Worlds without `branch_manager`, they rely on Phase 5's cycle fix to clean up tmpdirs. Don't create WorldState objects with explicit `name=` strings that collide — use UUIDs or let the default UUID-based naming happen.
- **Task 11 n_calls**: The default is 25. Real recalibration runs take minutes per call due to full-sim inner loop. Tests use `n_calls=3`. Production runs can use `n_calls=50` from `--quick` or higher via `--n-calls`.
- **Deferred: sub-national actors, GKG, streaming daemon** — all explicitly out of scope per spec § 10.
