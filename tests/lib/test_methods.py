import dataclasses
import enum
import json
import time

import pydantic
import pytest

from instro import InstroPSU
from instro.drivers import VirtualPSU
from instro.lib import Command, Instrument, Measurement
from instro.lib.methods import methods


class Range(enum.Enum):
    LOW = "low"
    HIGH = "high"


class _Meter(Instrument):
    def __init__(self) -> None:
        super().__init__("meter")
        self.calls: list[tuple[Range, float]] = []

    def set_range(self, mode: Range, limit: float = 1.0, **kwargs) -> Command:
        self.calls.append((mode, limit))
        return Command({f"{self.name}.range.cmd": mode.value}, time.time_ns())

    def read(self) -> Measurement | None:
        return Measurement({f"{self.name}.value": [1.5]}, [1])

    def configure(self, mode: Range) -> None:
        pass

    def untyped(self, value) -> Measurement:
        raise AssertionError

    def _private(self) -> Measurement:
        raise AssertionError


def test_described_methods_are_typed_public_methods_returning_records() -> None:
    meter = _Meter()
    found = methods(meter)
    assert list(found) == ["read", "set_range"]
    assert found["set_range"].kind == "write" and found["read"].kind == "read"
    schema = found["set_range"].arguments_schema
    assert schema["required"] == ["mode"] and schema["additionalProperties"] is False
    assert schema["$defs"]["Range"]["enum"] == ["low", "high"]
    assert found["read"].result_schema["anyOf"][1] == {"type": "null"}
    assert meter.calls == []


def test_invoke_validates_json_arguments_and_returns_json_results() -> None:
    meter = _Meter()
    found = methods(meter)
    result = found["set_range"].invoke({"mode": "high", "limit": 2})
    assert meter.calls == [(Range.HIGH, 2.0)]
    assert result["channel_data"] == {"meter.range.cmd": "high"} and isinstance(result["timestamp"], int)
    for invalid in ({"mode": "HIGH"}, {"mode": "low", "limit": "2"}, {"mode": "low", "unknown": 1}, {}):
        with pytest.raises(pydantic.ValidationError):
            found["set_range"].invoke(invalid)
    assert meter.calls == [(Range.HIGH, 2.0)]


def test_native_psu_methods_call_the_instrument() -> None:
    psu = InstroPSU(name="bench", driver=VirtualPSU(num_channels=2), num_channels=2)
    psu.open()
    try:
        found = methods(psu)
        assert {"apply", "set_voltage", "get_voltage_setpoint"} <= set(found)
        found["set_voltage"].invoke({"voltage": 2.5, "channel": 2})
        reading = found["get_voltage_setpoint"].invoke({"channel": 2})
        assert reading["channel_data"] == {"bench.ch2.voltage.setpoint": [2.5]}
    finally:
        psu.close()


class _Odd(_Meter):
    read = None

    def set_level(self, _raw: float) -> Command:
        raise AssertionError

    def set_offset(self, offset: float, /) -> Command:
        raise AssertionError


def test_unusable_methods_and_hiding_overrides_are_not_described() -> None:
    assert list(methods(_Odd())) == ["set_range"]


@dataclasses.dataclass(frozen=True)
class _Sine:
    frequency_hz: float


@dataclasses.dataclass(frozen=True)
class _Saw:
    frequency_hz: float


@dataclasses.dataclass(frozen=True)
class _Pulse:
    frequency_hz: float
    duty: float


class _Shapes(Instrument):
    def set_shape(self, shape: _Sine | _Saw) -> Command:
        raise AssertionError

    def set_distinct_shape(self, shape: _Sine | _Pulse | None = None) -> Command:
        raise AssertionError


def test_methods_with_indistinguishable_union_arguments_are_not_described() -> None:
    assert list(methods(_Shapes("shapes"))) == ["set_distinct_shape"]


class _Load(Instrument):
    def set_load(self, load: float | None) -> Command:
        return Command({"load.cmd": float("inf") if load is None else load}, time.time_ns())


def test_invoke_returns_non_finite_results_as_json_strings() -> None:
    method = methods(_Load("load"))["set_load"]
    result = method.invoke({"load": None})
    assert result["channel_data"] == {"load.cmd": "Infinity"}
    json.dumps(result, allow_nan=False)
    assert method.invoke({"load": 50.0})["channel_data"] == {"load.cmd": 50.0}


def test_invoke_rejects_values_that_are_not_json_data() -> None:
    method = methods(_Meter())["set_range"]
    with pytest.raises(TypeError):
        method.invoke({"mode": Range.HIGH})
    with pytest.raises(ValueError):
        method.invoke({"mode": "high", "limit": float("inf")})


class _Unresolvable(Instrument):
    def read(self, value: "Missing") -> Measurement:  # type: ignore[name-defined]  # noqa: F821
        raise AssertionError


def test_unusable_annotations_are_logged(caplog: pytest.LogCaptureFixture) -> None:
    with caplog.at_level("WARNING", logger="instro.lib.methods"):
        assert methods(_Unresolvable("broken")) == {}
    assert "_Unresolvable.read" in caplog.text
