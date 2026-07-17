from app.events import event_bus


def test_event_bus_publishes_to_subscribers_in_order() -> None:
    event_bus.clear_subscribers()
    calls = []

    event_bus.subscribe("agent.step", lambda payload: calls.append(("first", payload["step"])))
    event_bus.subscribe("agent.step", lambda payload: calls.append(("second", payload["step"])))
    event_bus.publish("agent.step", {"step": "load_context"})

    assert calls == [("first", "load_context"), ("second", "load_context")]


def test_event_bus_isolates_handler_errors() -> None:
    event_bus.clear_subscribers()
    calls = []

    def failing_handler(payload):
        calls.append(payload["step"])
        raise RuntimeError("handler failed")

    event_bus.subscribe("agent.step", failing_handler)
    event_bus.subscribe("agent.step", lambda payload: calls.append("still-called"))

    event_bus.publish("agent.step", {"step": "route"})

    assert calls == ["route", "still-called"]

