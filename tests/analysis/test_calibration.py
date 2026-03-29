from aisim.analysis.calibration import compute_calibration


def test_calibration_perfect_match():
    simulated = {"usa": {"gdp": 25e12}, "russia": {"gdp": 1.9e12}}
    actual = {"usa": {"gdp": 25e12}, "russia": {"gdp": 1.9e12}}
    report = compute_calibration(simulated, actual)
    assert report.get_rating("usa", "gdp") == "green"
    assert report.get_drift("usa", "gdp") == 0.0


def test_calibration_small_drift():
    simulated = {"usa": {"gdp": 25.5e12}}
    actual = {"usa": {"gdp": 25e12}}
    report = compute_calibration(simulated, actual)
    assert report.get_rating("usa", "gdp") == "green"


def test_calibration_medium_drift():
    simulated = {"usa": {"gdp": 28e12}}
    actual = {"usa": {"gdp": 25e12}}
    report = compute_calibration(simulated, actual)
    assert report.get_rating("usa", "gdp") == "yellow"


def test_calibration_large_drift():
    simulated = {"usa": {"gdp": 35e12}}
    actual = {"usa": {"gdp": 25e12}}
    report = compute_calibration(simulated, actual)
    assert report.get_rating("usa", "gdp") == "red"


def test_calibration_summary():
    simulated = {"usa": {"gdp": 25.5e12, "inflation": 0.035}, "russia": {"gdp": 2.5e12}}
    actual = {"usa": {"gdp": 25e12, "inflation": 0.03}, "russia": {"gdp": 1.9e12}}
    report = compute_calibration(simulated, actual)
    summary = report.summary()
    assert "green" in summary or "yellow" in summary or "red" in summary
