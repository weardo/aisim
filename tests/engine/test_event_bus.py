from aisim.engine.event_bus import SimEvent, StateChange, EventBus


def test_sim_event_creation():
    event = SimEvent(
        time=10.0, priority=1, event_type="sanction_imposed",
        source=0, target=1, payload={"severity": "heavy"}, caused_by=[],
    )
    assert event.time == 10.0
    assert event.event_type == "sanction_imposed"


def test_state_change_creation():
    sc = StateChange(
        tick=10.0, entity_id=0, component="Economy", field="gdp",
        old_value=25e12, new_value=24e12, domain="economics",
        trigger="event:sanction_imposed", caused_by=[],
    )
    assert sc.new_value == 24e12


def test_event_bus_subscribe_and_publish():
    bus = EventBus()
    received = []
    bus.subscribe("sanction_imposed", lambda e: received.append(e))
    event = SimEvent(time=10.0, priority=1, event_type="sanction_imposed",
                     source=0, target=1, payload={}, caused_by=[])
    bus.publish(event)
    assert len(received) == 1
    assert received[0].event_type == "sanction_imposed"


def test_event_bus_no_subscriber_no_error():
    bus = EventBus()
    event = SimEvent(time=10.0, priority=1, event_type="unknown_event",
                     source=0, target=None, payload={}, caused_by=[])
    bus.publish(event)  # should not raise


def test_event_bus_multiple_subscribers():
    bus = EventBus()
    received_a = []
    received_b = []
    bus.subscribe("war_declared", lambda e: received_a.append(e))
    bus.subscribe("war_declared", lambda e: received_b.append(e))
    event = SimEvent(time=5.0, priority=0, event_type="war_declared",
                     source=0, target=1, payload={}, caused_by=[])
    bus.publish(event)
    assert len(received_a) == 1
    assert len(received_b) == 1
