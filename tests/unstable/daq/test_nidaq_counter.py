"""Tests for NIDAQCounterDriver against a mocked nidaqmx module (issue #836)."""

import sys
from collections.abc import Iterator
from unittest.mock import MagicMock, patch

import pytest

from instro.daq.types import Direction
from instro.unstable.daq import CounterInputChannel, CounterMeasurement, CounterMeasurementMethod, Edge
from instro.unstable.daq.drivers import NIDAQCounterDriver


@pytest.fixture
def nidaqmx() -> Iterator[MagicMock]:
    module = MagicMock(name="nidaqmx")
    device = MagicMock()
    device.name = "cDAQ1Mod3"
    device.terminals = ["/cDAQ1Mod3/PFI0", "/cDAQ1Mod3/PFI1"]
    module.system.System.local.return_value.devices = [device]
    module.system.Device.return_value = device
    modules = {"nidaqmx": module, "nidaqmx.system": module.system, "nidaqmx.constants": module.constants}
    with patch.dict(sys.modules, modules):
        yield module


def _channel(alias: str, measurement: CounterMeasurement, terminal: str = "/cDAQ1Mod3/PFI0") -> CounterInputChannel:
    return CounterInputChannel(
        physical_channel=terminal,
        alias=alias,
        direction=Direction.INPUT,
        edge_type=Edge.RISING,
        measurement=measurement,
        counter_source="cDAQ1Mod3/ctr0",
        range_min=2.0,
        range_max=10_000.0,
        measurement_method=CounterMeasurementMethod.DYNAMIC_AVERAGING,
        threshold=2.5,
        hysteresis=0.5,
    )


def test_configure_builds_one_reserved_task_with_threshold_and_hysteresis(nidaqmx: MagicMock) -> None:
    driver = NIDAQCounterDriver(device_id="cDAQ1Mod3")
    driver.open()

    driver.configure_ci_channel(_channel("speed", CounterMeasurement.FREQUENCY))

    task = nidaqmx.Task.return_value
    ci_channel = task.ci_channels.add_ci_freq_chan.return_value
    assert ci_channel.ci_freq_term == "/cDAQ1Mod3/PFI0"
    assert (ci_channel.ci_freq_thresh_voltage, ci_channel.ci_freq_hyst) == (2.5, 0.5)
    task.control.assert_called_once_with(nidaqmx.constants.TaskMode.TASK_RESERVE)
    assert list(driver.ci_channels) == ["speed"]


def test_one_driver_holds_one_measurement_type(nidaqmx: MagicMock) -> None:
    driver = NIDAQCounterDriver(device_id="cDAQ1Mod3")
    driver.configure_ci_channel(_channel("speed", CounterMeasurement.FREQUENCY))

    with pytest.raises(ValueError, match="one measurement type"):
        driver.configure_ci_channel(_channel("pulses", CounterMeasurement.PULSE_COUNT, "/cDAQ1Mod3/PFI1"))


def test_open_names_the_connected_devices_when_the_module_is_missing(nidaqmx: MagicMock) -> None:
    with pytest.raises(RuntimeError, match=r"cDAQ9Mod1 not found. Connected devices: \['cDAQ1Mod3'\]"):
        NIDAQCounterDriver(device_id="cDAQ9Mod1").open()


def test_read_before_start_raises(nidaqmx: MagicMock) -> None:
    driver = NIDAQCounterDriver(device_id="cDAQ1Mod3")
    driver.configure_ci_channel(_channel("speed", CounterMeasurement.FREQUENCY))

    with pytest.raises(RuntimeError, match="Call start"):
        driver.read_counters()
    nidaqmx.Task.return_value.read.assert_not_called()
