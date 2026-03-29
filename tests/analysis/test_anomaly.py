from aisim.analysis.anomaly import AnomalyDetector


def test_oscillation_detection():
    det = AnomalyDetector(oscillation_window=6, oscillation_threshold=4)
    for d in [1.0, -1.0, 1.0, -1.0, 1.0, -1.0]:
        det.record_delta(entity_id=0, field="gdp", delta=d)
    anomalies = det.check(entity_id=0, field="gdp")
    assert any(a.anomaly_type == "oscillation" for a in anomalies)


def test_no_oscillation_for_steady_growth():
    det = AnomalyDetector(oscillation_window=6, oscillation_threshold=4)
    for d in [1.0, 1.1, 1.2, 1.3, 1.4, 1.5]:
        det.record_delta(entity_id=0, field="gdp", delta=d)
    anomalies = det.check(entity_id=0, field="gdp")
    assert not any(a.anomaly_type == "oscillation" for a in anomalies)


def test_outlier_detection():
    det = AnomalyDetector(outlier_sigma=2.0)
    for d in [1.0, 1.1, 0.9, 1.0, 1.1, 0.9, 1.0]:
        det.record_delta(entity_id=0, field="gdp", delta=d)
    det.record_delta(entity_id=0, field="gdp", delta=100.0)
    anomalies = det.check(entity_id=0, field="gdp")
    assert any(a.anomaly_type == "outlier" for a in anomalies)


def test_no_outlier_with_insufficient_history():
    det = AnomalyDetector(outlier_sigma=3.0)
    det.record_delta(entity_id=0, field="gdp", delta=100.0)
    anomalies = det.check(entity_id=0, field="gdp")
    assert not any(a.anomaly_type == "outlier" for a in anomalies)
