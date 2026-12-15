"""NI-DAQmx counter input driver. Needs the ``nidaq`` extra: ``pip install 'instro-unstable[nidaq]'``."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any, Mapping

from instro.daq.types import (
    AnalogVoltageChannel,
    DAQChannel,
    DigitalChannel,
    HWTimingConfig,
    Logic,
)
from instro.lib import Measurement
from instro.unstable.daq.counter_daq import CounterDAQDriverBase
from instro.unstable.daq.types import CounterInputChannel, CounterMeasurement, CounterMeasurementMethod

if TYPE_CHECKING:
    import nidaqmx  # type: ignore[import-not-found]

_COUNTER_ONLY = "NIDAQCounterDriver supports counter inputs only. Use NIDAQDriver for analog and digital channels."


class NIDAQCounterDriver(CounterDAQDriverBase):
    """NI-DAQmx counter input driver: one DAQmx task that holds every counter channel of this driver."""

    def __init__(self, device_id: str):
        """Initialize the driver. One driver is one DAQmx task, so give each ``InstroDAQ`` its own driver.

        Args:
            device_id: NI device name, as shown in NI MAX (e.g. ``"cDAQ1Mod1"``)::

                from instro.unstable.daq import CounterDAQ
                from instro.unstable.daq.drivers import NIDAQCounterDriver

                daq = CounterDAQ(name="counter", driver=NIDAQCounterDriver(device_id="cDAQ1Mod1"))
                with daq:
                    daq.configure_frequency_counter_input(
                        physical_channel="/cDAQ1Mod1/PFI0",
                        counter_source="cDAQ1Mod1/ctr0",
                        alias="rpm",
                        range_min=2.0,
                        range_max=1000.0,
                    )
                    daq.start()
                    print(daq.read("rpm").latest)
                    daq.stop()
        """
        super().__init__()
        self._device_id = device_id
        # One task for every channel: some counter modules (e.g. the NI 9326) permit only one task per module.
        self._task: nidaqmx.Task | None = None
        self._running = False

    def open(self):
        """NI-DAQmx has no explicit connect — verifies the device is present in ``niSystem.local()``."""
        from nidaqmx.system import System as niSystem  # type: ignore[import-not-found]

        connected = [dev.name for dev in niSystem.local().devices]
        if self._device_id not in connected:
            tools = "NI MAX or the NI Hardware Configuration Utility"
            if connected:
                detail = f"Connected devices: {connected}. Confirm the intended device's name in {tools}."
            else:
                detail = (
                    "No NI devices are connected; check the hardware connection and NI-DAQmx installation, "
                    f"then confirm the device appears in {tools}."
                )
            raise RuntimeError(f"Device {self._device_id} not found. {detail}")

    def close(self):
        """Close the DAQmx task. The configured channels stay, and the next ``start()`` builds the task again."""
        self._close_task()
        self._running = False

    def _close_task(self):
        if self._task is not None:
            try:
                self._task.close()
            except Exception:
                pass
            self._task = None

    def start(self, **kwargs):
        """Start the counter task. Counting and measuring begin here."""
        if self._running:
            raise RuntimeError("Already running. Call stop() before starting again.")
        if not self._ci_channels:
            raise RuntimeError("No counter input channel has been configured. Configure one prior to calling start.")
        # close() and a failed configure leave no task, so build it again from the recorded channels.
        task = self._task or self._build_task(list(self._ci_channels.values()))
        task.start()
        self._running = True

    def stop(self, **kwargs):
        """Stop the counter task. The task keeps its reservation and can be started again."""
        self._running = False
        if self._task is not None:
            self._task.stop()

    @staticmethod
    def _validate_pfi_string(physical_channel: str) -> str:
        """Return ``physical_channel`` in the ``/DevN/PFIn`` form DAQmx wants, checked against the device's terminals."""
        # DAQmx does not expose a port/line -> PFI mapping, so the terminal has to be named as a PFI.
        name = physical_channel.lstrip("/")
        if "PFI" not in name:
            raise ValueError(
                f"physical_channel must name a PFI terminal, e.g. '/Dev1/PFI0'. Received {physical_channel}. "
                "DAQmx does not relate a digital port/line to the terminal that shares its pin."
            )
        from nidaqmx.system import Device  # type: ignore[import-not-found]

        terminal = f"/{name}"
        device = Device(name.split("/")[0])
        pfi_terminals = [candidate for candidate in device.terminals if "/PFI" in candidate]
        if terminal not in pfi_terminals:
            raise ValueError(f"{terminal} is not a terminal on {device.name}. Available: {pfi_terminals}.")
        return terminal

    def configure_ci_channel(self, channel: CounterInputChannel):
        """Add a counter input on counter ``counter_source``, measuring the signal on ``physical_channel``."""
        # Validate the counter, the terminal the measured signal arrives on, the range, and the measurement.
        if not channel.counter_source:
            raise ValueError(
                f"counter_source is required for channel '{channel.alias}'. It names the NI counter that "
                "takes the measurement, e.g. 'Dev1/ctr0'."
            )
        for field in ("counter_source", "physical_channel"):
            value = getattr(channel, field)
            if ":" in value or "," in value:
                raise ValueError(
                    f"{field} must name a single channel. NI-DAQmx range and list syntax is not supported; "
                    f"configure each channel with its own call. Received {value}."
                )
        measurement = channel.measurement
        if measurement is not CounterMeasurement.PULSE_COUNT and (
            channel.range_min is None or channel.range_max is None
        ):
            raise ValueError(f"range_min and range_max are required for {measurement.value} channel '{channel.alias}'.")
        if any(existing.measurement is not measurement for existing in self._ci_channels.values()):
            raise ValueError(
                f"Channel '{channel.alias}' measures {measurement.value}, but this driver already holds another "
                "measurement. One driver is one DAQmx task, and the task reads one measurement type."
            )
        self._validate_pfi_string(channel.physical_channel)

        # Build the task again with the new channel. A DAQmx error then leaves the recorded channels as they were.
        self._build_task([*self._ci_channels.values(), channel])
        self._ci_channels[channel.alias] = channel

    def _build_task(self, channels: list[CounterInputChannel]) -> nidaqmx.Task:
        """Replace the task with a reserved one that holds ``channels``."""
        import nidaqmx  # type: ignore[import-not-found]
        from nidaqmx.constants import (  # type: ignore[import-not-found]
            CountDirection,
            CounterFrequencyMethod,
            TaskMode,
        )

        # DAQmx cannot remove a channel from a task, so each change starts from an empty task.
        self._close_task()
        task = nidaqmx.Task()
        try:
            for channel in channels:
                terminal = f"/{channel.physical_channel.lstrip('/')}"
                edge = nidaqmx.constants.Edge[channel.edge_type.name]
                # Member names are identical. Without a method, DAQmx uses one counter and a constant timebase.
                method = CounterFrequencyMethod[
                    (channel.measurement_method or CounterMeasurementMethod.LOW_FREQUENCY_1_COUNTER).name
                ]
                match channel.measurement:
                    case CounterMeasurement.PULSE_COUNT:
                        ci_channel = task.ci_channels.add_ci_count_edges_chan(
                            counter=channel.counter_source,
                            edge=edge,
                            count_direction=CountDirection.COUNT_UP if channel.count_up else CountDirection.COUNT_DOWN,
                        )
                        ci_channel.ci_count_edges_term = terminal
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
                        ci_channel.ci_freq_term = terminal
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
                        ci_channel.ci_period_term = terminal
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
                        ci_channel.ci_pulse_width_term = terminal

            # Reserve now so a counter or terminal conflict fails at configure time, not at start().
            task.control(TaskMode.TASK_RESERVE)
        except Exception:
            # A task that stays open would hold its counters.
            try:
                task.close()
            except Exception:
                pass
            raise
        self._task = task
        return task

    def read_counters(self) -> list[float]:
        """Read every counter channel once (counts, Hz, or seconds), in configuration order."""
        # A read on a stopped task auto-starts and auto-stops it, which resets an edge count.
        if not self._running or self._task is None:
            raise RuntimeError("No active counter task. Call start() before reading.")
        data = self._task.read()
        # DAQmx returns a scalar for one channel and a list for several.
        return [float(value) for value in (data if isinstance(data, list) else [data])]

    # ========  Unsupported: counter inputs only  ===========

    def configure_ai_voltage_channel(self, channel: AnalogVoltageChannel):
        raise NotImplementedError(_COUNTER_ONLY)

    def configure_di_line_channel(
        self, physical_channel: str, logic: Logic, logic_level: float | None = None, alias: str | None = None
    ):
        raise NotImplementedError(_COUNTER_ONLY)

    def configure_do_line_channel(
        self, physical_channel: str, logic: Logic, logic_level: float | None = None, alias: str | None = None
    ):
        raise NotImplementedError(_COUNTER_ONLY)

    def configure_ai_hw_timing(self, hw_timing_config: HWTimingConfig):
        raise NotImplementedError(_COUNTER_ONLY)

    def read_analog(self) -> Any:
        raise NotImplementedError(_COUNTER_ONLY)

    def fetch_analog(self) -> Any:
        raise NotImplementedError(_COUNTER_ONLY)

    def read_digital_line(self, channel: DigitalChannel) -> int:
        raise NotImplementedError(_COUNTER_ONLY)

    def read_digital_port(self, channel: DigitalChannel) -> int:
        raise NotImplementedError(_COUNTER_ONLY)

    def _read_to_measurements(
        self,
        response: Any,
        channel_list: Mapping[str, DAQChannel],
        daq_name: str,
        default_tags: dict[str, str],
        **kwargs,
    ) -> list[Measurement]:
        raise NotImplementedError(_COUNTER_ONLY)

    def write_digital_line(self, channel: DigitalChannel, data: int):
        raise NotImplementedError(_COUNTER_ONLY)

    def write_digital_port(self, channel: DigitalChannel, data: int):
        raise NotImplementedError(_COUNTER_ONLY)
