from __future__ import annotations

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
