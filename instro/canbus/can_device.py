"""DBC-driven CAN client (``CanDevice``). Signals are described by a DBC file and carried on `CanTransport`."""

from __future__ import annotations

import collections
import copy
import dataclasses
import logging
import threading
import time
from collections.abc import Iterable
from pathlib import Path
from typing import cast

import can
import cantools
from cantools.database.can import Message, Signal

from instro.lib import Command, Instrument, Measurement
from instro.lib.instrument import publish_command, publish_measurement
from instro.lib.publishers import Publisher
from instro.lib.transports.can import CanSubscription, CanTransport
from instro.lib.types import DeviceInfo

from .types import CanConnectionInfo, CanDeviceConfig

logger = logging.getLogger(__name__)

# An adapter timestamp past this (the year 2001) is Unix time. A device counter starts at power-up and cannot reach it.
UNIX_TIME_MIN_S = 1e9

# Decoded frames kept for the next poll(); past this the oldest are dropped.
UNPUBLISHED_FRAME_LIMIT = 10_000


@dataclasses.dataclass(frozen=True)
class _ReceivedFrame:
    """One decoded frame.

    ``timestamp`` is the adapter's receive time when the adapter reports Unix time (Vector
    adapters do, through python-can). Otherwise it is host time when this device drained
    the frame from the bus, which can be up to one drain interval after it arrived (gs_usb
    reports a device microsecond counter, or 0).
    """

    message: str  # DBC message name
    values: dict[str, float | str]  # physical values by signal name, plus "<signal>.state" value-table labels
    timestamp: int  # ns since the Unix epoch


class CanDevice(Instrument):
    """DBC-driven CAN client. Reads and writes DBC signals by ``"Message.signal"`` name."""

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
            **kwargs (str): Default tags applied to every emitted Measurement/Command.

        Raises:
            ValueError: Both or neither of ``config`` and ``dbc`` given, ``node`` given with
                ``config`` or not in the DBC, or no connection in the arguments or the config.

        Example:
            >>> bus = CanDevice(
            ...     dbc="vehicle.dbc",
            ...     connection={"interface": "vector", "serial": 12345, "channel": 0, "bitrate": 500_000},
            ...     autostart=True,
            ... )  # doctest: +SKIP
            >>> bus.send("Motor_Command", {"torque_request": 5.0, "enable": 1})  # doctest: +SKIP
            >>> bus.start_periodic("Motor_Command", period=0.02)  # doctest: +SKIP
            >>> bus.read("BMS_Status.pack_voltage").latest  # doctest: +SKIP
            400.0
            >>> bus.close()  # doctest: +SKIP
        """
        if (config is None) == (dbc is None):
            raise ValueError("Give exactly one of 'config' or 'dbc'.")
        if config is not None and node is not None:
            raise ValueError("Give 'node' with 'dbc', or set 'node' in the config.")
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

        self._rx_messages_by_name = {m.name: m for m in self._config.rx_dbc_messages}
        self._rx_messages_by_frame_id = {(m.frame_id, m.is_extended_frame): m for m in self._config.rx_dbc_messages}
        self._tx_messages_by_name = {m.name: m for m in self._config.tx_dbc_messages}

        # The last value written to every tx signal; a frame carries all of its message's signals. Set by open().
        self._tx_values: dict[str, dict[str, float | str]] = {}

        # The background daemon and the caller both drain and send, so this state is locked.
        self._lock = threading.Lock()
        self._latest: dict[str, tuple[float | str, int]] = {}  # newest (value, timestamp) by "Message.signal"
        self._unpublished: collections.deque[_ReceivedFrame] = collections.deque(maxlen=UNPUBLISHED_FRAME_LIMIT)
        self._periodic: dict[
            str, can.broadcastmanager.ThreadBasedCyclicSendTask
        ] = {}  # running periodic sends, by message name

        self.add_background_daemon_function(self.poll)
        self.background_interval = self._config.timing.poll_interval

        if autostart:
            self.open()
            self.start()

    # ============ Connection Management ============

    def open(self) -> None:
        """Take a hold on the transport (opening the bus if this is the first holder) and start receiving."""
        with self._lock:
            if self._subscription is not None:
                return
            self._transport.open(self)
            self._latest.clear()
            self._unpublished.clear()
            # A new session starts from the DBC's initial values, not from the last session's commands.
            self._tx_values = {
                m.name: {s.name: _initial_value(s) for s in m.signals} for m in self._tx_messages_by_name.values()
            }
            self._subscription = self._transport.subscribe(self._is_rx_frame, depth=UNPUBLISHED_FRAME_LIMIT)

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

    def get_input_signals(self) -> list[str]:
        """Return the signals this device can read.

        Returns:
            list[str]: ``"Message.signal"`` names, as ``read()`` takes them. With a ``node``, the
            signals of every message that node does not transmit.
        """
        return [f"{m.name}.{s.name}" for m in self._rx_messages_by_name.values() for s in m.signals]

    def get_output_signals(self) -> list[str]:
        """Return the signals this device can write.

        Returns:
            list[str]: ``"Message.signal"`` names, as ``write()`` takes them. With a ``node``, the
            signals of every message that node transmits. Multiplexed messages are left out,
            because they cannot be written.
        """
        return [
            f"{m.name}.{s.name}"
            for m in self._tx_messages_by_name.values()
            if not m.is_multiplexed()
            for s in m.signals
        ]

    # ============ Reading ============

    @publish_measurement
    def read(self, signal: str, **kwargs) -> Measurement:
        """Return the latest received value of ``signal``, named ``"Message.signal"``.

        CAN devices broadcast, so nothing is requested from the bus: the value comes from
        the newest frame that carries it since ``open()``. Its timestamp is the adapter's receive
        time when the adapter reports Unix time; otherwise it is the host time when the frame
        was drained from the bus (by a ``read()`` or ``poll()``).

        Args:
            signal (str): ``"Message.signal"``, e.g. ``"BMS_Status.pack_voltage"``.
            **kwargs (str): Extra tags for this Measurement.

        Returns:
            Measurement: One sample on channel ``"<name>.<Message>.<signal>"``, in the DBC's units.

        Raises:
            KeyError: The message is not in ``rx_messages``, or has no such signal.
            RuntimeError: Not open, or no frame that carries the signal has been received yet.
        """
        message_name, _, signal_name = signal.partition(".")
        _find_message(message_name, [signal_name], self._rx_messages_by_name, "rx_messages")
        with self._lock:
            self._drain_locked()
            latest = self._latest.get(signal)
        if latest is None:
            raise RuntimeError(f"No '{signal}' value received since open().")
        return Measurement(
            channel_data={f"{self.name}.{signal}": cast(list[float] | list[str], [latest[0]])},
            timestamps=[latest[1]],
            tags={**self.default_tags, **kwargs},
        )

    @publish_measurement
    def poll(self, **kwargs) -> list[Measurement]:
        """Publish every frame received since the last poll. The background daemon runs this.

        Each frame is one sample with its own timestamp (see ``read()`` for the timestamp
        rule). A message that has gone quiet publishes nothing rather than repeating its
        last value. At most ``UNPUBLISHED_FRAME_LIMIT`` frames are kept between polls; past
        that the oldest are dropped.

        Args:
            **kwargs (str): Extra tags for these Measurements.

        Returns:
            list[Measurement]: One per run of a message's frames that have the same channels,
            samples in arrival order. A channel per signal
            (``"<name>.<Message>.<signal>"``, in the DBC's units), plus
            ``"<name>.<Message>.<signal>.state"`` with the value-table label when the DBC
            names the signal's value.

        Raises:
            RuntimeError: Not open.
        """
        # Take every frame that is not published yet
        with self._lock:
            self._drain_locked()
            frames = list(self._unpublished)
            self._unpublished.clear()

        # Group each message's frames; a change of channels starts a new group, so a channel's samples stay in order
        groups: list[list[_ReceivedFrame]] = []
        current: dict[str, list[_ReceivedFrame]] = {}
        for frame in frames:
            group = current.get(frame.message)
            if group is None or group[0].values.keys() != frame.values.keys():
                group = current[frame.message] = []
                groups.append(group)
            group.append(frame)

        # Build one Measurement per group, one sample per frame
        return [
            Measurement(
                channel_data={
                    f"{self.name}.{group[0].message}.{channel}": cast(
                        list[float] | list[str], [frame.values[channel] for frame in group]
                    )
                    for channel in group[0].values
                },
                timestamps=[frame.timestamp for frame in group],
                tags={**self.default_tags, **kwargs},
            )
            for group in groups
        ]

    # ============ Writing ============

    @publish_command
    def write(self, signal: str, value: float | str, **kwargs) -> Command:
        """Send ``signal``'s message with ``signal`` set to ``value``, in the DBC's units.

        A CAN frame carries every signal in its message, so the others are sent with the
        last value written to them (the DBC's initial value until then). Writing one
        signal never resets its neighbours. If the message is periodic, the running
        periodic send takes the new value and no extra frame is sent.

        Args:
            signal (str): ``"Message.signal"``, e.g. ``"Motor_Command.torque_request"``.
            value (float | str): Physical value, which the DBC's scaling converts to raw bits, or a label
                from the signal's DBC value table.
            **kwargs (str): Extra tags for this Command.

        Returns:
            Command: ``value`` on channel ``"<name>.<Message>.<signal>.cmd"``.

        Raises:
            KeyError: The message is not in ``tx_messages``, or has no such signal, or
                ``value`` is a label that is not in the signal's value table. Nothing is sent.
            ValueError: The message is multiplexed.
            cantools.database.EncodeError: ``value`` is outside the signal's DBC range. Nothing is sent.
            RuntimeError: Not open, or the message's periodic send stopped after a bus error.
        """
        message_name, _, signal_name = signal.partition(".")
        return self._send_signals(message_name, {signal_name: value}, kwargs)

    @publish_command
    def send(self, message: str, signals: dict[str, float | str], **kwargs) -> Command:
        """Send one frame of ``message`` with several signals set, in the DBC's units.

        Signals not in ``signals`` keep the last value written to them (the DBC's initial
        value until then). If the message is periodic, the running periodic send takes the
        new values and no extra frame is sent.

        Args:
            message (str): DBC message name, e.g. ``"Motor_Command"``.
            signals (dict[str, float | str]): Signal name to physical value or DBC value-table label,
                e.g. ``{"torque_request": 5.0, "enable": 1}``.
            **kwargs (str): Extra tags for this Command.

        Returns:
            Command: One channel ``"<name>.<Message>.<signal>.cmd"`` per signal in ``signals``.

        Raises:
            KeyError: The message is not in ``tx_messages``, or has no such signal, or a
                value is a label that is not in the signal's value table. Nothing is sent.
            ValueError: The message is multiplexed.
            cantools.database.EncodeError: A value is outside its signal's DBC range. Nothing is sent.
            RuntimeError: Not open, or the message's periodic send stopped after a bus error.
        """
        return self._send_signals(message, signals, kwargs)

    def start_periodic(self, message: str, period: float | None = None) -> None:
        """Send ``message`` every ``period`` seconds until ``stop_periodic()`` or ``close()``.

        The frames carry the last value written to each signal; a later ``write()`` or
        ``send()`` changes them without a restart of the cycle. A message that is already
        periodic restarts with the new period. Nothing is published for the repeated frames.

        Args:
            message (str): DBC message name, e.g. ``"Motor_Command"``.
            period (float | None): Time between frames, in seconds. Omit to use the message's DBC cycle time.

        Raises:
            KeyError: The message is not in ``tx_messages``.
            ValueError: The message is multiplexed, ``period`` is not more than 0, or ``period``
                is omitted and the DBC gives the message no cycle time.
            RuntimeError: Not open.
        """
        # Find the message and its period
        tx_message = _find_message(message, [], self._tx_messages_by_name, "tx_messages")
        if tx_message.is_multiplexed():
            raise ValueError(f"'{message}' is multiplexed; writing multiplexed messages is not supported.")
        if period is None:
            if not tx_message.cycle_time:
                raise ValueError(f"'{message}' has no cycle time in the DBC. Pass 'period'.")
            period = tx_message.cycle_time / 1000  # the DBC gives milliseconds
        if period <= 0:
            raise ValueError(f"'period' must be more than 0 s, got {period}.")

        # Replace any running task with one that sends the current values
        with self._lock:
            self._require_open_locked()
            data = tx_message.encode(self._tx_values[message])
            self._stop_periodic_locked(message)
            self._periodic[message] = self._transport.send_periodic(
                tx_message.frame_id, data, period, is_extended_id=tx_message.is_extended_frame, is_fd=tx_message.is_fd
            )

    def stop_periodic(self, message: str) -> None:
        """Stop the periodic send of ``message``. Does nothing if the message is not periodic.

        Returns after the last periodic frame is out, so a frame sent next is the last one on the bus.

        Args:
            message (str): DBC message name, e.g. ``"Motor_Command"``.

        Raises:
            KeyError: The message is not in ``tx_messages``.
        """
        _find_message(message, [], self._tx_messages_by_name, "tx_messages")
        with self._lock:
            self._stop_periodic_locked(message)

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

    def _send_signals(self, message_name: str, signals: dict[str, float | str], tags: dict[str, str]) -> Command:
        """Apply ``signals`` over the last written values of ``message_name`` and put the frame on the bus.

        Sends one frame, or changes the payload of the message's periodic send when it has one.
        """
        # Find the message and check that this device can write it
        message = _find_message(message_name, signals, self._tx_messages_by_name, "tx_messages")
        if message.is_multiplexed():
            raise ValueError(f"'{message_name}' is multiplexed; writing multiplexed messages is not supported.")

        with self._lock:
            self._require_open_locked()
            # Encode the frame; cantools raises here on a bad value, before anything is sent
            values = {**self._tx_values[message_name], **signals}
            data = message.encode(values)

            # python-can stops a periodic task for good when one of its sends fails
            task = self._periodic.get(message_name)
            if task is not None and task.stopped:
                self._stop_periodic_locked(message_name)
                raise RuntimeError(
                    f"The periodic send of '{message_name}' stopped after a bus error. Call start_periodic() again."
                )

            # Send one frame, or give the new payload to the running periodic task
            if task is None:
                self._transport.send(
                    message.frame_id, data, is_extended_id=message.is_extended_frame, is_fd=message.is_fd
                )
            else:
                frame = copy.copy(task.messages[0])
                frame.data = bytearray(data)
                task.modify_data(frame)
            self._tx_values[message_name] = values

        # Report the signals the caller set
        return Command(
            channel_data={f"{self.name}.{message_name}.{name}.cmd": value for name, value in signals.items()},
            timestamp=time.time_ns(),
            tags={**self.default_tags, **tags},
        )

    def _stop_periodic_locked(self, message_name: str) -> None:
        """Stop the periodic send of ``message_name``, if it has one. Caller holds ``self._lock``."""
        task = self._periodic.pop(message_name, None)
        if task is None:
            return
        task.stop()
        # stop() only sets a flag. Without this wait, a frame with the old payload can follow the caller's next frame.
        if task.thread is not None:
            task.thread.join(timeout=task.period + 1.0)

    def _is_rx_frame(self, frame: can.Message) -> bool:
        # Remote requests and error frames reuse message IDs but carry no signal data.
        if frame.is_remote_frame or frame.is_error_frame:
            return False
        return (frame.arbitration_id, frame.is_extended_id) in self._rx_messages_by_frame_id

    def _drain_locked(self) -> None:
        """Move pending frames off the bus into the latest-value and unpublished stores. Caller holds ``self._lock``."""
        subscription = self._require_open_locked()
        drained_at = time.time_ns()
        for frame in subscription.drain():
            message = self._rx_messages_by_frame_id[(frame.arbitration_id, frame.is_extended_id)]
            try:
                values = _decode(message, bytes(frame.data))
            except cantools.database.DecodeError as exc:
                logger.warning("Dropping a '%s' frame that does not match the DBC: %s", message.name, exc)
                continue
            # A frame too short to hold one whole signal has nothing to publish.
            if not values:
                continue
            timestamp = round(frame.timestamp * 1e9) if frame.timestamp > UNIX_TIME_MIN_S else drained_at
            for name, value in values.items():
                self._latest[f"{message.name}.{name}"] = (value, timestamp)
            self._unpublished.append(_ReceivedFrame(message.name, values, timestamp))

    def _require_open_locked(self) -> CanSubscription:
        """Return this device's subscription, or raise if it is not open. Caller holds ``self._lock``."""
        if self._subscription is None:
            raise RuntimeError("CanDevice is not open. Call open() first.")
        return self._subscription


def _decode(message: Message, data: bytes) -> dict[str, float | str]:
    """Decode a frame to physical signal values, plus a ``"<signal>.state"`` label for each value-table match.

    A frame shorter than the DBC length gives only the signals it holds in full.
    """
    # DBC messages are never containers, so the raw result is always a flat name -> number mapping.
    # Raw values are integers, except for the rare IEEE-float signal.
    raw_values = cast(dict[str, int], message.decode(data, decode_choices=False, scaling=False, allow_truncated=True))
    values: dict[str, float | str] = {}
    for name, raw in raw_values.items():
        signal = message.get_signal_by_name(name)
        values[name] = cast(float, signal.conversion.raw_to_scaled(raw, decode_choices=False))
        label = signal.choices.get(raw) if signal.choices else None
        if label is not None:
            values[f"{name}.state"] = str(label)
    return values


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


def _find_message(
    message_name: str, signal_names: Iterable[str], messages: dict[str, Message], config_field: str
) -> Message:
    """Return the message called ``message_name`` from ``messages``, one of the configured lists.

    Raises:
        KeyError: ``messages`` has no such message, or the message lacks one of ``signal_names``.
    """
    message = messages.get(message_name)
    if message is None:
        raise KeyError(f"'{message_name}' is not in {config_field}: {sorted(messages)}")
    known = [s.name for s in message.signals]
    for signal_name in signal_names:
        if signal_name not in known:
            raise KeyError(f"'{message_name}' has no signal '{signal_name}': {known}")
    return message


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
