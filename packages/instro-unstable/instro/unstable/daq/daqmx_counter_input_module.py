"""NI-DAQmx counter input module. Needs the ``nidaq`` extra: ``pip install 'instro-unstable[nidaq]'``."""

from __future__ import annotations

import logging
import time
from typing import TYPE_CHECKING

from instro.daq.types import Direction
from instro.lib.instrument import Instrument, publish_measurement
from instro.lib.publishers import Publisher
from instro.lib.types import Measurement
from instro.unstable.daq.types import CounterInputChannel, CounterMeasurement, CounterMeasurementMethod, Edge

if TYPE_CHECKING:
    import nidaqmx  # type: ignore[import-not-found]

logger = logging.getLogger(__name__)

__all__ = ["DAQmxCounterInputModule"]


class DAQmxCounterInputModule(Instrument):
    """One NI-DAQmx counter input module: one task and one buffered acquisition that all its channels share."""

    def __init__(
        self,
        name: str,
        device_id: str,
        sample_rate: float,
        publishers: list[Publisher] | None = None,
        **kwargs,
    ) -> None:
        """Initialize the module. One instrument is one DAQmx task.

        Args:
            name (str): Channel-name prefix for published data.
            device_id (str): NI device name, as shown in NI MAX (e.g. ``"cDAQ1Mod3"``).
            sample_rate (float): Rate at which the module samples every channel (Hz).
            publishers (list[Publisher] | None): Publishers that receive each `Measurement`.
            **kwargs: Default tags for every `Measurement`. See `Instrument`.

        Example::

            from instro.unstable.daq import DAQmxCounterInputModule

            module = DAQmxCounterInputModule(name="counter", device_id="cDAQ1Mod3", sample_rate=100.0)
            with module:
                module.configure_counter_input(
                    "FREQUENCY",
                    counter_source="cDAQ1Mod3/ctr0",
                    alias="speed",
                    range_min=2.0,
                    range_max=10_000.0,
                )
                module.start()
                measurement = module.read_counters()
                print(measurement.channel_data["counter.speed"], measurement.timestamps)
                module.stop()
        """
        super().__init__(name=name, publishers=publishers, **kwargs)
        self._device_id = device_id
        self._sample_rate = sample_rate
        self._ci_channels: dict[str, CounterInputChannel] = {}
        self._task: nidaqmx.Task | None = None
        self._sample_period_ns = 0
        self._next_timestamp = 0

    def open(self) -> None:
        """Verify that the module is connected. NI-DAQmx has no explicit connect.

        Raises:
            RuntimeError: The device is not connected.
        """
        from nidaqmx.system import System  # type: ignore[import-not-found]

        connected = [device.name for device in System.local().devices]
        if self._device_id not in connected:
            raise RuntimeError(f"Device {self._device_id} not found. Connected devices: {connected}.")

    def configure_counter_input(
        self,
        measurement: str | CounterMeasurement,
        counter_source: str,
        physical_channel: str | None = None,
        *,
        alias: str | None = None,
        edge_type: str | Edge = Edge.RISING,
        count_up: bool = True,
        initial_count: int = 0,
        range_min: float | None = None,
        range_max: float | None = None,
        measurement_method: str | CounterMeasurementMethod | None = None,
        threshold: float | None = None,
        hysteresis: float | None = None,
    ) -> None:
        """Define a counter input channel. All channels of one module must take the same measurement.

        Args:
            measurement (str | CounterMeasurement): ``PULSE_COUNT`` (counts), ``FREQUENCY`` (Hz),
                ``PERIOD`` (seconds), or ``PULSE_WIDTH`` (seconds).
            counter_source (str): Counter that takes the measurement (e.g. ``"cDAQ1Mod3/ctr0"``).
            physical_channel (str | None): PFI terminal the measured signal arrives on
                (e.g. ``"/cDAQ1Mod3/PFI0"``). ``None`` uses the DAQmx default terminal of the counter.
            alias (str | None): Friendly name; defaults to ``physical_channel``, then to ``counter_source``.
            edge_type (str | Edge): Edge the counter responds to. For ``PULSE_WIDTH``, the edge the pulse starts on.
            count_up (bool): ``PULSE_COUNT`` only. Count up from ``initial_count``. When ``False``, count down
                from it and continue below zero: 1, 0, -1.
            initial_count (int): ``PULSE_COUNT`` only. Count at the start of the acquisition (counts).
            range_min (float | None): Smallest value to expect (Hz or seconds). ``PULSE_COUNT`` has no range.
            range_max (float | None): Largest value to expect (Hz or seconds). ``PULSE_COUNT`` has no range.
            measurement_method (str | CounterMeasurementMethod | None): ``FREQUENCY`` and ``PERIOD`` only.
                ``None`` uses one counter and a constant timebase.
            threshold (float | None): Input voltage at which an edge is detected (V). ``None`` uses the
                DAQmx default. Not used for ``PULSE_WIDTH``.
            hysteresis (float | None): Hysteresis on the threshold (V). ``None`` uses the DAQmx default.
                Not used for ``PULSE_WIDTH``.

        Raises:
            RuntimeError: The acquisition is running.
            ValueError: The alias, the counter, or the terminal is in use, a name is a DAQmx range or list,
                ``initial_count`` does not fit the 32-bit counter (31 bits for a down-count), a range is
                missing, the measurement differs from the other channels, or ``physical_channel`` is not a
                PFI terminal on the device.
        """
        from nidaqmx.system import Device  # type: ignore[import-not-found]

        # Build the channel record.
        channel = CounterInputChannel(
            physical_channel=f"/{physical_channel.lstrip('/')}" if physical_channel else "",
            alias=alias or physical_channel or counter_source,
            direction=Direction.INPUT,
            edge_type=Edge(edge_type),
            measurement=CounterMeasurement(measurement),
            counter_source=counter_source,
            count_up=count_up,
            initial_count=initial_count,
            range_min=range_min,
            range_max=range_max,
            measurement_method=CounterMeasurementMethod(measurement_method) if measurement_method else None,
            threshold=threshold,
            hysteresis=hysteresis,
        )

        # Reject a channel that the shared task cannot hold.
        if self._task is not None:
            raise RuntimeError("The acquisition is running. Call stop() before you configure a channel.")
        if channel.alias in self._ci_channels:
            raise ValueError(f"Channel '{channel.alias}' is already configured.")
        for field, value in (("counter_source", counter_source), ("physical_channel", channel.physical_channel)):
            if ":" in value or "," in value:
                raise ValueError(
                    f"{field} must name a single channel. NI-DAQmx range and list syntax is not supported; "
                    f"configure each channel with its own call. Received {value}."
                )
        for existing in self._ci_channels.values():
            if existing.counter_source == counter_source:
                raise ValueError(f"Counter {counter_source} is already in use by channel '{existing.alias}'.")
            if channel.physical_channel and existing.physical_channel == channel.physical_channel:
                raise ValueError(
                    f"Terminal {channel.physical_channel} is already in use by channel '{existing.alias}'."
                )
        if not 0 <= initial_count < (2**32 if count_up else 2**31):
            raise ValueError(f"initial_count must be from 0 to {2**32 - 1}, or to {2**31 - 1} for a down-count.")
        if channel.measurement is not CounterMeasurement.PULSE_COUNT and (range_min is None or range_max is None):
            raise ValueError(f"range_min and range_max are required for a {channel.measurement.value} channel.")
        if any(existing.measurement is not channel.measurement for existing in self._ci_channels.values()):
            raise ValueError(
                f"Channel '{channel.alias}' measures {channel.measurement.value}, but this module already holds "
                "another measurement. One module is one DAQmx task, and the task reads one measurement type."
            )

        # Reject a terminal that the device does not have. DAQmx does not relate a port/line to its PFI.
        pfi_terminals = [terminal for terminal in Device(self._device_id).terminals if "/PFI" in terminal]
        if channel.physical_channel and channel.physical_channel not in pfi_terminals:
            raise ValueError(f"{channel.physical_channel} is not a PFI terminal. Available: {pfi_terminals}.")

        # Record the channel. start() adds it to the task.
        self._ci_channels[channel.alias] = channel
        logger.info("Configured counter input '%s' on module '%s'", channel.alias, self.name)

    def start(self) -> None:
        """Start the task and the buffered acquisition of every channel at the sample rate.

        Raises:
            RuntimeError: The acquisition is already running, or no channel is configured.
        """
        import nidaqmx  # type: ignore[import-not-found]
        from nidaqmx.constants import (  # type: ignore[import-not-found]
            AcquisitionType,
            CountDirection,
            CounterFrequencyMethod,
        )

        # Reject a start that has no channels or that would open a second task on the module.
        if self._task is not None:
            raise RuntimeError("Already running. Call stop() before starting again.")
        if not self._ci_channels:
            raise RuntimeError("No counter input channel is configured. Configure one before calling start().")

        task = nidaqmx.Task()
        try:
            # Add every channel to the one task.
            for channel in self._ci_channels.values():
                edge = nidaqmx.constants.Edge[channel.edge_type.name]
                method = CounterFrequencyMethod[
                    (channel.measurement_method or CounterMeasurementMethod.LOW_FREQUENCY_1_COUNTER).name
                ]
                match channel.measurement:
                    case CounterMeasurement.PULSE_COUNT:
                        ci_channel = task.ci_channels.add_ci_count_edges_chan(
                            counter=channel.counter_source,
                            edge=edge,
                            initial_count=channel.initial_count,
                            count_direction=CountDirection.COUNT_UP if channel.count_up else CountDirection.COUNT_DOWN,
                        )
                        if channel.physical_channel:
                            ci_channel.ci_count_edges_term = channel.physical_channel
                        if channel.threshold is not None:
                            ci_channel.ci_count_edges_thresh_voltage = channel.threshold
                        if channel.hysteresis is not None:
                            ci_channel.ci_count_edges_hyst = channel.hysteresis
                    case CounterMeasurement.FREQUENCY:
                        ci_channel = task.ci_channels.add_ci_freq_chan(
                            counter=channel.counter_source,
                            min_val=channel.range_min,
                            max_val=channel.range_max,
                            edge=edge,
                            meas_method=method,
                        )
                        if channel.physical_channel:
                            ci_channel.ci_freq_term = channel.physical_channel
                        if channel.threshold is not None:
                            ci_channel.ci_freq_thresh_voltage = channel.threshold
                        if channel.hysteresis is not None:
                            ci_channel.ci_freq_hyst = channel.hysteresis
                    case CounterMeasurement.PERIOD:
                        ci_channel = task.ci_channels.add_ci_period_chan(
                            counter=channel.counter_source,
                            min_val=channel.range_min,
                            max_val=channel.range_max,
                            edge=edge,
                            meas_method=method,
                        )
                        if channel.physical_channel:
                            ci_channel.ci_period_term = channel.physical_channel
                        if channel.threshold is not None:
                            ci_channel.ci_period_thresh_voltage = channel.threshold
                        if channel.hysteresis is not None:
                            ci_channel.ci_period_hyst = channel.hysteresis
                    case CounterMeasurement.PULSE_WIDTH:
                        ci_channel = task.ci_channels.add_ci_pulse_width_chan(
                            counter=channel.counter_source,
                            min_val=channel.range_min,
                            max_val=channel.range_max,
                            starting_edge=edge,
                        )
                        if channel.physical_channel:
                            ci_channel.ci_pulse_width_term = channel.physical_channel

            # Sample every channel into the hardware buffer at the sample rate until stop().
            task.timing.cfg_samp_clk_timing(rate=self._sample_rate, sample_mode=AcquisitionType.CONTINUOUS)
            task.start()
            started_at = time.time_ns()
        except Exception:
            # A task that stays open would hold the module's counters.
            task.close()
            raise

        # Keep the task, the start time, and the rate the hardware gave. They set every timestamp.
        self._task = task
        self._sample_period_ns = round(1e9 / task.timing.samp_clk_rate)
        self._next_timestamp = started_at
        logger.info("Started counter module '%s' at %s Hz", self.name, task.timing.samp_clk_rate)

    def stop(self) -> None:
        """Stop the acquisition and release the module. The configured channels stay for the next ``start()``."""
        if self._task is not None:
            self._task.close()
            self._task = None

    @publish_measurement
    def read_counters(self, **kwargs) -> Measurement:
        """Read every sample that the hardware buffer holds, for every configured channel.

        Args:
            **kwargs: Tags added to this `Measurement`.

        Returns:
            Measurement: ``channel_data`` maps ``"<name>.<alias>"`` to that channel's samples (counts, Hz,
            or seconds), and ``timestamps`` has one entry per sample, spaced by the sample period from the time
            of ``start()`` (ns since the Unix epoch). Both are empty when the buffer holds no new samples.

        Raises:
            RuntimeError: The acquisition is not running.
        """
        from nidaqmx.constants import READ_ALL_AVAILABLE  # type: ignore[import-not-found]

        # Reject a read with no acquisition.
        if self._task is None:
            raise RuntimeError("No active acquisition. Call start() before reading.")

        # Drain the buffer. DAQmx returns one list for one channel and a list per channel for several.
        data = self._task.read(number_of_samples_per_channel=READ_ALL_AVAILABLE)
        samples = [data] if len(self._ci_channels) == 1 else data
        length = len(samples[0])

        # Stamp the samples. The first sample is at the time of start(); each later sample is one period on.
        timestamps = [self._next_timestamp + i * self._sample_period_ns for i in range(length)]
        self._next_timestamp += self._sample_period_ns * length

        # Make a down-count signed. The 32-bit counter wraps from 0 to 4294967295.
        for channel, values in zip(self._ci_channels.values(), samples):
            if channel.measurement is CounterMeasurement.PULSE_COUNT and not channel.count_up:
                values[:] = [value - 2**32 if value > 2**31 else value for value in values]

        return Measurement(
            channel_data={
                f"{self.name}.{alias}": [float(value) for value in values]
                for alias, values in zip(self._ci_channels, samples)
            },
            timestamps=timestamps,
            tags={**self.default_tags, **kwargs},
        )
