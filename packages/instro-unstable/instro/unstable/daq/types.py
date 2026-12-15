"""Counter input channel types, on top of instro's DAQ channel types."""

from dataclasses import dataclass
from enum import Enum

from instro.daq.types import DAQChannel

__all__ = ["CounterInputChannel", "CounterMeasurement", "CounterMeasurementMethod", "Edge"]


# ========  Counter Channel Types  ===========


class CounterMeasurement(Enum):
    PULSE_COUNT = "PULSE_COUNT"  # counts
    FREQUENCY = "FREQUENCY"  # Hz
    PERIOD = "PERIOD"  # seconds
    PULSE_WIDTH = "PULSE_WIDTH"  # seconds


class Edge(Enum):
    RISING = "RISING"
    FALLING = "FALLING"


class CounterMeasurementMethod(Enum):
    LOW_FREQUENCY_1_COUNTER = "LOW_FREQUENCY_1_COUNTER"
    HIGH_FREQUENCY_2_COUNTERS = "HIGH_FREQUENCY_2_COUNTERS"
    LARGE_RANGE_2_COUNTERS = "LARGE_RANGE_2_COUNTERS"
    DYNAMIC_AVERAGING = "DYNAMIC_AVERAGING"


@dataclass(frozen=True)
class CounterInputChannel(DAQChannel):
    """A counter input. ``physical_channel`` is the terminal the measured signal arrives on; ``""`` is the driver default."""

    edge_type: Edge
    # Sets the unit of the value read back: counts, Hz, or seconds.
    measurement: CounterMeasurement
    # Counter that takes the measurement, e.g. "Dev1/ctr0". Required on NI, where a counter routes to a terminal.
    counter_source: str | None = None
    # PULSE_COUNT only.
    count_up: bool = True
    # PULSE_COUNT only. Count at the start of the acquisition.
    initial_count: int = 0
    # Expected range of the measured value, in the measurement's own unit. PULSE_COUNT has no range.
    range_min: float | None = None
    range_max: float | None = None
    # FREQUENCY and PERIOD only. How the counter measures the signal; None uses the driver default.
    measurement_method: CounterMeasurementMethod | None = None
    # PULSE_COUNT, FREQUENCY, and PERIOD only. Input threshold and its hysteresis, in volts; None uses the driver default.
    threshold: float | None = None
    hysteresis: float | None = None
