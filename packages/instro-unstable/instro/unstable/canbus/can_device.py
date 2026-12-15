"""DBC-driven CAN client (``CanDevice``). Signals are described by a DBC file and carried on `CanTransport`."""

from __future__ import annotations

import collections
import dataclasses
import difflib
import logging
import threading
import time
from pathlib import Path
from typing import cast

import can
import cantools
from cantools import j1939
from cantools.database.can import Message, Signal

from instro.lib import Command, Instrument, Measurement
from instro.lib.instrument import publish_command, publish_measurement
from instro.lib.publishers import Publisher
from instro.lib.types import DeviceInfo
from instro.unstable.transports.can import CanPeriodicSend, CanSubscription, CanTransport

from .types import CanConnectionInfo, CanDeviceConfig

logger = logging.getLogger(__name__)

# An adapter timestamp past this (the year 2001) is Unix time. A device counter starts at power-up and cannot reach it.
UNIX_TIME_MIN_S = 1e9

# A J1939 frame ID without its 3 priority bits: the PGN, destination, and source address.
J1939_ID_MASK = 0x03FFFFFF

# Default number of frames kept for the next poll(); past the limit the oldest are dropped.
DEFAULT_UNPUBLISHED_FRAME_LIMIT = 10_000


@dataclasses.dataclass(frozen=True)
class _ReceivedFrame:
    """One decoded frame.

    ``timestamp`` is the adapter's receive time when the adapter reports Unix time (Vector
    adapters do, through python-can). Otherwise it is host time when this device drained
    the frame from the bus, which can be up to one drain interval after it arrived (gs_usb
    reports a device microsecond counter, or 0).
    """

    message: str  # DBC message name
    values: dict[str, float]  # physical values by signal name
    labels: dict[str, str]  # value-table labels by signal name, for the values the DBC names
    timestamp: int  # ns since the Unix epoch


class CanDevice(Instrument):
    """DBC-driven CAN client. Reads and writes DBC signals by name.

    Each input and output signal has a name. By default every DBC signal is available under its
    DBC name, ``"Message.signal"``. Define names with ``define_input_signal()`` and
    ``define_output_signal()``, or ``input_signals`` and ``output_signals`` in the config; after
    that, only the defined signals of that direction are read, written, and published.
    """

    def __init__(
        self,
        config: CanDeviceConfig | dict | Path | str | None = None,
        connection: CanTransport | dict | None = None,
        name: str | None = None,
        publishers: list[Publisher] | None = None,
        autostart: bool = False,
        *,
        dbc: Path | str | None = None,
        node: str | None = None,
        unpublished_frame_limit: int = DEFAULT_UNPUBLISHED_FRAME_LIMIT,
        **kwargs,
    ) -> None:
        """Initialize a CanDevice.

        Args:
            config (CanDeviceConfig | dict | Path | str | None): A ``CanDeviceConfig``, a dict
                (validated via Pydantic), or a path to a JSON config. Give this or ``dbc``, not both.
            connection (CanTransport | dict | None): Overrides ``config.connection``. Pass a
                ``CanTransport`` to share one adapter between several devices, or a dict of
                ``CanConnectionInfo`` fields to build a private one. Required with ``dbc``, or
                if the config has no ``connection`` section.
            name (str | None): Channel-name prefix; falls back to ``config.device.name``, or to
                the DBC file name without its suffix when ``dbc`` is given.
            publishers (list[Publisher] | None): Publishers that receive emitted Measurement/Command data.
            autostart (bool): When True, open the bus and start the background daemon, which runs
                ``poll()`` every ``timing.poll_interval`` seconds.
            dbc (Path | str | None): Path to a DBC file, in place of ``config``. Every message in
                it can be received and sent, and the poll interval is the ``TimingConfig`` default.
            node (str | None): With ``dbc``, the DBC node this device acts as. It can send only the
                messages that node transmits, and it receives the others. With ``config``, set
                ``node`` in the config.
            unpublished_frame_limit (int): Most frames kept between two ``poll()`` calls. Past it,
                the oldest frames are dropped and never published.
            **kwargs (str): Default tags applied to every emitted Measurement/Command.

        Raises:
            ValueError: Both or neither of ``config`` and ``dbc`` given, ``node`` given with
                ``config`` or not in the DBC, ``unpublished_frame_limit`` less than 1, or no
                connection in the arguments or the config.

        Example:
            >>> bus = CanDevice(
            ...     dbc="vehicle.dbc",
            ...     connection={"interface": "vector", "serial": 12345, "channel": 0, "bitrate": 500_000},
            ...     autostart=True,
            ... )
            >>> bus.define_input_signal("pack_voltage", "BMS_Status.pack_voltage")
            >>> bus.define_output_signal("torque", "Motor_Command.torque_request")
            >>> bus.define_output_signal("enable", "Motor_Command.enable")
            >>> bus.send({"torque": 5.0, "enable": 1})
            >>> bus.start_periodic("enable", period=0.02)
            >>> bus.read("pack_voltage").latest
            400.0
            >>> bus.close()
        """
        if (config is None) == (dbc is None):
            raise ValueError("Give exactly one of 'config' or 'dbc'.")
        if config is not None and node is not None:
            raise ValueError("Give 'node' with 'dbc', or set 'node' in the config.")
        if unpublished_frame_limit < 1:
            raise ValueError(f"'unpublished_frame_limit' must be at least 1, got {unpublished_frame_limit}.")
        if isinstance(config, CanDeviceConfig):
            self._config = config
        elif isinstance(config, dict):
            self._config = CanDeviceConfig.model_validate(config)
        elif config is not None:
            self._config = CanDeviceConfig.from_json(config)
        elif dbc is not None:
            self._config = CanDeviceConfig(device=DeviceInfo(name=name or Path(dbc).stem), dbc=Path(dbc), node=node)

        super().__init__(name=name or self._config.device.name, publishers=publishers, **kwargs)

        self._transport = _resolve_connection(connection, self._config)
        self._subscription: CanSubscription | None = None

        self._rx_messages_by_frame_id = {(m.frame_id, m.is_extended_frame): m for m in self._config.rx_dbc_messages}
        # A J1939 message also matches at any priority, and on its PGN alone (any source address and destination)
        # when no other rx message has that PGN.
        j1939_messages = [m for m in self._config.rx_dbc_messages if m.protocol == "j1939"]
        pgns = [j1939.pgn_from_frame_id(m.frame_id) for m in j1939_messages]
        self._rx_j1939_by_id = {m.frame_id & J1939_ID_MASK: m for m in j1939_messages}
        self._rx_j1939_by_pgn = {pgn: m for pgn, m in zip(pgns, j1939_messages) if pgns.count(pgn) == 1}
        # The frame ID each tx message is sent with; a J1939 message carries the configured source address.
        source_address = self._config.j1939_source_address
        self._tx_frame_ids = {
            m.name: m.frame_id
            if source_address is None or m.protocol != "j1939"
            else (m.frame_id & ~0xFF) | source_address
            for m in self._config.tx_dbc_messages
        }
        self._tx_messages_by_name = {m.name: m for m in self._config.tx_dbc_messages}

        # The last value written to every tx signal; a frame carries all of its message's signals. Set by open().
        self._tx_values: dict[str, dict[str, float | str]] = {}

        # The background daemon and the caller both drain and send, so this state is locked.
        self._lock = threading.Lock()
        self._latest: dict[str, tuple[float, int]] = {}  # newest (value, timestamp) by "Message.signal"
        self._unpublished_frame_limit = unpublished_frame_limit
        self._unpublished: collections.deque[_ReceivedFrame] = collections.deque(maxlen=unpublished_frame_limit)
        self._periodic: dict[str, CanPeriodicSend] = {}  # running periodic sends, by message name

        # Every DBC signal under its DBC name: the default, until the first signal of that direction is defined
        self._raw_inputs = {f"{m.name}.{s.name}": (m, s.name) for m in self._config.rx_dbc_messages for s in m.signals}
        self._raw_outputs = {
            f"{m.name}.{s.name}": (m, s.name)
            for m in self._config.tx_dbc_messages
            if not m.is_multiplexed()
            for s in m.signals
        }

        # The signals in use: name to (DBC message, signal name). Replaced, never changed in place, so readers need no lock.
        self._inputs: dict[str, tuple[Message, str]] = self._raw_inputs
        self._outputs: dict[str, tuple[Message, str]] = self._raw_outputs
        for input_name, signal in self._config.input_signals.items():
            self.define_input_signal(input_name, signal)
        for output_name, signal in self._config.output_signals.items():
            self.define_output_signal(output_name, signal)

        self.add_background_daemon_function(self.poll)
        self.background_interval = self._config.timing.poll_interval

        if autostart:
            self.open()
            try:
                self.start()
            except BaseException:
                self.close()
                raise

    # ============ Connection Management ============

    def open(self) -> None:
        """Take a hold on the transport (opening the bus if this is the first holder) and start receiving."""
        with self._lock:
            if self._subscription is not None:
                return
            self._transport.open(self)
            try:
                self._latest.clear()
                self._unpublished.clear()
                # A new session starts from the DBC's initial values, not from the last session's commands.
                self._tx_values = {
                    m.name: {s.name: _initial_value(s) for s in m.signals} for m in self._tx_messages_by_name.values()
                }
                self._subscription = self._transport.subscribe(
                    lambda frame: self._rx_message(frame) is not None, depth=self._unpublished_frame_limit
                )
            except BaseException:
                # A failed open must not keep its hold on the transport
                self._transport.close(self)
                raise

    def close(self) -> None:
        """Stop the daemon and the periodic sends, then release this device's hold on the transport.

        The bus closes when its last holder leaves. A later ``open()`` does not restart the periodic sends.
        """
        try:
            super().close()  # joins the daemon, whose poll() takes self._lock, so this stays outside it
        finally:
            with self._lock:
                if self._subscription is not None:
                    for message_name in list(self._periodic):
                        self._stop_periodic_locked(message_name)
                    self._transport.unsubscribe(self._subscription)
                    self._subscription = None
                    self._transport.close(self)

    @property
    def is_open(self) -> bool:
        """Whether this device is open."""
        return self._subscription is not None

    # ============ Signals ============

    def define_input_signal(self, name: str, signal: str) -> None:
        """Read and publish the DBC signal ``signal`` under ``name``.

        The first input defined ends the default, in which every received signal is an input under
        its DBC name. From then on, only defined inputs are read and published.

        Args:
            name (str): Name for ``read()``. Published on channel ``"<device name>.<name>"``.
            signal (str): DBC signal, ``"Message.signal"``, of a message this device receives.

        Raises:
            KeyError: ``signal`` is not a signal of a message this device receives.
            ValueError: ``name`` or ``signal`` is already an input, or ``name`` ends in ``.state``.
        """
        # poll() publishes a value-table label on "<input>.state", so such a name could collide with one
        if name.endswith(".state"):
            raise ValueError(f"'{name}' ends in '.state', which is kept for value-table labels.")

        # Find the DBC signal among the ones this device receives
        target = _find_signal(signal, self._raw_inputs, "a DBC signal this device receives")

        # Add the name; one name per DBC signal, so each sample publishes once
        with self._lock:
            defined = {} if self._inputs is self._raw_inputs else self._inputs
            if name in defined:
                raise ValueError(f"'{name}' is already an input.")
            if target in defined.values():
                raise ValueError(f"'{signal}' is already an input.")
            self._inputs = {**defined, name: target}

    def define_output_signal(self, name: str, signal: str) -> None:
        """Write the DBC signal ``signal`` under ``name``.

        The first output defined ends the default, in which every signal this device can send is
        an output under its DBC name. From then on, only defined outputs can be written.

        Args:
            name (str): Name for ``write()``, ``send()``, ``start_periodic()``, and ``stop_periodic()``.
                Commands publish on channel ``"<device name>.<name>.cmd"``.
            signal (str): DBC signal, ``"Message.signal"``, of a message this device sends.
                Multiplexed messages cannot be sent.

        Raises:
            KeyError: ``signal`` is not a signal of a message this device sends.
            ValueError: ``name`` or ``signal`` is already an output.
        """
        # Find the DBC signal among the ones this device sends
        target = _find_signal(signal, self._raw_outputs, "a DBC signal this device sends")

        # Add the name; one name per DBC signal
        with self._lock:
            defined = {} if self._outputs is self._raw_outputs else self._outputs
            if name in defined:
                raise ValueError(f"'{name}' is already an output.")
            if target in defined.values():
                raise ValueError(f"'{signal}' is already an output.")
            self._outputs = {**defined, name: target}

    def get_input_signals(self) -> list[str]:
        """Return the names of the signals this device can read.

        Returns:
            list[str]: The defined input names, or, with none defined, the DBC name
            (``"Message.signal"``) of every signal this device receives.
        """
        return list(self._inputs)

    def get_output_signals(self) -> list[str]:
        """Return the names of the signals this device can write.

        Returns:
            list[str]: The defined output names, or, with none defined, the DBC name
            (``"Message.signal"``) of every signal this device sends.
        """
        return list(self._outputs)

    # ============ Reading ============

    @publish_measurement
    def read(self, signal: str, **kwargs) -> Measurement:
        """Return the latest received value of the input ``signal``.

        CAN devices broadcast, so nothing is requested from the bus: the value comes from
        the newest frame that carries it since ``open()``. Its timestamp is the adapter's receive
        time when the adapter reports Unix time; otherwise it is the host time when the frame
        was drained from the bus (by a ``read()`` or ``poll()``).

        Args:
            signal (str): An input name from ``get_input_signals()``, e.g. ``"BMS_Status.pack_voltage"``.
            **kwargs (str): Extra tags for this Measurement.

        Returns:
            Measurement: One sample on channel ``"<device name>.<signal>"``, in the DBC's units.

        Raises:
            KeyError: ``signal`` is not an input.
            RuntimeError: Not open, or no frame that carries the signal has been received yet.
        """
        message, signal_name = _find_signal(signal, self._inputs, "an input signal")
        with self._lock:
            self._drain_locked()
            latest = self._latest.get(f"{message.name}.{signal_name}")
        if latest is None:
            raise RuntimeError(f"No '{signal}' value received since open().")
        return Measurement(
            channel_data={f"{self.name}.{signal}": [latest[0]]},
            timestamps=[latest[1]],
            tags={**self.default_tags, **kwargs},
        )

    @publish_measurement
    def poll(self, **kwargs) -> list[Measurement]:
        """Publish every frame received since the last poll. The background daemon runs this.

        Each frame is one sample with its own timestamp (see ``read()`` for the timestamp
        rule). A message that has gone quiet publishes nothing rather than repeating its
        last value. At most ``unpublished_frame_limit`` frames (an init argument) are kept
        between polls; past that the oldest are dropped.

        Args:
            **kwargs (str): Extra tags for these Measurements.

        Returns:
            list[Measurement]: One per run of a message's frames that have the same channels,
            samples in arrival order. A channel per input signal (``"<device name>.<signal>"``,
            in the DBC's units), plus ``"<device name>.<signal>.state"`` with the value-table
            label when the DBC names the signal's value.

        Raises:
            RuntimeError: Not open.
        """
        # Take every frame that is not published yet
        with self._lock:
            self._drain_locked()
            frames = list(self._unpublished)
            self._unpublished.clear()

        # Group each message's frames: per group, the samples of each channel and their timestamps
        names = {(m.name, signal): name for name, (m, signal) in self._inputs.items()}
        groups: list[tuple[dict[str, list[float | str]], list[int]]] = []
        current: dict[str, tuple[dict[str, list[float | str]], list[int]]] = {}
        for frame in frames:
            # Name the frame's channels by input: the value, and its label on "<input>.state". Other signals are dropped.
            channels: dict[str, float | str] = {}
            for signal, value in frame.values.items():
                name = names.get((frame.message, signal))
                if name is None:
                    continue
                channels[name] = value
                if signal in frame.labels:
                    channels[f"{name}.state"] = frame.labels[signal]
            if not channels:
                continue

            # A change of channels starts a new group, so a channel's samples stay in order
            samples, timestamps = current.get(frame.message, ({}, []))
            if samples.keys() != channels.keys():
                samples, timestamps = {channel: [] for channel in channels}, []
                current[frame.message] = (samples, timestamps)
                groups.append((samples, timestamps))

            # Add the frame as one sample
            for channel, sample in channels.items():
                samples[channel].append(sample)
            timestamps.append(frame.timestamp)

        # Build one Measurement per group
        return [
            Measurement(
                channel_data={
                    f"{self.name}.{channel}": cast(list[float] | list[str], values)
                    for channel, values in samples.items()
                },
                timestamps=timestamps,
                tags={**self.default_tags, **kwargs},
            )
            for samples, timestamps in groups
        ]

    # ============ Writing ============

    def write(self, signal: str, value: float | str, **kwargs) -> Command:
        """Send the frame that carries the output ``signal``, with ``signal`` set to ``value``, in the DBC's units.

        A CAN frame carries every signal in its message, so the others are sent with the
        last value written to them (the DBC's initial value until then). Writing one
        signal never resets its neighbours. If the message is periodic, the running
        periodic send takes the new value and no extra frame is sent.

        Args:
            signal (str): An output name from ``get_output_signals()``, e.g. ``"Motor_Command.torque_request"``.
            value (float | str): Physical value, which the DBC's scaling converts to raw bits, or a label
                from the signal's DBC value table.
            **kwargs (str): Extra tags for this Command.

        Returns:
            Command: ``value`` on channel ``"<device name>.<signal>.cmd"``.

        Raises:
            KeyError: ``signal`` is not an output, or ``value`` is a label that is not in the
                signal's value table. Nothing is sent.
            cantools.database.EncodeError: ``value`` is outside the signal's DBC range. Nothing is sent.
            RuntimeError: Not open, or the message's periodic send stopped after a bus error.
        """
        return self.send({signal: value}, **kwargs)

    @publish_command
    def send(self, signals: dict[str, float | str], **kwargs) -> Command:
        """Set several output signals at once, in the DBC's units: one frame per DBC message they are in.

        Signals of those messages that are not in ``signals`` keep the last value written to them
        (the DBC's initial value until then). A periodic message takes the new values in its
        running periodic send, and no extra frame is sent for it.

        Args:
            signals (dict[str, float | str]): Output name to physical value or DBC value-table label,
                e.g. ``{"Motor_Command.torque_request": 5.0, "Motor_Command.enable": 1}``.
            **kwargs (str): Extra tags for this Command.

        Returns:
            Command: One channel ``"<device name>.<signal>.cmd"`` per signal in ``signals``.

        Raises:
            KeyError: A signal is not an output, or a value is a label that is not in the
                signal's value table. Nothing is sent.
            cantools.database.EncodeError: A value is outside its signal's DBC range. Nothing is sent.
            RuntimeError: Not open, or a message's periodic send stopped after a bus error.
        """
        # Find each signal's DBC message, and collect the new values per message
        outputs = self._outputs
        updates: dict[str, dict[str, float | str]] = {}
        for name, value in signals.items():
            message, signal_name = _find_signal(name, outputs, "an output signal")
            updates.setdefault(message.name, {})[signal_name] = value

        with self._lock:
            self._require_open_locked()
            # Encode every frame before any is sent; cantools raises here on a bad value
            values = {message_name: {**self._tx_values[message_name], **new} for message_name, new in updates.items()}
            data = {
                message_name: self._tx_messages_by_name[message_name].encode(v) for message_name, v in values.items()
            }

            # A periodic send stops for good when one of its frames fails
            for message_name in updates:
                task = self._periodic.get(message_name)
                if task is not None and task.stopped:
                    self._stop_periodic_locked(message_name)
                    raise RuntimeError(
                        f"The periodic send of '{message_name}' stopped after a bus error. Call start_periodic() again."
                    )

            # Send each frame, or give the new payload to the message's running periodic task
            for message_name, payload in data.items():
                message = self._tx_messages_by_name[message_name]
                task = self._periodic.get(message_name)
                if task is None:
                    self._transport.send(
                        self._tx_frame_ids[message_name],
                        payload,
                        is_extended_id=message.is_extended_frame,
                        is_fd=message.is_fd,
                    )
                else:
                    task.update(payload)
                self._tx_values[message_name] = values[message_name]

        # Report the signals the caller set
        return Command(
            channel_data={f"{self.name}.{name}.cmd": value for name, value in signals.items()},
            timestamp=time.time_ns(),
            tags={**self.default_tags, **kwargs},
        )

    def start_periodic(self, signal: str, period: float | None = None) -> None:
        """Send the frame that carries the output ``signal`` every ``period`` seconds, until ``stop_periodic()`` or ``close()``.

        The frame carries every signal of its DBC message, each at the last value written to it.
        A later ``write()`` or ``send()`` changes them without a restart of the cycle. A message
        that is already periodic restarts with the new period. Nothing is published for the
        repeated frames.

        Args:
            signal (str): An output name from ``get_output_signals()``.
            period (float | None): Time between frames, in seconds. Omit to use the message's DBC cycle time.

        Raises:
            KeyError: ``signal`` is not an output.
            ValueError: ``period`` is not more than 0, or ``period`` is omitted and the DBC gives
                the message no cycle time.
            RuntimeError: Not open.
        """
        # Find the signal's message and its period
        message, _ = _find_signal(signal, self._outputs, "an output signal")
        if period is None:
            if not message.cycle_time:
                raise ValueError(
                    f"'{message.name}', the message of '{signal}', has no cycle time in the DBC. Pass 'period'."
                )
            period = message.cycle_time / 1000  # the DBC gives milliseconds
        if period <= 0:
            raise ValueError(f"'period' must be more than 0 s, got {period}.")

        # Replace any running task with one that sends the current values
        with self._lock:
            self._require_open_locked()
            data = message.encode(self._tx_values[message.name])
            self._stop_periodic_locked(message.name)
            self._periodic[message.name] = self._transport.send_periodic(
                self._tx_frame_ids[message.name],
                data,
                period,
                is_extended_id=message.is_extended_frame,
                is_fd=message.is_fd,
            )

    def stop_periodic(self, signal: str) -> None:
        """Stop the periodic send of the frame that carries the output ``signal``. Does nothing if it is not periodic.

        Returns after the last periodic frame is out, so a frame sent next is the last one on the bus.

        Args:
            signal (str): An output name from ``get_output_signals()``.

        Raises:
            KeyError: ``signal`` is not an output.
        """
        message, _ = _find_signal(signal, self._outputs, "an output signal")
        with self._lock:
            self._stop_periodic_locked(message.name)

    def send_frame(self, arbitration_id: int, data: bytes, *, is_extended_id: bool, is_fd: bool = False) -> None:
        """Send one raw frame, bypassing the DBC. Nothing is published.

        Args:
            arbitration_id (int): CAN identifier.
            data (bytes): Payload bytes.
            is_extended_id (bool): True for a 29-bit identifier, False for an 11-bit one.
            is_fd (bool): True to send a CAN FD frame with bit rate switching.

        Raises:
            RuntimeError: Not open.
        """
        with self._lock:
            self._require_open_locked()
            self._transport.send(arbitration_id, data, is_extended_id=is_extended_id, is_fd=is_fd)

    # ============ Internal Helpers ============

    def _stop_periodic_locked(self, message_name: str) -> None:
        """Stop the periodic send of ``message_name``, if it has one. Caller holds ``self._lock``."""
        task = self._periodic.pop(message_name, None)
        if task is not None:
            task.stop()

    def _rx_message(self, frame: can.Message) -> Message | None:
        """Return the DBC message that ``frame`` carries, or None if this device does not receive the frame."""
        # Remote requests and error frames reuse message IDs but carry no signal data.
        if frame.is_remote_frame or frame.is_error_frame:
            return None

        # An exact ID match comes first
        message = self._rx_messages_by_frame_id.get((frame.arbitration_id, frame.is_extended_id))
        if message is not None or not frame.is_extended_id:
            return message

        # Then a J1939 message at another priority, then one that is the only message with the frame's PGN
        return self._rx_j1939_by_id.get(frame.arbitration_id & J1939_ID_MASK) or self._rx_j1939_by_pgn.get(
            j1939.pgn_from_frame_id(frame.arbitration_id)
        )

    def _drain_locked(self) -> None:
        """Move pending frames off the bus into the latest-value and unpublished stores. Caller holds ``self._lock``."""
        subscription = self._require_open_locked()
        drained_at = time.time_ns()
        for frame in subscription.drain():
            message = cast(Message, self._rx_message(frame))  # the subscription holds only frames with a match
            try:
                values, labels = _decode(message, bytes(frame.data))
            except cantools.database.DecodeError as exc:
                logger.warning("Dropping a '%s' frame that does not match the DBC: %s", message.name, exc)
                continue
            # A frame too short to hold one whole signal has nothing to publish.
            if not values:
                continue
            timestamp = round(frame.timestamp * 1e9) if frame.timestamp > UNIX_TIME_MIN_S else drained_at
            for name, value in values.items():
                self._latest[f"{message.name}.{name}"] = (value, timestamp)
            self._unpublished.append(_ReceivedFrame(message.name, values, labels, timestamp))

    def _require_open_locked(self) -> CanSubscription:
        """Return this device's subscription, or raise if it is not open. Caller holds ``self._lock``."""
        if self._subscription is None:
            raise RuntimeError("CanDevice is not open. Call open() first.")
        return self._subscription


def _decode(message: Message, data: bytes) -> tuple[dict[str, float], dict[str, str]]:
    """Decode a frame to physical values by signal name, and the value-table labels of the values the DBC names.

    A frame shorter than the DBC length gives only the signals it holds in full.
    """
    # DBC messages are never containers, so the raw result is always a flat name -> number mapping.
    # Raw values are integers, except for the rare IEEE-float signal.
    raw_values = cast(dict[str, int], message.decode(data, decode_choices=False, scaling=False, allow_truncated=True))
    values: dict[str, float] = {}
    labels: dict[str, str] = {}
    for name, raw in raw_values.items():
        signal = message.get_signal_by_name(name)
        values[name] = cast(float, signal.conversion.raw_to_scaled(raw, decode_choices=False))
        label = signal.choices.get(raw) if signal.choices else None
        if label is not None:
            labels[name] = str(label)
    return values, labels


def _initial_value(signal: Signal) -> float:
    """What a tx signal sends before it is first written: its DBC initial value, else raw 0 clamped into its range."""
    if signal.initial is not None:
        return cast(float, signal.initial)
    value = cast(float, signal.conversion.raw_to_scaled(0, decode_choices=False))
    if signal.minimum is not None:
        value = max(value, signal.minimum)
    if signal.maximum is not None:
        value = min(value, signal.maximum)
    return value


def _find_signal(name: str, signals: dict[str, tuple[Message, str]], kind: str) -> tuple[Message, str]:
    """Return the DBC message and signal name that ``name`` maps to in ``signals``.

    Raises:
        KeyError: ``name`` is not in ``signals``. The message says it is not ``kind`` and names the closest match.
    """
    if name not in signals:
        hint = difflib.get_close_matches(name, signals, n=1)
        suggestion = f" Did you mean '{hint[0]}'?" if hint else ""
        raise KeyError(f"'{name}' is not {kind}.{suggestion}")
    return signals[name]


def _resolve_connection(connection: CanTransport | dict | None, config: CanDeviceConfig) -> CanTransport:
    """Pick the transport: a shared one passed in, one built from a dict, or one built from the config."""
    match connection:
        case CanTransport():
            return connection
        case dict():
            return CanConnectionInfo.model_validate(connection).build()
        case None if config.connection is not None:
            return config.connection.build()
        case _:
            raise ValueError(
                "No connection configuration provided. Either include a 'connection' section "
                "in the config or pass a 'connection' argument to CanDevice()."
            )
