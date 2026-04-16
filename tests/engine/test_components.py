from aisim.components.behavior import BehaviorProfile, BEHAVIOR_BOUNDS


def test_behavior_profile_creation():
    bp = BehaviorProfile(aggression=0.65, risk_tolerance=0.4,
                         cooperation_bias=0.3, economic_priority=0.6)
    assert bp.aggression == 0.65


def test_behavior_bounds():
    assert BEHAVIOR_BOUNDS["aggression"] == (0.0, 1.0)
    assert BEHAVIOR_BOUNDS["risk_tolerance"] == (0.0, 1.0)
