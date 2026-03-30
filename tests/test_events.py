import os
import tempfile
from typing import Any

import yaml

from aisim.data.events import load_event_timeline, validate_event_names


def _make_event_dir(structure: dict[str, Any]) -> str:
    """Create a temp directory with YAML event files."""
    tmpdir = tempfile.mkdtemp()
    for path, content in structure.items():
        full_path = os.path.join(tmpdir, path)
        os.makedirs(os.path.dirname(full_path), exist_ok=True)
        with open(full_path, "w") as f:
            yaml.dump(content, f)
    return tmpdir


def test_load_single_file():
    d = _make_event_dir({
        "2022/war.yaml": {
            "events": [
                {"tick": 785, "type": "war_declared", "source": "russia", "target": "ukraine"},
            ]
        }
    })
    events = load_event_timeline(d)
    assert len(events) == 1
    assert events[0]["type"] == "war_declared"
    assert events[0]["tick"] == 785


def test_load_with_date_conversion():
    d = _make_event_dir({
        "2022/war.yaml": {
            "events": [
                {"date": "2022-02-24", "type": "war_declared",
                 "source": "russia", "target": "ukraine"},
            ]
        }
    })
    events = load_event_timeline(d, start_date="2020-01-01")
    assert len(events) == 1
    # Feb 24, 2022 = 785 days from Jan 1, 2020
    assert events[0]["tick"] == 785


def test_load_multiple_files_sorted():
    d = _make_event_dir({
        "2022/sanctions.yaml": {
            "events": [
                {"tick": 790, "type": "sanction_imposed", "source": "usa", "target": "russia"},
            ]
        },
        "2022/war.yaml": {
            "events": [
                {"tick": 785, "type": "war_declared", "source": "russia", "target": "ukraine"},
            ]
        },
    })
    events = load_event_timeline(d)
    assert len(events) == 2
    assert events[0]["tick"] == 785  # war first (earlier tick)
    assert events[1]["tick"] == 790  # sanction second


def test_load_nested_directories():
    d = _make_event_dir({
        "2022/ukraine_war/invasion.yaml": {
            "events": [
                {"tick": 785, "type": "war_declared", "source": "russia", "target": "ukraine"},
            ]
        },
        "2022/ukraine_war/sanctions.yaml": {
            "events": [
                {"tick": 790, "type": "sanction_imposed", "source": "usa", "target": "russia"},
            ]
        },
    })
    events = load_event_timeline(d)
    assert len(events) == 2


def test_load_bare_list_format():
    d = _make_event_dir({
        "events.yaml": [
            {"tick": 10, "type": "sanction_imposed", "source": "usa", "target": "russia"},
        ]
    })
    events = load_event_timeline(d)
    assert len(events) == 1


def test_load_filters_by_date_range():
    d = _make_event_dir({
        "events.yaml": {
            "events": [
                {"tick": 100, "type": "event_a", "source": "usa"},
                {"tick": 2000, "type": "event_b", "source": "usa"},  # beyond 5 years
            ]
        }
    })
    events = load_event_timeline(d, start_date="2020-01-01", end_date="2025-01-01")
    assert len(events) == 1
    assert events[0]["type"] == "event_a"


def test_load_empty_directory():
    d = tempfile.mkdtemp()
    events = load_event_timeline(d)
    assert events == []


def test_load_empty_yaml():
    d = _make_event_dir({"empty.yaml": None})
    events = load_event_timeline(d)
    assert events == []


def test_validate_names_all_valid():
    events = [
        {"tick": 10, "type": "sanction_imposed", "source": "usa", "target": "russia"},
    ]
    resolved, unresolved = validate_event_names(events, {"usa", "russia"})
    assert len(resolved) == 1
    assert len(unresolved) == 0


def test_validate_names_with_alias():
    events = [
        {"tick": 10, "type": "war_declared", "source": "syria", "target": "usa"},
    ]
    aliases = {"syria": "syrian_arab_republic"}
    resolved, unresolved = validate_event_names(
        events, {"usa", "syrian_arab_republic"}, aliases=aliases
    )
    assert len(resolved) == 1
    assert resolved[0]["source"] == "syrian_arab_republic"
    assert len(unresolved) == 0


def test_validate_names_unresolved():
    events = [
        {"tick": 10, "type": "war_declared", "source": "narnia", "target": "usa"},
    ]
    resolved, unresolved = validate_event_names(events, {"usa", "russia"})
    assert len(resolved) == 0
    assert "narnia" in unresolved


def test_validate_null_target():
    events = [
        {"tick": 10, "type": "pandemic", "source": "china", "target": None},
    ]
    resolved, unresolved = validate_event_names(events, {"china"})
    assert len(resolved) == 1
    assert len(unresolved) == 0


def test_load_real_event_database():
    """Load the actual curated event timeline."""
    events = load_event_timeline("data/events", start_date="2020-01-01")
    assert len(events) >= 10  # at least our curated events
    # Check date conversion worked
    war_events = [e for e in events if e.get("type") == "war_declared"]
    assert len(war_events) >= 1
    # Events should be sorted by tick
    ticks = [e["tick"] for e in events]
    assert ticks == sorted(ticks)
