"""GDELT real-time event ingestion.

Fetches global events from the GDELT database and converts them
to AISim event format for injection into simulations.
"""

from __future__ import annotations

import logging
from datetime import datetime, timedelta
from typing import Any

logger = logging.getLogger("aisim.gdelt")

# CAMEO event code → AISim event type mapping
CAMEO_TO_AISIM = {
    # Material conflict
    "190": "military_buildup",     # Use conventional military force
    "193": "military_buildup",     # Fight with small arms
    "194": "military_buildup",     # Fight with artillery
    "195": "war_declared",         # Employ aerial weapons
    "200": "military_buildup",     # Use unconventional mass violence

    # Coerce
    "170": "sanction_imposed",     # Coerce
    "171": "sanction_imposed",     # Seize or damage property
    "172": "military_buildup",     # Impose blockade
    "173": "military_buildup",     # Occupy territory
    "174": "sanction_imposed",     # Use unconventional violence
    "175": "military_buildup",     # Use conventional military force, threaten

    # Protest
    "140": "protest",              # Protest
    "141": "protest",              # Demonstrate
    "142": "protest",              # Hunger strike
    "143": "protest",              # Strike or boycott
    "144": "protest",              # Obstruct passage
    "145": "protest",              # Protest with violence

    # Reduce relations
    "120": "sanction_imposed",     # Reject
    "130": "sanction_imposed",     # Threaten
    "131": "sanction_imposed",     # Threaten with sanctions

    # Cooperate
    "050": "trade_deal_signed",    # Diplomatic cooperation
    "054": "trade_deal_signed",    # Sign formal agreement
    "055": "trade_deal_signed",    # Engage in material cooperation
    "057": "climate_agreement",    # Sign formal agreement (environment)

    # Aid
    "070": "infrastructure_investment",  # Provide aid
    "071": "infrastructure_investment",  # Provide economic aid
    "072": "infrastructure_investment",  # Provide military aid

    # Assault
    "180": "military_buildup",     # Use unconventional violence
    "181": "military_buildup",     # Abduct/hijack
    "182": "military_buildup",     # Physically assault
    "183": "military_buildup",     # Conduct suicide bombing
    "184": "military_buildup",     # Use as human shield
    "185": "military_buildup",     # Attempt to assassinate
    "186": "military_buildup",     # Assassinate
}

# GDELT country code → AISim nation name (all verified against data/world_2026/nations.csv)
COUNTRY_MAP = {
    # G20 + major geopolitical actors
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
    "CYP": "cyprus", "ALB": "albania", "MKD": "north_macedonia",
    "BIH": "bosnia_and_herzegovina", "SRB": "serbia", "MNE": "montenegro",
    "BLR": "belarus", "MDA": "moldova",
    # Middle East / North Africa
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
    "MNG": "mongolia", "KAZ": "kazakhstan", "UZB": "uzbekistan",
    "KGZ": "kyrgyz_republic", "TJK": "tajikistan", "TKM": "turkmenistan",
    "AZE": "azerbaijan", "ARM": "armenia", "GEO": "georgia",
    "PRK": "korea_dem_peoples_rep",
    # Americas
    "CUB": "cuba", "DOM": "dominican_republic", "GTM": "guatemala",
    "HND": "honduras", "NIC": "nicaragua", "CRI": "costa_rica", "PAN": "panama",
    "COL": "colombia", "VEN": "venezuela_rb", "PER": "peru", "CHL": "chile",
    "URY": "uruguay", "ECU": "ecuador", "BOL": "bolivia", "PRY": "paraguay",
    "JAM": "jamaica", "HTI": "haiti", "TTO": "trinidad_and_tobago",
    # Oceania
    "NZL": "new_zealand", "FJI": "fiji", "PNG": "papua_new_guinea",
}


def fetch_recent_events(days_back: int = 1, min_goldstein: float = -5.0,
                         max_results: int = 50) -> list[dict[str, Any]]:
    """Fetch recent GDELT events and convert to AISim format.

    Args:
        days_back: How many days back to look
        min_goldstein: Minimum Goldstein scale (negative = conflict, positive = cooperation)
        max_results: Maximum events to return

    Returns:
        List of AISim-compatible event dicts ready for injection
    """
    try:
        import gdelt as gdeltPyR
    except ImportError:
        logger.warning("gdeltPyR not installed. Run: pip install gdelt")
        return []

    try:
        end_date = datetime.now()
        start_date = end_date - timedelta(days=days_back)
        date_str = start_date.strftime("%Y %m %d")

        gd = gdeltPyR.gdelt(version=2)
        results = gd.Search(date_str, table="events", coverage=False)

        if results is None or len(results) == 0:
            logger.info("No GDELT events found")
            return []

        events = []
        for _, row in results.iterrows():
            event = _convert_gdelt_event(row)
            if event is not None:
                events.append(event)
                if len(events) >= max_results:
                    break

        logger.info(f"Fetched {len(events)} events from GDELT")
        return events

    except Exception as e:
        logger.warning(f"GDELT fetch failed: {e}")
        return []


def _convert_gdelt_event(row) -> dict[str, Any] | None:
    """Convert a single GDELT event row to AISim format."""
    try:
        # Get CAMEO code
        cameo = str(row.get("EventCode", ""))[:3]  # first 3 digits
        event_type = CAMEO_TO_AISIM.get(cameo)
        if event_type is None:
            return None

        # Resolve countries
        source_country = str(row.get("Actor1CountryCode", ""))
        target_country = str(row.get("Actor2CountryCode", ""))

        source = COUNTRY_MAP.get(source_country)
        target = COUNTRY_MAP.get(target_country)

        if source is None:
            return None

        # Build event
        goldstein = float(row.get("GoldsteinScale", 0))
        num_mentions = int(row.get("NumMentions", 1))

        # Determine severity from Goldstein scale
        if goldstein <= -8:
            severity = "heavy"
        elif goldstein <= -4:
            severity = "moderate"
        else:
            severity = "light"

        date_str = str(row.get("SQLDATE", ""))
        if len(date_str) == 8:
            date = f"{date_str[:4]}-{date_str[4:6]}-{date_str[6:8]}"
        else:
            date = datetime.now().strftime("%Y-%m-%d")

        return {
            "date": date,
            "type": event_type,
            "source": source,
            "target": target if target != source else None,
            "payload": {
                "goldstein_scale": goldstein,
                "num_mentions": num_mentions,
                "severity": severity,
                "cameo_code": cameo,
                "gdelt_source": True,
            },
        }
    except Exception:
        return None


def save_gdelt_events(events: list[dict], output_path: str) -> None:
    """Save fetched GDELT events as a YAML file for the event database."""
    import yaml
    import os

    os.makedirs(os.path.dirname(output_path) or ".", exist_ok=True)

    with open(output_path, "w") as f:
        yaml.dump({
            "metadata": {
                "source": "GDELT",
                "fetched": datetime.now().isoformat(),
            },
            "events": events,
        }, f, default_flow_style=False)

    logger.info(f"Saved {len(events)} GDELT events to {output_path}")


def ingest_latest(days_back: int = 1, output_dir: str = "data/events/live") -> int:
    """Fetch latest GDELT events and save to the event database.

    Returns number of events ingested.
    """
    events = fetch_recent_events(days_back=days_back)
    if not events:
        return 0

    date_str = datetime.now().strftime("%Y-%m-%d")
    output_path = f"{output_dir}/{date_str}_gdelt.yaml"
    save_gdelt_events(events, output_path)
    return len(events)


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
        if src_unmapped:
            unmapped_events += 1
    return {
        "total_events": len(events),
        "unmapped_events": unmapped_events,
        "top_unmapped_codes": unmapped_codes.most_common(20),
    }
