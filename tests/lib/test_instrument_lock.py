"""The Instrument base serializes driver open/close with in-flight driver calls."""

import threading
from unittest.mock import MagicMock

from instro.lib.instrument import Instrument


def test_close_driver_waits_for_in_flight_call():
    inst = Instrument("x")
    inst._driver = MagicMock()
    events: list[str] = []
    in_call = threading.Event()
    release = threading.Event()
    inst._driver.close.side_effect = lambda: events.append("close")

    def in_flight():
        with inst._resource_lock:
            in_call.set()
            release.wait(5)
            events.append("call")

    call = threading.Thread(target=in_flight)
    call.start()
    in_call.wait(5)
    closer = threading.Thread(target=inst._close_driver)
    closer.start()
    closer.join(0.2)
    assert closer.is_alive()  # blocked behind the in-flight call
    release.set()
    call.join(5)
    closer.join(5)
    assert events == ["call", "close"]
