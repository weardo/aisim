from aisim.data.gdelt import _convert_gdelt_event, CAMEO_TO_AISIM, COUNTRY_MAP


def test_cameo_mapping_covers_key_types():
    assert "190" in CAMEO_TO_AISIM  # military
    assert "140" in CAMEO_TO_AISIM  # protest
    assert "131" in CAMEO_TO_AISIM  # sanctions
    assert "054" in CAMEO_TO_AISIM  # cooperation


def test_country_map_covers_major_nations():
    assert "USA" in COUNTRY_MAP
    assert "CHN" in COUNTRY_MAP
    assert "RUS" in COUNTRY_MAP
    assert "UKR" in COUNTRY_MAP


def test_convert_gdelt_event_military():
    row = {
        "EventCode": "190",
        "Actor1CountryCode": "RUS",
        "Actor2CountryCode": "UKR",
        "GoldsteinScale": -10.0,
        "NumMentions": 50,
        "SQLDATE": "20260330",
    }
    event = _convert_gdelt_event(row)
    assert event is not None
    assert event["type"] == "military_buildup"
    assert event["source"] == "russia"
    assert event["target"] == "ukraine"
    assert event["payload"]["severity"] == "heavy"


def test_convert_gdelt_event_protest():
    row = {
        "EventCode": "141",
        "Actor1CountryCode": "FRA",
        "Actor2CountryCode": "",
        "GoldsteinScale": -3.0,
        "NumMentions": 20,
        "SQLDATE": "20260330",
    }
    event = _convert_gdelt_event(row)
    assert event is not None
    assert event["type"] == "protest"
    assert event["source"] == "france"


def test_convert_gdelt_unknown_country():
    row = {
        "EventCode": "190",
        "Actor1CountryCode": "XYZ",
        "Actor2CountryCode": "USA",
        "GoldsteinScale": -5.0,
        "NumMentions": 1,
        "SQLDATE": "20260330",
    }
    event = _convert_gdelt_event(row)
    assert event is None  # unknown source country filtered
