"""DAQ shared types: vendors, channel types, terminal configs, hardware-timing config."""

from dataclasses import dataclass
from enum import Enum, IntEnum

from instro.daq.scaling.scaling import Scaler
from instro.daq.scaling.thermocouple import TC_TYPE, TC_UNIT


class DAQVendor(Enum):
    NI = "NI DAQmx"
    LABJACK_T_SERIES = "LabJack T-Series"
    KEYSIGHT_34980 = "KEYSIGHT_34980"
    MCC = "MCC DAQ"
    # Add other vendors as needed


# TODO: kill this?
class ChannelType(Enum):
    ANALOG_INPUT = "ai"
    ANALOG_OUTPUT = "ao"
    DIGITAL_INPUT = "di"
    DIGITAL_OUTPUT = "do"


class Logic(Enum):
    HIGH = "HIGH"
    LOW = "LOW"


class Direction(Enum):
    INPUT = "INPUT"
    OUTPUT = "OUTPUT"


class TerminalConfig(Enum):
    DIFF = "DIFFERENTIAL"
    NRSE = "NRSE"
    RSE = "RSE"


class ADCTimingMode(Enum):
    AUTOMATIC = "AUTOMATIC"
    HIGH_RESOLUTION = "HIGH_RESOLUTION"
    HIGH_SPEED = "HIGH_SPEED"
    BEST_50_HZ_REJECTION = "BEST_50_HZ_REJECTION"
    BEST_60_HZ_REJECTION = "BEST_60_HZ_REJECTION"


class ShuntLocation(Enum):
    INTERNAL = "INTERNAL"
    EXTERNAL = "EXTERNAL"


class CJCSource(Enum):
    INTERNAL = "INTERNAL"
    CONSTANT = "CONSTANT"
    CHANNEL = "CHANNEL"


@dataclass(frozen=True)
class HWTimingConfig:
    sample_rate: float
    sample_period: int
    samples_per_channel: int
    # sample_clock_source: str | None = None


@dataclass(frozen=True, kw_only=True)
class DAQChannel:
    physical_channel: str
    alias: str
    direction: Direction


# ========  Analog Channel Types  ===========


@dataclass(frozen=True)
class AnalogChannel(DAQChannel):
    range_max: float
    range_min: float
    scaler: Scaler | None
    terminal_config: TerminalConfig | None = None


@dataclass(frozen=True)
class AnalogVoltageChannel(DAQChannel):
    range_max: float
    range_min: float
    scaler: Scaler | None
    terminal_config: TerminalConfig | None = None
    # Input only. Trade-off between conversion speed and resolution; None uses the driver default.
    adc_timing_mode: ADCTimingMode | None = None


@dataclass(frozen=True)
class AnalogCurrentChannel(DAQChannel):
    range_max: float
    range_min: float
    scaler: Scaler | None
    # Input only. None lets the driver choose the shunt location.
    shunt_location: ShuntLocation | None = None
    # Resistance of an external shunt, in ohms.
    shunt_resistance: float | None = None


@dataclass(frozen=True)
class AnalogThermocoupleChannel(DAQChannel):
    range_max: float
    range_min: float
    scaler: Scaler | None
    tc_type: TC_TYPE
    cjc_source: CJCSource | None
    cjc_temp: float | None
    cjc_channel: str | None
    # Unit of cjc_temp, range_min/range_max, and the temperatures the driver returns on read.
    unit: TC_UNIT
    # Volts-domain scaler applied before temperature conversion (LabJack only), e.g. descaling an amplified read from an LJTick-InAmp.
    tc_input_scaler: Scaler | None = None


# The analog channel types are siblings, so driver state that holds any of them is typed on this union.
AnalogChannelUnion = AnalogChannel | AnalogVoltageChannel | AnalogCurrentChannel | AnalogThermocoupleChannel


# ========  Digital Channel Types  ===========


class DigitalPortWidth(IntEnum):
    WIDTH_8 = 8
    WIDTH_16 = 16
    WIDTH_32 = 32
    WIDTH_64 = 64


@dataclass(frozen=True)
class DigitalChannel(DAQChannel):
    logic_level: float | None
    logic: Logic


@dataclass(frozen=True)
class DigitalPortChannel(DigitalChannel):
    width: DigitalPortWidth


@dataclass(frozen=True)
class DigitalLineChannel(DigitalChannel):
    bit_position: int | None = None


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
    """A counter input. ``physical_channel`` is the terminal the measured signal arrives on."""

    edge_type: Edge
    # Sets the unit of the value read back: counts, Hz, or seconds.
    measurement: CounterMeasurement
    # Counter that takes the measurement, e.g. "Dev1/ctr0". Required on NI, where a counter routes to a terminal.
    counter_source: str | None = None
    # PULSE_COUNT only.
    count_up: bool = True
    # Expected range of the measured value, in the measurement's own unit. PULSE_COUNT has no range.
    range_min: float | None = None
    range_max: float | None = None
    # FREQUENCY and PERIOD only. How the counter measures the signal; None uses the driver default.
    measurement_method: CounterMeasurementMethod | None = None
    # PULSE_COUNT, FREQUENCY, and PERIOD only. Input threshold and its hysteresis, in volts; None uses the driver default.
    threshold: float | None = None
    hysteresis: float | None = None


# ========  Relay Channel Types  ===========


@dataclass(frozen=True)
class RelayChannel(DAQChannel):
    """A relay channel routed via open/close. ``direction`` is always ``OUTPUT`` (relay control is a command)."""

    pass
