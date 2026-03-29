from aisim.components.diplomacy import Diplomacy, DIPLOMACY_BOUNDS
from aisim.components.behavior import BehaviorProfile, BEHAVIOR_BOUNDS
from aisim.components.relationships import Alliance


def test_diplomacy_creation():
    d = Diplomacy(alliances=[], rivals=[1], sanctions_imposed=[],
                  sanctions_received=[], diplomatic_tension={1: 0.7})
    assert d.diplomatic_tension[1] == 0.7


def test_behavior_profile_creation():
    bp = BehaviorProfile(aggression=0.65, risk_tolerance=0.4,
                         cooperation_bias=0.3, economic_priority=0.6)
    assert bp.aggression == 0.65


def test_behavior_bounds():
    assert BEHAVIOR_BOUNDS["aggression"] == (0.0, 1.0)
    assert BEHAVIOR_BOUNDS["risk_tolerance"] == (0.0, 1.0)


def test_alliance_creation():
    a = Alliance(members=[0, 1], alliance_type="military",
                 strength=0.8, binding=True)
    assert a.strength == 0.8
    assert a.binding is True
