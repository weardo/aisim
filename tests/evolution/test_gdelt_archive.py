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
