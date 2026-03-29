from aisim.analysis.volatility import VolatilityTracker


def test_volatility_increases_with_changes():
    vt = VolatilityTracker()
    for _ in range(3):
        vt.record_change(entity_id=0, tick=1.0)
    vt.update(current_time=1.0)
    assert vt.get_score(0) > 0


def test_volatility_decays_over_time():
    vt = VolatilityTracker(decay_rate=0.05)
    vt.record_change(entity_id=0, tick=1.0)
    vt.record_change(entity_id=0, tick=1.0)
    vt.update(current_time=1.0)
    score_at_1 = vt.get_score(0)
    vt.update(current_time=11.0)
    assert vt.get_score(0) < score_at_1


def test_volatility_zero_for_unknown():
    vt = VolatilityTracker()
    assert vt.get_score(999) == 0.0


def test_top_volatile():
    vt = VolatilityTracker()
    for _ in range(10):
        vt.record_change(entity_id=0, tick=1.0)
    vt.record_change(entity_id=1, tick=1.0)
    vt.update(current_time=1.0)
    top = vt.get_top(n=2)
    assert top[0][0] == 0
    assert top[0][1] > top[1][1]
