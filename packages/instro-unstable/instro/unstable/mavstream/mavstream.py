"""MAVLink stream instrument: reads a live MAVLink stream and publishes each field as a channel."""

from __future__ import annotations

import logging
import time
from pathlib import Path
from typing import Any

from pymavlink import mavutil

from instro.lib.config import build_publisher, load_config
from instro.lib.instrument import Instrument, publish_measurement
from instro.lib.publishers import Publisher
from instro.lib.types import Measurement
from instro.unstable.mavstream.config import MavStreamConfig
from instro.unstable.mavstream.parsing import get_channel_values, read_messages

logger = logging.getLogger(__name__)


class InstroMavStream(Instrument):
    """Reads a MAVLink stream over UDP or TCP and publishes each message field as ``<name>.<MESSAGE>.<field>``."""

    # Seconds between drains of the socket; short so that the socket buffer does not fill between drains
    DEFAULT_POLL_INTERVAL = 0.01

    def __init__(
        self,
        name: str | None = None,
        address: str | None = None,
        publishers: list[Publisher] | None = None,
        config: MavStreamConfig | dict | Path | str | None = None,
        autostart: bool = False,
        link_timeout_s: float = 5.0,
        retry_min_s: float = 1.0,
        retry_max_s: float = 10.0,
        **kwargs,
    ):
        """Initialize an InstroMavStream.

        Provide either ``config``, or ``name`` and ``address`` together.

        Args:
            name: Channel-name prefix for published data. Falls back to
                ``config.device.name`` when ``config`` is given.
            address: pymavlink connection string. ``udp:<host>:<port>`` listens for a
                UDP stream and ``tcp:<host>:<port>`` connects to a TCP server. The
                background daemon connects, and reconnects with backoff when the link
                drops or has no message for ``link_timeout_s``. ``<name>.link_up``
                publishes 1 when data starts and 0 when the link drops::

                    mav = InstroMavStream("drone", address="udp:0.0.0.0:14550", dataset_rid="<rid>")
                    mav.stream_channel("ATTITUDE")  # every field of one message
                    mav.stream_channel("GPS_RAW_INT.lat")  # one field
                    mav.start()
                    ...
                    mav.close()

                With no ``stream_channel`` call, the instrument streams every channel.
            publishers: Publishers that receive emitted Measurement data.
                Combined with any publishers declared in ``config``.
            config: A ``MavStreamConfig``, a dict, or a path to a JSON config file.
            autostart: When True, start streaming; the daemon connects.
            link_timeout_s: Seconds with no message before the link counts as down.
                A TCP link then reconnects; a UDP listener keeps its socket.
            retry_min_s: Seconds to wait before the first reconnect try. The wait
                doubles after each failed try, and goes back to this value when a
                message arrives.
            retry_max_s: Longest wait between reconnect tries, in seconds.
            **kwargs: Default tags applied to every emitted Measurement.
                Pass ``dataset_rid="<rid>"`` to auto-create a NominalCorePublisher
                (uses the on-disk 'default' Nominal credential).
        """
        # TODO: accept a custom MAVLink XML definition file and load it before connecting
        # Resolve the config into the same values the direct arguments give
        poll_interval = self.DEFAULT_POLL_INTERVAL
        channels: set[str] | None = None
        if config is not None:
            if address is not None:
                raise ValueError("InstroMavStream(config=...) cannot be combined with address.")
            resolved = load_config(config, MavStreamConfig)
            name = name or resolved.device.name
            address = resolved.connection.address
            if resolved.channels != "all":
                channels = set(resolved.channels)
            if resolved.timing is not None:
                poll_interval = resolved.timing.poll_interval
            publishers = [*(publishers or []), *(build_publisher(p) for p in resolved.publishers)] or None
        elif name is None or address is None:
            raise ValueError("InstroMavStream requires either config=..., or name and address together.")
        if link_timeout_s <= 0 or not 0 < retry_min_s <= retry_max_s:
            raise ValueError("link_timeout_s must be > 0, and 0 < retry_min_s <= retry_max_s.")

        super().__init__(name, publishers=publishers, **kwargs)

        # Store the connection info; open() makes the connection
        self._address = address
        # None streams every channel
        self._channels = channels
        self._conn: Any = None
        self._link_timeout_s = link_timeout_s
        self._retry_min_s = retry_min_s
        self._retry_max_s = retry_max_s
        # Link state for reconnects; None until the first message or the first failure
        self._link_up: bool | None = None
        self._down_since = 0.0
        self._last_message_s = 0.0
        self._next_connect_s = 0.0
        self._retry_delay_s = retry_min_s

        # Drain the stream from the background daemon
        self.define_background_daemon(self._read_stream)
        self.background_interval = poll_interval

        if autostart:
            self.start()

    def stream_channel(self, channel: str) -> None:
        """Add a channel to stream. The first call narrows the stream from every channel to the added ones.

        Args:
            channel: A channel name (``"ATTITUDE.roll"``) or a message name (``"ATTITUDE"``)
                for every field of that message. A message with an instance field
                publishes ``"<MESSAGE>.<field>[<instance>]"``; give the name without
                ``[<instance>]`` for all instances.
        """
        if self._channels is None:
            self._channels = set()
        self._channels.add(channel)

    def open(self) -> None:
        """Connect to the MAVLink stream with one try; raises if the link is down."""
        logger.info("Opening MAVLink stream '%s' at '%s'", self.name, self._address)
        # retries=0 makes one connect try with no sleep; autoreconnect makes a TCP close raise instead of read empty
        self._conn = mavutil.mavlink_connection(self._address, autoreconnect=True, retries=0)
        self._last_message_s = time.monotonic()

    def close(self) -> None:
        """Stop streaming, close the publishers, and close the connection."""
        try:
            super().close()
        finally:
            if self._conn is not None:
                self._conn.close()
                self._conn = None
            # Reset the link state so that a later start() begins fresh
            self._link_up = None
            self._next_connect_s = 0.0
            self._retry_delay_s = self._retry_min_s

    def start(self) -> None:
        """Start streaming in the background. The daemon connects, so the link can be down at start."""
        super().start()

    @publish_measurement
    def _read_stream(self) -> list[Measurement]:
        """Connect if needed, drain every pending message, and package the selected channels."""
        measurements: list[Measurement] = []
        received = False
        try:
            # Connect when the link is down and the next try is due
            if self._conn is None:
                if time.monotonic() < self._next_connect_s:
                    return measurements
                self.open()
            # Drain every pending message; a TCP close or reset raises here
            for message in read_messages(self._conn):
                received = True
                for channel, timestamp, value in get_channel_values(message):
                    # A selection matches the full name, the name without its instance, or the message name
                    names = {channel, channel.split("[")[0], channel.split(".")[0]}
                    if self._channels is None or self._channels & names:
                        measurements.append(self._package_measurement(channel, value, timestamp))
        except Exception as e:
            return measurements + self._link_lost(repr(e))
        # Report the link up on its first message, and reset the backoff
        now = time.monotonic()
        if received:
            self._last_message_s = now
            if self._link_up is not True:
                if self._link_up is None:
                    logger.info("MAVLink stream '%s' is receiving from '%s'", self.name, self._address)
                else:
                    logger.info("MAVLink stream '%s' is back after %.1f s", self.name, now - self._down_since)
                self._link_up = True
                self._retry_delay_s = self._retry_min_s
                measurements.append(self._package_measurement("link_up", 1.0, time.time_ns()))
            return measurements
        # Treat a silent link as down; a UDP listener keeps its socket so that data resumes when the sender returns
        if now - self._last_message_s > self._link_timeout_s:
            reason = f"no message for {self._link_timeout_s:g} s"
            return measurements + self._link_lost(reason, keep_socket=isinstance(self._conn, mavutil.mavudp))
        return measurements

    def _link_lost(self, reason: str, keep_socket: bool = False) -> list[Measurement]:
        """Drop the connection and schedule a retry with backoff, then report the outage once."""
        # Drop the connection and schedule the next try
        if not keep_socket:
            try:
                self._conn.close()
            except Exception:
                # The connection is None after a failed connect, and pymavlink's TCP close
                # raises when a failed reconnect already dropped the socket
                pass
            self._conn = None
            self._next_connect_s = time.monotonic() + self._retry_delay_s
            self._retry_delay_s = min(2 * self._retry_delay_s, self._retry_max_s)
        # Report the outage once; later failures in the same outage log at debug level
        if self._link_up is False:
            logger.debug("MAVLink stream '%s' is still down (%s)", self.name, reason)
            return []
        logger.warning("MAVLink stream '%s' at '%s' is down (%s); retrying", self.name, self._address, reason)
        self._link_up = False
        self._down_since = time.monotonic()
        return [self._package_measurement("link_up", 0.0, time.time_ns())]
