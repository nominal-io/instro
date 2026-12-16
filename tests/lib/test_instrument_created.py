import logging

import pytest

from instro.lib import Instrument, on_instrument_created


class _Device(Instrument):
    def __init__(self, name: str, fail: bool = False) -> None:
        super().__init__(name)
        if fail:
            raise ValueError("bad config")
        self.ready = True


class _Derived(_Device):
    def __init__(self, name: str) -> None:
        super().__init__(name)
        self.derived = True


def test_callback_sees_each_fully_constructed_instance_once() -> None:
    seen: list[tuple[Instrument, bool]] = []
    remove = on_instrument_created(lambda instrument: seen.append((instrument, hasattr(instrument, "derived"))))
    try:
        derived = _Derived("derived")
        with pytest.raises(ValueError):
            _Device("broken", fail=True)
    finally:
        remove()
    _Device("after")
    assert seen == [(derived, True)]


def test_failing_callback_is_logged_without_affecting_construction(caplog: pytest.LogCaptureFixture) -> None:
    seen: list[Instrument] = []

    def fail(instrument: Instrument) -> None:
        raise RuntimeError("callback failed")

    removers = [on_instrument_created(fail), on_instrument_created(seen.append)]
    try:
        with caplog.at_level(logging.ERROR):
            device = _Device("device")
    finally:
        for remove in removers:
            remove()
            remove()
    assert device.ready and seen == [device]
    assert "creation callback" in caplog.text


def test_removing_twice_keeps_other_registrations_of_the_same_callback() -> None:
    seen: list[Instrument] = []
    first = on_instrument_created(seen.append)
    second = on_instrument_created(seen.append)
    first()
    first()
    try:
        device = _Device("a")
        assert seen == [device]
    finally:
        second()
