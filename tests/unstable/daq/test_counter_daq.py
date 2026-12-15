"""Tests for CounterDAQ against a fake counter driver (issue #836)."""

import itertools
import time
from collections.abc import Iterator
from typing import Any

import pytest

from instro.unstable.daq import CounterDAQ, CounterDAQDriverBase, CounterInputChannel


class FakeCounterDriver(CounterDAQDriverBase):
    """Records each call; ``read_counters`` returns 100.0, 101.0, ... in configuration order."""

    def __init__(self) -> None:
        super().__init__()
        self.calls: list[str] = []
        self._values = itertools.count(100)

    def open(self) -> None:
        self.calls.append("open")

    def close(self) -> None:
        self.calls.append("close")

    def start(self, **kwargs: Any) -> None:
        self.calls.append("start")

    def stop(self, **kwargs: Any) -> None:
        self.calls.append("stop")

    def configure_ci_channel(self, channel: CounterInputChannel) -> None:
        self._ci_channels[channel.alias] = channel

    def read_counters(self) -> list[float]:
        return [float(next(self._values)) for _ in self._ci_channels]

    def configure_ai_voltage_channel(self, channel: Any) -> None:
        raise NotImplementedError

    def configure_di_line_channel(self, *args: Any, **kwargs: Any) -> None:
        raise NotImplementedError

    def configure_do_line_channel(self, *args: Any, **kwargs: Any) -> None:
        raise NotImplementedError

    def configure_ai_hw_timing(self, hw_timing_config: Any) -> None:
        raise NotImplementedError

    def read_analog(self) -> Any:
        raise NotImplementedError

    def fetch_analog(self) -> Any:
        raise NotImplementedError

    def read_digital_line(self, channel: Any) -> int:
        raise NotImplementedError

    def read_digital_port(self, channel: Any) -> int:
        raise NotImplementedError

    def _read_to_measurements(self, *args: Any, **kwargs: Any) -> Any:
        raise NotImplementedError

    def write_digital_line(self, channel: Any, data: int) -> None:
        raise NotImplementedError

    def write_digital_port(self, channel: Any, data: int) -> None:
        raise NotImplementedError


@pytest.fixture
def driver() -> FakeCounterDriver:
    return FakeCounterDriver()


@pytest.fixture
def daq(driver: FakeCounterDriver) -> Iterator[CounterDAQ]:
    daq = CounterDAQ(name="counter", driver=driver)
    daq.open()
    daq.configure_frequency_counter_input("/Dev1/PFI0", counter_source="Dev1/ctr0", alias="speed")
    daq.configure_period_counter_input("/Dev1/PFI1", counter_source="Dev1/ctr1", alias="period")
    yield daq
    daq.close()


def test_counters_read_through_read_counters_read_and_read_batch(daq: CounterDAQ, driver: FakeCounterDriver) -> None:
    daq.start(background=False)

    assert daq.read_counters().channel_data == {"counter.speed": [100.0], "counter.period": [101.0]}
    assert daq.read("period").channel_data == {"counter.period": [103.0]}
    assert {alias: m.channel_data for alias, m in daq.read_batch().items()} == {
        "speed": {"counter.speed": [104.0]},
        "period": {"counter.period": [105.0]},
    }
    assert driver.calls == ["open", "start"]


def test_background_daemon_reads_every_counter(daq: CounterDAQ) -> None:
    daq.configure_ai_sw_sample_rate(sample_rate=50)
    daq.start()
    time.sleep(0.1)

    measurement = daq.read("speed")

    assert list(measurement.channel_data) == ["counter.speed"]
    daq.stop()


def test_stop_stops_the_driver_even_with_software_timing(daq: CounterDAQ, driver: FakeCounterDriver) -> None:
    daq.configure_ai_sw_sample_rate(sample_rate=50)
    daq.start(background=False)

    daq.stop()

    assert driver.calls[-1] == "stop"


def test_a_counter_alias_cannot_be_configured_twice(daq: CounterDAQ) -> None:
    with pytest.raises(ValueError, match=r"counter_input on /Dev1/PFI0"):
        daq.configure_pulse_count_counter_input("/Dev1/PFI2", counter_source="Dev1/ctr2", alias="speed")


def test_configuring_while_running_raises(daq: CounterDAQ) -> None:
    daq.start(background=False)

    with pytest.raises(RuntimeError, match="call stop"):
        daq.configure_pulse_width_counter_input("/Dev1/PFI2", counter_source="Dev1/ctr2", alias="width")
