from aisim.engine.ecs import WorldState
from aisim.engine.event_bus import SimEvent
import tempfile
from aisim.engine.graph_store import GraphStore


def _make_graph() -> GraphStore:
    return GraphStore(tempfile.mkdtemp(prefix="aisim_test_graph_"))
from aisim.components.media import Media
from aisim.components.social import Social
from aisim.domains.media import MediaDomain


def _make_world():
    ws = WorldState()
    # Free press nation
    free = ws.create_entity(
        Social(stability_index=0.90, public_trust=0.65, inequality_gini=0.28, unrest_level=0.05),
        Media(press_freedom=0.85, disinformation_level=0.10, internet_penetration=0.93, state_media_control=0.03),
    )
    # Authoritarian nation: high state control, low press freedom
    authoritarian = ws.create_entity(
        Social(stability_index=0.70, public_trust=0.70, inequality_gini=0.40, unrest_level=0.10),
        Media(press_freedom=0.20, disinformation_level=0.55, internet_penetration=0.75, state_media_control=0.80),
    )
    # Unstable nation: high unrest drives extra disinformation
    unstable = ws.create_entity(
        Social(stability_index=0.40, public_trust=0.25, inequality_gini=0.50, unrest_level=0.50),
        Media(press_freedom=0.45, disinformation_level=0.35, internet_penetration=0.60, state_media_control=0.30),
    )
    return ws, free, authoritarian, unstable


def test_media_properties():
    d = MediaDomain()
    assert d.name == "media"
    assert d.heartbeat_interval == 14.0
    assert Media in d.owns
    assert Social in d.reads
    assert "disinformation_campaign" in d.event_types
    assert "press_crackdown" in d.event_types
    assert "media_liberalization" in d.event_types


def test_disinformation_dynamics():
    ws, free, authoritarian, _ = _make_world()
    d = MediaDomain()
    graph = _make_graph()
    free_media = ws.get_component(free, Media)
    auth_media = ws.get_component(authoritarian, Media)
    old_free_disinfo = free_media.disinformation_level
    old_auth_disinfo = auth_media.disinformation_level
    d.update_continuous(ws, dt=30.0, graph=graph)
    new_free_disinfo = ws.get_component(free, Media).disinformation_level
    new_auth_disinfo = ws.get_component(authoritarian, Media).disinformation_level
    # Free press nation: high press_freedom decay > low state_control growth → decreases
    assert new_free_disinfo < old_free_disinfo
    # Authoritarian nation: high state_control growth >> low press_freedom decay → increases
    assert new_auth_disinfo > old_auth_disinfo


def test_internet_growth():
    ws, _, _, unstable = _make_world()
    d = MediaDomain()
    graph = _make_graph()
    media = ws.get_component(unstable, Media)
    old_internet = media.internet_penetration
    d.update_continuous(ws, dt=30.0, graph=graph)
    new_internet = ws.get_component(unstable, Media).internet_penetration
    # internet_penetration < 0.95, so it should grow
    assert new_internet > old_internet


def test_press_crackdown_handling():
    ws, free, _, _ = _make_world()
    d = MediaDomain()
    event = SimEvent(
        time=0.0, priority=1, event_type="press_crackdown",
        source=free, target=None,
        payload={}, caused_by=[],
    )
    media = ws.get_component(free, Media)
    old_freedom = media.press_freedom
    old_control = media.state_media_control
    changes = d.handle_event(event, ws)
    assert media.press_freedom == old_freedom - 0.1
    assert media.state_media_control == old_control + 0.1
    assert len(changes) == 2
