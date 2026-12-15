"""Counter inputs on `InstroDAQ`: a driver base that holds counter channels, and ``CounterDAQ``.

``CounterDAQ`` is instro's ``InstroDAQ`` with counter inputs added. Without counter inputs it behaves
exactly as ``InstroDAQ``. With them:

- ``start()`` starts the driver's counter tasks, and with ``background=True`` the daemon reads every
  counter at the software-timed rate (1 Hz when none is configured).
- ``stop()`` stops the driver, whatever the timing mode.
- ``read()`` / ``read_batch()`` also read counter aliases, and ``read_counters()`` reads every counter once.
"""

import logging
import time
from types import MappingProxyType
from typing import Mapping

from instro.daq import DAQDriverBase, InstroDAQ
from instro.daq.daq import _coerce_enum
from instro.daq.types import DAQChannel, Direction
from instro.lib import Instrument, Measurement
from instro.lib.instrument import publish_measurement
from instro.unstable.daq.types import CounterInputChannel, CounterMeasurement, CounterMeasurementMethod, Edge

logger = logging.getLogger(__name__)

__all__ = ["CounterDAQ", "CounterDAQDriverBase"]


class CounterDAQDriverBase(DAQDriverBase):
    """``DAQDriverBase`` with counter input channels. Drivers that support counters extend this.

    A driver records each configured channel with ``self._ci_channels[channel.alias] = channel``.
    """

    _ci_channels: dict[str, CounterInputChannel]

    def __init__(self) -> None:
        super().__init__()
        self._ci_channels = {}

    @property
    def channels(self) -> tuple[DAQChannel, ...]:
        """Frozen snapshot of all configured AI/AO/DI/DO/CI channels (excludes relays)."""
        return (*super().channels, *self._ci_channels.values())

    @property
    def ci_channels(self) -> Mapping[str, CounterInputChannel]:
        """Frozen snapshot of configured counter input channels, keyed by alias."""
        return MappingProxyType(dict(self._ci_channels))

    # ========  Counter Channels  ===========

    def configure_ci_channel(self, channel: CounterInputChannel):
        """Register a counter input channel. Override if the driver supports counter input."""
        raise NotImplementedError("Counter input has not been configured for this driver")

    def read_counters(self) -> list[float]:
        """Read every configured counter input once (counts, Hz, or seconds), in configuration order. Override if supported."""
        raise NotImplementedError("Counter input has not been configured for this driver")


class CounterDAQ(InstroDAQ):
    """``InstroDAQ`` with counter inputs. Give it a ``CounterDAQDriverBase`` driver."""

    _driver: CounterDAQDriverBase

    @property
    def ci_channels(self) -> Mapping[str, CounterInputChannel]:
        """Frozen snapshot of configured counter input channels, keyed by alias."""
        return self._driver.ci_channels

    def start(self, background: bool = True, **kwargs):
        """Start acquisition. With counter inputs configured, start the driver's counter tasks.

        With counter inputs configured, ``start()`` starts the driver's counter tasks, and the daemon
        reads every counter at the software-timed rate (1 Hz when none is configured). With
        ``background=False`` no daemon runs; read the counters yourself with ``read()``.
        Without counter inputs this is ``InstroDAQ.start()``.

        Args:
            background: When True (default), spin the daemon thread that reads the counters.
            **kwargs: passed to the driver's ``start()``.
        """
        if not self.ci_channels:
            return super().start(background=background, **kwargs)
        self._require_open()
        # Counter inputs measure in hardware from start() to stop(); software only paces the reads.
        self._driver.start(**kwargs)
        self._running = True
        if background:
            if not self.is_sw_timing_configured:
                self.configure_ai_sw_sample_rate(sample_rate=self.DEFAULT_SW_SAMPLE_RATE)
            self._define_background_daemon()
            Instrument.start(self)

    def stop(self, **kwargs):
        """Stop the background daemon and the driver. Counter inputs started the driver, whatever the timing mode."""
        if not self.ci_channels:
            return super().stop(**kwargs)
        Instrument.stop(self)
        # Instrument.stop() joined the daemon, so wake readers parked for an acquisition that won't come.
        with self._acquisition_ready:
            self._acquisition_ready.notify_all()
        # Skip the device stop when not open; close() routes through here.
        if not self._is_open:
            return
        channel_type = kwargs.pop("channel_type", None)
        self._driver.stop(channel_type=channel_type, **kwargs)
        self._running = False

    def _reject_duplicate_channel(self, alias: str) -> None:
        """Raise if ``alias`` is already configured on the driver, naming a counter input as one."""
        for existing in self._driver.channels:
            if existing.alias == alias and isinstance(existing, CounterInputChannel):
                raise ValueError(
                    f"channel '{alias}' is already configured "
                    f"(counter_input on {existing.physical_channel}); remove it before reconfiguring."
                )
        super()._reject_duplicate_channel(alias)

    # ========  Counter Channels  ===========

    def configure_pulse_count_counter_input(
        self,
        physical_channel: str,
        *,
        edge_type: str | Edge = Edge.RISING,
        count_up: bool = True,
        counter_source: str | None = None,
        threshold: float | None = None,
        hysteresis: float | None = None,
        alias: str | None = None,
    ):
        """Configure a counter input channel that counts edges, reported in counts.

        Args:
            physical_channel: Terminal the measured signal arrives on (e.g. ``"/Dev1/PFI8"`` on NI).
            edge_type: Edge the counter responds to.
            count_up: Count up from zero; count down when ``False``.
            counter_source: Counter that takes the measurement (e.g. ``"Dev1/ctr0"``); required on NI.
            threshold: Input voltage at which an edge is detected (volts). ``None`` uses the driver default.
            hysteresis: Hysteresis on the input threshold (volts): the signal must go back past the threshold
                by this amount before the next edge is detected. ``None`` uses the driver default.
            alias: Friendly name; defaults to ``physical_channel``.
        """
        self._configure_counter_input(
            CounterMeasurement.PULSE_COUNT,
            physical_channel,
            edge_type,
            counter_source,
            alias,
            count_up=count_up,
            threshold=threshold,
            hysteresis=hysteresis,
        )

    def configure_frequency_counter_input(
        self,
        physical_channel: str,
        *,
        edge_type: str | Edge = Edge.RISING,
        counter_source: str | None = None,
        range_min: float = 2.0,
        range_max: float = 100.0,
        measurement_method: str | CounterMeasurementMethod | None = None,
        threshold: float | None = None,
        hysteresis: float | None = None,
        alias: str | None = None,
    ):
        """Configure a counter input channel that measures frequency, reported in Hz.

        Args:
            physical_channel: Terminal the measured signal arrives on (e.g. ``"/Dev1/PFI8"`` on NI).
            edge_type: Edge the counter responds to.
            counter_source: Counter that takes the measurement (e.g. ``"Dev1/ctr0"``); required on NI.
            range_min: Smallest value to expect (Hz).
            range_max: Largest value to expect (Hz).
            measurement_method: How the counter measures the signal (e.g. ``"DYNAMIC_AVERAGING"``); ``None``
                uses the driver default. The device decides which methods it supports.
            threshold: Input voltage at which an edge is detected (volts). ``None`` uses the driver default.
            hysteresis: Hysteresis on the input threshold (volts): the signal must go back past the threshold
                by this amount before the next edge is detected. ``None`` uses the driver default.
            alias: Friendly name; defaults to ``physical_channel``.
        """
        self._configure_counter_input(
            CounterMeasurement.FREQUENCY,
            physical_channel,
            edge_type,
            counter_source,
            alias,
            range_min=range_min,
            range_max=range_max,
            measurement_method=measurement_method,
            threshold=threshold,
            hysteresis=hysteresis,
        )

    def configure_period_counter_input(
        self,
        physical_channel: str,
        *,
        edge_type: str | Edge = Edge.RISING,
        counter_source: str | None = None,
        range_min: float = 1e-6,
        range_max: float = 0.1,
        measurement_method: str | CounterMeasurementMethod | None = None,
        threshold: float | None = None,
        hysteresis: float | None = None,
        alias: str | None = None,
    ):
        """Configure a counter input channel that measures period, reported in seconds.

        Args:
            physical_channel: Terminal the measured signal arrives on (e.g. ``"/Dev1/PFI8"`` on NI).
            edge_type: Edge the counter responds to.
            counter_source: Counter that takes the measurement (e.g. ``"Dev1/ctr0"``); required on NI.
            range_min: Smallest value to expect (seconds).
            range_max: Largest value to expect (seconds).
            measurement_method: How the counter measures the signal (e.g. ``"DYNAMIC_AVERAGING"``); ``None``
                uses the driver default. The device decides which methods it supports.
            threshold: Input voltage at which an edge is detected (volts). ``None`` uses the driver default.
            hysteresis: Hysteresis on the input threshold (volts): the signal must go back past the threshold
                by this amount before the next edge is detected. ``None`` uses the driver default.
            alias: Friendly name; defaults to ``physical_channel``.
        """
        self._configure_counter_input(
            CounterMeasurement.PERIOD,
            physical_channel,
            edge_type,
            counter_source,
            alias,
            range_min=range_min,
            range_max=range_max,
            measurement_method=measurement_method,
            threshold=threshold,
            hysteresis=hysteresis,
        )

    def configure_pulse_width_counter_input(
        self,
        physical_channel: str,
        *,
        edge_type: str | Edge = Edge.RISING,
        counter_source: str | None = None,
        range_min: float = 1e-6,
        range_max: float = 0.1,
        alias: str | None = None,
    ):
        """Configure a counter input channel that measures pulse width, reported in seconds.

        Args:
            physical_channel: Terminal the measured signal arrives on (e.g. ``"/Dev1/PFI8"`` on NI).
            edge_type: Edge the pulse starts on.
            counter_source: Counter that takes the measurement (e.g. ``"Dev1/ctr0"``); required on NI.
            range_min: Smallest value to expect (seconds).
            range_max: Largest value to expect (seconds).
            alias: Friendly name; defaults to ``physical_channel``.
        """
        self._configure_counter_input(
            CounterMeasurement.PULSE_WIDTH,
            physical_channel,
            edge_type,
            counter_source,
            alias,
            range_min=range_min,
            range_max=range_max,
        )

    def _configure_counter_input(
        self,
        measurement: CounterMeasurement,
        physical_channel: str,
        edge_type: str | Edge,
        counter_source: str | None,
        alias: str | None,
        count_up: bool = True,
        range_min: float | None = None,
        range_max: float | None = None,
        measurement_method: str | CounterMeasurementMethod | None = None,
        threshold: float | None = None,
        hysteresis: float | None = None,
    ):
        """Validate, build, and register one counter input channel for the ``configure_*_counter_input`` methods."""
        self._require_open()
        edge_type = _coerce_enum(edge_type, Edge, "edge_type")
        if measurement_method is not None:
            measurement_method = _coerce_enum(measurement_method, CounterMeasurementMethod, "measurement_method")
        alias = alias if alias else physical_channel
        # Channel validation
        self._reject_duplicate_channel(alias)
        self._verify_not_running(alias)
        channel = CounterInputChannel(
            physical_channel=physical_channel,
            alias=alias,
            direction=Direction.INPUT,
            edge_type=edge_type,
            measurement=measurement,
            counter_source=counter_source,
            count_up=count_up,
            range_min=range_min,
            range_max=range_max,
            measurement_method=measurement_method,
            threshold=threshold,
            hysteresis=hysteresis,
        )
        self._driver.configure_ci_channel(channel)
        logger.info(
            "Configured %s counter input channel '%s' (%s) on DAQ '%s'",
            measurement.value.lower(),
            alias,
            physical_channel,
            self.name,
        )

    # ========  DAQ Reads  ===========

    def read_batch(
        self,
        channels: list[str] | None = None,
        **kwargs,
    ) -> dict[str, Measurement]:
        """Read AI/DI/CI channels by alias (``None`` = all inputs); returns ``{alias: Measurement}``.

        AI and DI channels read as in ``InstroDAQ.read_batch()``. Counters read per channel, from
        ``read_counters()`` or from the daemon while it runs.
        """
        ci = self.ci_channels
        if not ci:
            return super().read_batch(channels, **kwargs)
        self._require_open()
        ai, di = self.ai_channels, self.di_channels
        daemon_running = bool(self._background_thread and self._background_thread.is_alive())

        if channels is None:
            aliases = [*ai, *di, *ci]
        elif unknown := [a for a in channels if a not in ai and a not in di and a not in ci]:
            raise KeyError(f"Input channel(s) {unknown} not configured. Configured input channels: {[*ai, *di, *ci]}.")
        else:
            aliases = list(channels)

        # Analog and digital pass
        other_aliases = [alias for alias in aliases if alias not in ci]
        measurements = super().read_batch(other_aliases, **kwargs) if other_aliases else {}

        # Counter pass
        counter_aliases = [alias for alias in aliases if alias in ci]
        if counter_aliases:
            source = self._wait_for_acquisition()[0] if daemon_running else self.read_counters(**kwargs)
            for alias in counter_aliases:
                key = f"{self.name}.{alias}"
                measurements[alias] = Measurement({key: source.channel_data[key]}, source.timestamps, source.tags)

        return {alias: measurements[alias] for alias in aliases}

    @publish_measurement
    def read_counters(self, **kwargs) -> Measurement:
        """Read every counter input in one driver read; the values share one timestamp. Call ``start()`` first."""
        self._require_open()
        values = self._driver.read_counters()
        timestamp = time.time_ns()
        return Measurement(
            channel_data={f"{self.name}.{alias}": [value] for alias, value in zip(self.ci_channels, values)},
            timestamps=[timestamp],
            tags={**self.default_tags, **kwargs},
        )

    # ========  Background Daemon Management  ===========

    def _define_background_daemon(self):
        """Register the AI fetch when AI channels exist, and the counter read when counter inputs exist."""
        super()._define_background_daemon()
        registered = [method for method, _, _ in self._background_methods]
        if self.ci_channels and self._daemon_counter_read not in registered:
            self.add_background_daemon_function(self._daemon_counter_read)

    def _daemon_counter_read(self):
        """Read every counter input, then hand the whole acquisition to waiting readers."""
        measurements = [self.read_counters()]
        with self._acquisition_ready:
            self._acquisition = measurements
            self._acquisition_count += 1
            self._acquisition_ready.notify_all()
