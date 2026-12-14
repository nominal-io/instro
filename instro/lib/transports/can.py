"""CAN transport driver. Wraps python-can; callers own frame encoding, this owns I/O, receive demux, and locking."""

from __future__ import annotations

import collections
import dataclasses
import logging
from typing import Any, Callable

import can

from instro.lib.transports.transport_base import TransportBase

logger = logging.getLogger(__name__)

DEFAULT_SUBSCRIPTION_DEPTH = 512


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
    """

    channel: str | int
    interface: str
    bitrate: int = 500_000
    bus_kwargs: dict[str, Any] = dataclasses.field(default_factory=dict)


class CanSubscription:
    """A subscriber's view of the shared bus: drained frames matching its filter, oldest dropped when full."""

    def __init__(self, transport: CanTransport, frame_filter: Callable[[can.Message], bool], depth: int) -> None:
        self._transport = transport
        self._filter = frame_filter
        self._frames: collections.deque[can.Message] = collections.deque(maxlen=depth)

    def drain(self) -> list[can.Message]:
        """Pull pending bus frames through the demux and return this subscription's matches, oldest first."""
        return self._transport._drain_for(self)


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
        self._periodic_tasks: list[can.broadcastmanager.ThreadBasedCyclicSendTask] = []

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
            try:
                self._bus = can.Bus(interface=cfg.interface, channel=cfg.channel, bitrate=cfg.bitrate, **cfg.bus_kwargs)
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

        Stops every periodic send first. A caller that needs a quiet bus before the close stops
        and joins its own tasks; this runs under the transport lock and cannot wait for them.
        """
        if self._bus is None:
            return
        try:
            for task in self._periodic_tasks:
                task.stop()
            self._periodic_tasks.clear()
            self._bus.shutdown()
            if self._config.interface == "gs_usb":
                _release_gs_usb_device(self._bus)
        finally:
            self._bus = None
            for subscription in self._subscriptions:
                subscription._frames.clear()

    def send(self, arbitration_id: int, data: bytes, is_extended_id: bool = True, is_fd: bool = False) -> None:
        """Send one frame; the caller owns payload encoding. ``is_fd`` sends a CAN FD frame with bit rate switching."""
        with self._lock:
            bus = self._require_open_locked()
            bus.send(
                can.Message(
                    arbitration_id=arbitration_id,
                    data=data,
                    is_extended_id=is_extended_id,
                    is_fd=is_fd,
                    bitrate_switch=is_fd,
                )
            )

    def send_periodic(
        self, arbitration_id: int, data: bytes, period: float, is_extended_id: bool = True, is_fd: bool = False
    ) -> can.broadcastmanager.ThreadBasedCyclicSendTask:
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
            can.broadcastmanager.ThreadBasedCyclicSendTask: The running task. Call ``stop()`` to end it
            and ``modify_data()`` to change its payload.
        """
        with self._lock:
            bus = self._require_open_locked()
            message = can.Message(
                arbitration_id=arbitration_id,
                data=data,
                is_extended_id=is_extended_id,
                is_fd=is_fd,
                bitrate_switch=is_fd,
            )
            # python-can types the lock as threading.Lock but only enters and exits it, which an RLock supports
            task = can.broadcastmanager.ThreadBasedCyclicSendTask(bus, self._lock, message, period)  # type: ignore[arg-type]
            self._periodic_tasks = [*(t for t in self._periodic_tasks if not t.stopped), task]
            return task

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

    def _require_open_locked(self) -> can.BusABC:
        if self._bus is None:
            raise RuntimeError(f"CanTransport is not open. Call open() first. Channel: {self._config.channel}")
        return self._bus
