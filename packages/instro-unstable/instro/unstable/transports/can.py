"""CAN transport driver. Wraps python-can; callers own frame encoding, this owns I/O, receive demux, and locking."""

from __future__ import annotations

import collections
import copy
import dataclasses
import logging
from typing import Any, Callable

import can

from instro.lib.transports.transport_base import TransportBase

logger = logging.getLogger(__name__)

DEFAULT_SUBSCRIPTION_DEPTH = 512

# CAN FD bit timing is built from this clock: the only one Vector and Kvaser take, and one PEAK FD adapters run at.
FD_CLOCK_HZ = 80_000_000
FD_TIMING_INTERFACES = ("vector", "kvaser", "pcan", "slcan")

# The python-can arguments that open each interface listen-only. Other interfaces cannot be opened listen-only.
LISTEN_ONLY_KWARGS: dict[str, dict[str, Any]] = {
    "vector": {"listen_only": True},
    "slcan": {"listen_only": True},
    "kvaser": {"driver_mode": False},
    "pcan": {"state": can.BusState.PASSIVE},
}


def _prime_gs_usb_backend() -> None:
    """Load the bundled libusb into pyusb's backend cache; hosts without a system libusb (notably Windows) find no backend otherwise."""
    import libusb_package
    import usb.backend.libusb1

    usb.backend.libusb1.get_backend(find_library=libusb_package.find_library)


def _release_gs_usb_device(bus: can.BusABC) -> None:
    """Free the libusb handle python-can's gs_usb shutdown leaks; without this a reopen in the same process fails with EACCES."""
    import usb.util

    device = getattr(getattr(bus, "gs_usb", None), "gs_usb", None)
    if device is not None:
        usb.util.dispose_resources(device)


@dataclasses.dataclass
class CanConfig:
    """Connection parameters for a python-can bus.

    ``interface`` is required because a CAN channel alone does not identify the
    adapter type (``"gs_usb"``, ``"slcan"``, ``"socketcan"``, ...), unlike a
    VISA resource string.

    Attributes:
        channel (str | int): Adapter channel.
        interface (str): python-can interface name.
        bitrate (int): Bit rate in bit/s; the nominal (arbitration) rate for CAN FD.
        bus_kwargs (dict[str, Any]): Other ``can.Bus`` arguments, passed as given.
        data_bitrate (int | None): CAN FD data-phase bit rate in bit/s. Set to use CAN FD with bit rate switching.
        sample_point (float): CAN FD nominal sample point, in percent.
        data_sample_point (float): CAN FD data-phase sample point, in percent.
        listen_only (bool): Receive only: the adapter does not acknowledge frames, and ``send`` raises.
        receive_own_messages (bool): The adapter also reports the frames it sends.
    """

    channel: str | int
    interface: str
    bitrate: int = 500_000
    bus_kwargs: dict[str, Any] = dataclasses.field(default_factory=dict)
    data_bitrate: int | None = None
    sample_point: float = 80.0
    data_sample_point: float = 80.0
    listen_only: bool = False
    receive_own_messages: bool = False

    def __post_init__(self) -> None:
        """Reject listen-only on an interface that python-can cannot open that way, before any hardware is touched."""
        if self.listen_only and self.interface not in LISTEN_ONLY_KWARGS:
            raise ValueError(
                f"python-can cannot open {self.interface} adapters listen-only. Use one of: {sorted(LISTEN_ONLY_KWARGS)}."
            )


class CanSubscription:
    """A subscriber's view of the shared bus: drained frames matching its filter, oldest dropped when full."""

    def __init__(self, transport: CanTransport, frame_filter: Callable[[can.Message], bool], depth: int) -> None:
        self._transport = transport
        self._filter = frame_filter
        self._frames: collections.deque[can.Message] = collections.deque(maxlen=depth)

    def drain(self) -> list[can.Message]:
        """Pull pending bus frames through the demux and return this subscription's matches, oldest first."""
        return self._transport._drain_for(self)


class CanPeriodicSend:
    """A running periodic send, made by `CanTransport.send_periodic`."""

    def __init__(self, task: can.broadcastmanager.ThreadBasedCyclicSendTask) -> None:
        self._task = task

    @property
    def stopped(self) -> bool:
        """Whether the send has ended: after ``stop()``, a bus close, or a failed send, which python-can never retries."""
        return self._task.stopped

    def update(self, data: bytes) -> None:
        """Change the payload of the frames that follow; the caller owns payload encoding."""
        frame = copy.copy(self._task.messages[0])
        frame.data = bytearray(data)
        self._task.modify_data(frame)

    def stop(self) -> None:
        """End the send and wait for its last frame, so a frame sent next is the last one on the bus."""
        self._task.stop()
        # The task's stop() only sets a flag. Without this wait, a frame with the old payload can follow the caller's next frame.
        if self._task.thread is not None:
            self._task.thread.join(timeout=self._task.period + 1.0)


class CanTransport(TransportBase):
    """Transport for CAN-bus instruments. Composed by concrete drivers, not extended.

    CAN is a broadcast bus, so this differs from request/response transports in two ways.
    Several drivers on one physical adapter share this transport, each passing itself as the
    holder to :meth:`open`/:meth:`close`; the bus closes when the last owner leaves. Receiving
    goes through :meth:`subscribe`: any subscriber's drain routes pending frames to every
    matching subscription, so one driver's read never consumes another driver's frames.
    Send is fire-and-forget, one frame or periodic; there is no request/response helper.
    Every send and receive holds the transport lock, periodic sends included, so the adapter's
    driver never runs two calls at the same time.
    """

    def __init__(self, config: CanConfig) -> None:
        super().__init__()
        self._config = config
        self._bus: can.BusABC | None = None
        self._subscriptions: list[CanSubscription] = []
        self._periodic_sends: list[CanPeriodicSend] = []

    @property
    def is_open(self) -> bool:
        """Whether the underlying python-can bus is currently open."""
        return self._bus is not None

    def _open_session(self) -> None:
        """Open the python-can bus. Idempotent. Called by open()."""
        with self._lock:
            if self._bus is not None:
                return
            cfg = self._config
            logger.info("Opening CAN bus %s on interface %s at %d bit/s", cfg.channel, cfg.interface, cfg.bitrate)
            if cfg.interface == "gs_usb":
                _prime_gs_usb_backend()

            # Build the bus arguments. CAN FD on adapters that take whole bit timing gets it from the sample points;
            # other adapters get python-can's generic fd and data_bitrate arguments.
            kwargs: dict[str, Any] = {"bitrate": cfg.bitrate, **cfg.bus_kwargs}
            if cfg.data_bitrate is not None and cfg.interface in FD_TIMING_INTERFACES:
                del kwargs["bitrate"]
                kwargs["timing"] = can.BitTimingFd.from_sample_point(
                    f_clock=FD_CLOCK_HZ,
                    nom_bitrate=cfg.bitrate,
                    nom_sample_point=cfg.sample_point,
                    data_bitrate=cfg.data_bitrate,
                    data_sample_point=cfg.data_sample_point,
                )
            elif cfg.data_bitrate is not None:
                kwargs.update(fd=True, data_bitrate=cfg.data_bitrate)
            if cfg.listen_only:
                kwargs.update(LISTEN_ONLY_KWARGS[cfg.interface])
            if cfg.receive_own_messages:
                kwargs["receive_own_messages"] = True

            try:
                self._bus = can.Bus(interface=cfg.interface, channel=cfg.channel, **kwargs)
            except can.exceptions.CanInitializationError as exc:
                if cfg.interface != "gs_usb":
                    raise
                raise can.exceptions.CanInitializationError(
                    f"Could not open gs_usb adapter (channel {cfg.channel}): check that the adapter is plugged in, "
                    "runs candleLight/gs_usb firmware (stock vendor firmware often speaks neither gs_usb nor slcan), "
                    f"and is not held by another process. Original error: {exc}"
                ) from exc

    def _teardown_session(self) -> None:
        """Shut down the python-can bus and drop buffered frames, so a reopen never replays the previous session.

        Stops every periodic send first. A caller that needs a quiet bus before the close calls
        ``stop()`` on its own sends; this runs under the transport lock and cannot wait for them.
        """
        if self._bus is None:
            return
        try:
            for periodic in self._periodic_sends:
                periodic._task.stop()
            self._periodic_sends.clear()
            self._bus.shutdown()
            if self._config.interface == "gs_usb":
                _release_gs_usb_device(self._bus)
        finally:
            self._bus = None
            for subscription in self._subscriptions:
                subscription._frames.clear()

    def send(self, arbitration_id: int, data: bytes, is_extended_id: bool = True, is_fd: bool = False) -> None:
        """Send one frame; the caller owns payload encoding. ``is_fd`` sends a CAN FD frame with bit rate switching.

        Raises:
            RuntimeError: Not open, or the bus is listen-only.
        """
        frame = self._tx_frame(arbitration_id, data, is_extended_id, is_fd)
        with self._lock:
            self._require_open_locked().send(frame)

    def send_periodic(
        self, arbitration_id: int, data: bytes, period: float, is_extended_id: bool = True, is_fd: bool = False
    ) -> CanPeriodicSend:
        """Send one frame every ``period`` seconds until the task stops or the bus closes.

        The task's thread sends under this transport's lock. python-can's ``bus.send_periodic``
        gives its tasks a separate lock, so their sends can overlap this transport's sends and
        receives, which vendor drivers such as Vector's do not promise to allow.

        Args:
            arbitration_id (int): CAN identifier of the frame.
            data (bytes): Payload; the caller owns payload encoding.
            period (float): Time between frames, in seconds.
            is_extended_id (bool): Use a 29-bit identifier.
            is_fd (bool): Send a CAN FD frame with bit rate switching.

        Returns:
            CanPeriodicSend: The running send. Call ``stop()`` to end it and ``update()`` to change its payload.

        Raises:
            RuntimeError: Not open, or the bus is listen-only.
        """
        frame = self._tx_frame(arbitration_id, data, is_extended_id, is_fd)
        with self._lock:
            bus = self._require_open_locked()
            # python-can types the lock as threading.Lock but only enters and exits it, which an RLock supports
            task = can.broadcastmanager.ThreadBasedCyclicSendTask(bus, self._lock, frame, period)  # type: ignore[arg-type]
            periodic = CanPeriodicSend(task)
            self._periodic_sends = [*(p for p in self._periodic_sends if not p.stopped), periodic]
            return periodic

    def subscribe(
        self,
        frame_filter: Callable[[can.Message], bool],
        depth: int = DEFAULT_SUBSCRIPTION_DEPTH,
    ) -> CanSubscription:
        """Register a receive filter and return the subscription whose drain() yields the matching frames."""
        with self._lock:
            subscription = CanSubscription(self, frame_filter, depth)
            self._subscriptions.append(subscription)
            return subscription

    def unsubscribe(self, subscription: CanSubscription) -> None:
        """Stop routing frames to ``subscription``; unknown subscriptions are ignored."""
        with self._lock:
            if subscription in self._subscriptions:
                self._subscriptions.remove(subscription)

    def _drain_for(self, subscription: CanSubscription) -> list[can.Message]:
        """Route all pending bus frames to their subscribers, then hand over ``subscription``'s buffer."""
        with self._lock:
            bus = self._require_open_locked()
            while (message := bus.recv(timeout=0.0)) is not None:
                for candidate in self._subscriptions:
                    if candidate._filter(message):
                        candidate._frames.append(message)
            frames = list(subscription._frames)
            subscription._frames.clear()
            return frames

    def _tx_frame(self, arbitration_id: int, data: bytes, is_extended_id: bool, is_fd: bool) -> can.Message:
        """Build a frame to send. Raises ``RuntimeError`` if the bus is listen-only."""
        if self._config.listen_only:
            raise RuntimeError(f"CAN bus {self._config.channel} is listen-only; it cannot send.")
        return can.Message(
            arbitration_id=arbitration_id,
            data=data,
            is_extended_id=is_extended_id,
            is_fd=is_fd,
            bitrate_switch=is_fd,
        )

    def _require_open_locked(self) -> can.BusABC:
        if self._bus is None:
            raise RuntimeError(f"CanTransport is not open. Call open() first. Channel: {self._config.channel}")
        return self._bus
