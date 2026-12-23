"""Base instrument interface and background daemon support."""

from __future__ import annotations

import contextlib
import functools
import logging
import threading
import time
from collections import deque
from importlib.metadata import version
from typing import TYPE_CHECKING, Callable

from instro.lib import _display
from instro.lib.nominal import _resolve_nominal_client_and_dataset
from instro.lib.publishers import NominalCorePublisher, Publisher
from instro.lib.publishers.channel_buffer import (
    DequeInMemoryPublisher,
)
from instro.lib.types import BackgroundDaemonConfig, Command, Measurement

if TYPE_CHECKING:
    from nominal.core import NominalClient


def publish_command(func: Callable) -> Callable:
    """Decorator that publishes the `Command` returned by an instrument method.

    Channel naming is the call site's responsibility; the wrong return type raises
    rather than silently publishing as the wrong kind.
    """

    @functools.wraps(func)
    def wrapper(self: "Instrument", *args, **kwargs):
        result = func(self, *args, **kwargs)
        if not isinstance(result, Command):
            raise TypeError(f"@publish_command on {func.__qualname__} must return Command, got {type(result).__name__}")
        self.publish(result)
        return result

    return wrapper


def publish_measurement(func: Callable) -> Callable:
    """Decorator that publishes the `Measurement` (or list) returned by an instrument method.

    Lists are published item by item. ``None`` passes through unpublished (e.g.
    a measurement that could not be obtained). Channel naming is the call site's
    responsibility.
    """

    @functools.wraps(func)
    def wrapper(self: "Instrument", *args, **kwargs):
        result = func(self, *args, **kwargs)
        if result is None:
            return None
        items = result if isinstance(result, list) else [result]
        # Validate every item before publishing any of them: a later item failing a check must
        # not leave an earlier item already sent to every publisher with no way to undo it.
        for item in items:
            if not isinstance(item, Measurement):
                raise TypeError(
                    f"@publish_measurement on {func.__qualname__} must return Measurement or list[Measurement], "
                    f"got {type(item).__name__}"
                )
            for channel, values in item.channel_data.items():
                if not values:
                    continue
                # Keeps things performant by only checking the first value, but raises if the first value is not a valid type.
                if not isinstance(values[0], (int, float, str)):
                    raise TypeError(
                        f"@publish_measurement on {func.__qualname__} got a non-int/float/str value "
                        f"{values[0]!r} ({type(values[0]).__name__}) on channel '{channel}'"
                    )
        for item in items:
            self.publish(item)
        return result

    return wrapper


logger = logging.getLogger(__name__)


class _Registration:
    """One call to :func:`on_instrument_created`; compared by identity so each remover removes only its own."""

    __slots__ = ("callback",)

    def __init__(self, callback: Callable[[Instrument], None]) -> None:
        self.callback = callback


_creation_callbacks: list[_Registration] = []


def on_instrument_created(callback: Callable[[Instrument], None]) -> Callable[[], None]:
    """Call ``callback`` with every instrument constructed after registration.

    The callback runs once per instance, on the constructing thread, after the outermost
    ``__init__`` returns, so subclass state such as the driver is in place. It does not run
    when construction raises. An exception from the callback is logged and does not affect
    construction or the other callbacks.

    Args:
        callback: Receives the newly constructed :class:`Instrument`.

    Returns:
        Callable[[], None]: Removes the registration; calling it again does nothing.

    Example::

        from instro import InstroPSU
        from instro.drivers import VirtualPSU
        from instro.lib import on_instrument_created

        created = []
        remove = on_instrument_created(created.append)
        psu = InstroPSU(name="bench", driver=VirtualPSU(num_channels=1), num_channels=1)
        remove()
        assert created == [psu]
    """
    registration = _Registration(callback)
    _creation_callbacks.append(registration)

    def remove() -> None:
        with contextlib.suppress(ValueError):
            _creation_callbacks.remove(registration)

    return remove


def _announce_construction(init: Callable) -> Callable:
    @functools.wraps(init)
    def wrapper(self: Instrument, *args, **kwargs) -> None:
        if self.__dict__.get("_instro_constructing"):
            init(self, *args, **kwargs)
            return
        self.__dict__["_instro_constructing"] = True
        try:
            init(self, *args, **kwargs)
        finally:
            del self.__dict__["_instro_constructing"]
        for registration in list(_creation_callbacks):
            callback = registration.callback
            try:
                callback(self)
            except Exception:
                logger.exception("Instrument creation callback %r failed for '%s'", callback, self.name)

    return wrapper


class Instrument:
    """Base class for Nominal instrument interfaces. Owns publishing and the background daemon."""

    def __init_subclass__(cls, **kwargs) -> None:
        """Report construction of subclass instances to :func:`on_instrument_created` callbacks."""
        super().__init_subclass__(**kwargs)
        if "__init__" in cls.__dict__:
            cls.__init__ = _announce_construction(cls.__dict__["__init__"])  # type: ignore[method-assign]

    @_announce_construction
    def __init__(
        self,
        name: str,
        publishers: list[Publisher] | None = None,
        background_config: BackgroundDaemonConfig | None = None,
        legacy_naming: bool = False,
        **kwargs,
    ):
        """Initialize an Instrument.

        Args:
            name: Channel-name prefix for published data.
            publishers: Publishers that receive emitted Measurement/Command data.
            background_config: Background-daemon settings; default if omitted.
            legacy_naming: When True, publish channels under their pre-v1.0 names
                (e.g. ``main.ch1_v`` instead of ``main.ch1.voltage`` for PSU) for
                dashboards or recorded datasets keyed on those names. The setting is
                all-or-nothing per instrument. PSU, ELoad, I2C, InstroScope, and DAQ
                digital channels honor the flag; the categories with no v1.0 rename
                (DMM, Modbus, DAQ analog and relay channels) ignore it. Scheduled for
                removal in v2.0.
            **kwargs: Default tags applied to every emitted
                :class:`~instro.lib.types.Measurement` or
                :class:`~instro.lib.types.Command`.
                Pass ``dataset_rid="<rid>"`` to auto-create a NominalCorePublisher. It uses the
                on-disk ``"default"`` Nominal profile, unless you also pass ``nominal_profile="<name>"``
                or an existing ``nominal_client=NominalClient(...)``. These three keywords are not tags.
        """
        self.name = name
        self.legacy_naming = legacy_naming

        self.publishers = publishers or []
        self.default_tags: dict[str, str] = {}
        # Serializes driver calls across threads (user calls and the background daemon).
        # Not re-entrant: never hold it while calling a public method or joining the daemon.
        self._resource_lock = threading.Lock()

        self._add_package_tags()

        self._background_config = background_config or BackgroundDaemonConfig()
        self._background_thread: threading.Thread | None = None
        self._background_stop_event = threading.Event()
        self._background_methods: list[tuple[Callable, tuple, dict]] = []
        # Used to determine whether requested interval is achievable or not
        self._daemon_work_times: deque[float] = deque(maxlen=10)
        self._interval_warning_issued = False

        self._channel_buffer_length: int = 10
        self._channel_buffer: DequeInMemoryPublisher | None = None

        self._process_kwargs(**kwargs)
        logger.info(
            "Initialized instrument '%s' (n_publishers=%d, default_tag_keys=%s)",
            self.name,
            len(self.publishers),
            sorted(self.default_tags.keys()),
        )

    def _process_kwargs(self, **kwargs):
        """Route the Nominal kwargs to a NominalCorePublisher; store the rest as default tags."""
        dataset_rid = kwargs.pop("dataset_rid", None)
        nominal_options = {key: kwargs.pop(key) for key in ("nominal_profile", "nominal_client") if key in kwargs}
        if nominal_options and dataset_rid is None:
            raise ValueError(f"{' and '.join(sorted(nominal_options))} only apply together with dataset_rid.")
        if dataset_rid is not None:
            self._add_core_publisher(dataset_rid, **nominal_options)

        for key, value in kwargs.items():
            self.default_tags[key] = str(value)

    def _add_package_tags(self):
        """Tag every publication with this distribution's name and version."""
        try:
            module = self.__class__.__module__
            if module:
                module_name = module.split(".")[0].replace("_", "-")
                self.default_tags[module_name] = version(module_name)
            else:
                pass
        except Exception:
            pass

    def add_publisher(self, publisher: Publisher):
        """Register a publisher to receive this instrument's Measurement/Command data."""
        self.publishers.append(publisher)
        logger.info(
            "Added publisher '%s' to instrument '%s' (n_publishers=%d)",
            publisher.__class__.__name__,
            self.name,
            len(self.publishers),
        )

    def _add_core_publisher(
        self, rid: str, nominal_profile: str | None = None, nominal_client: NominalClient | None = None
    ):
        """Attach a NominalCorePublisher for ``rid`` (typically triggered by ``dataset_rid=``)."""
        logger.info("Adding NominalCorePublisher to instrument '%s' for dataset RID '%s'", self.name, rid)
        if nominal_client is None:
            self.add_publisher(NominalCorePublisher(rid, profile=nominal_profile))
            return
        _, dataset = _resolve_nominal_client_and_dataset(rid, nominal_profile, client=nominal_client)
        self.add_publisher(NominalCorePublisher(dataset))

    def publish(self, data: Measurement | Command, **kwargs):
        """Fan ``data`` out to every configured publisher; ``kwargs`` pass through."""
        for publisher in self.publishers:
            publisher.publish(data, **kwargs)

    def _package_command(self, channel: str, data: float | bool | str, timestamp: int, **kwargs) -> Command:
        """Build a single-channel `Command` namespaced under this instrument.

        The published channel key is ``{self.name}.{channel}``. The caller writes the
        full descriptor including any ``.cmd`` suffix, so the literal published name
        appears at the call site (e.g. ``f"ch{channel}.voltage.cmd"``).
        """
        if not isinstance(data, (float, str)):
            data = float(data)
        return Command(
            channel_data={f"{self.name}.{channel}": data},
            timestamp=timestamp,
            tags={**self.default_tags, **kwargs},
        )

    def _package_measurement(self, channel: str, data: float | bool | str, timestamp: int, **kwargs) -> Measurement:
        """Build a single-channel `Measurement` namespaced under this instrument.

        The published channel key is ``{self.name}.{channel}``. The caller writes the
        full descriptor, so the literal published name appears at the call site.
        """
        values: list[float] | list[str]
        if isinstance(data, str):
            values = [data]
        else:
            values = [float(data)]
        return Measurement(
            channel_data={f"{self.name}.{channel}": values},
            timestamps=[timestamp],
            tags={**self.default_tags, **kwargs},
        )

    @publish_measurement
    def _publish_daemon_timing(self, loop_time_s: float, work_time_s: float, timestamp: int) -> Measurement:
        """Publish per-iteration diagnostic timing from the background daemon loop."""
        return Measurement(
            channel_data={
                f"{self.name}.loop_time": [loop_time_s],
                f"{self.name}.daemon_work_time": [work_time_s],
            },
            timestamps=[timestamp],
            tags={**self.default_tags},
        )

    def _open_driver(self) -> None:
        """Open ``self._driver`` under the resource lock, so it waits for in-flight driver calls."""
        with self._resource_lock:
            self._driver.open()  # type: ignore[attr-defined]

    def _close_driver(self) -> None:
        """Close ``self._driver`` under the resource lock; call after ``super().close()`` joins the daemon."""
        with self._resource_lock:
            self._driver.close()  # type: ignore[attr-defined]

    def open(self) -> None:
        """No-op base hook. Category subclasses override to open their transport."""

    def close(self) -> None:
        """Stop the background daemon and close every publisher.

        Category subclasses override to also close their transport, calling
        ``super().close()`` to keep daemon and publisher cleanup running.
        """
        logger.info("Closing instrument '%s'", self.name)
        self.stop()

        logger.info("Closing %d publishers for instrument '%s'", len(self.publishers), self.name)
        for publisher in self.publishers:
            logger.info(
                "Closing publisher '%s' for instrument '%s'",
                publisher.__class__.__name__,
                self.name,
            )
            publisher.close()
        logger.info("Closed instrument '%s'", self.name)

    def __enter__(self) -> "Instrument":
        """Open the instrument on entry to a ``with`` block."""
        self.open()
        return self

    def __exit__(self, exc_type, exc, tb) -> None:
        """Close the instrument when leaving the ``with`` block."""
        self.close()

    @property
    def background_interval(self):
        """Seconds between background daemon iterations (0 = no wait)."""
        return self._background_config.interval

    @background_interval.setter
    def background_interval(self, seconds: float):
        self._background_config.interval = seconds
        self._reset_daemon_timing()

    def _reset_daemon_timing(self):
        """Drop the timing window and re-arm the warning so cycles are judged against the current interval."""
        # Create new deque so we don't risk clearing the queue used by the daemon for averaging
        self._daemon_work_times = deque(maxlen=self._daemon_work_times.maxlen)
        self._interval_warning_issued = False

    def add_background_daemon_function(self, method: Callable, *args, **kwargs):
        """Append ``method`` to the daemon's call list. Use ``define_background_daemon`` to replace instead."""
        self._background_methods.append((method, args, kwargs))
        self._reset_daemon_timing()

    def _setup_channel_buffer(self, buffer_length: int):
        # Create a channel buffer if one doesn't already exist. Add it to list of publishers.
        if self._channel_buffer is None:
            self._channel_buffer = DequeInMemoryPublisher(buffer_length)
        if self._channel_buffer not in self.publishers:
            logger.info("Setting up channel buffer for instrument '%s' (length=%d)", self.name, buffer_length)
            self.add_publisher(self._channel_buffer)

    def start(self):
        """Start the background daemon thread. No-op if already running."""
        # Check if a thread is already running
        if self._background_thread and self._background_thread.is_alive():
            logger.info("Background daemon already running for instrument '%s'", self.name)
            return

        self._setup_channel_buffer(self._channel_buffer_length)

        self._reset_daemon_timing()

        self._background_stop_event.clear()
        self._background_thread = threading.Thread(
            target=self._background_daemon_loop, daemon=True, name=f"{self.name}_background"
        )
        self._background_thread.start()
        logger.info(
            "Started background daemon for instrument '%s' (thread=%s, interval_s=%s)",
            self.name,
            self._background_thread.name,
            self._background_config.interval,
        )

    def stop(self):
        """Signal the background daemon to stop and join it. No-op if not running."""
        if self._background_thread and self._background_thread.is_alive():
            logger.info("Stopping background daemon for instrument '%s'", self.name)
            self._background_stop_event.set()
            self._background_thread.join()

            # close() wakes blocked get_channel() waiters but is one-way, so drop the
            # buffer entirely; the next start() builds and registers a fresh one.
            assert self._channel_buffer
            self._channel_buffer.close()
            if self._channel_buffer in self.publishers:
                self.publishers.remove(self._channel_buffer)
            self._channel_buffer = None
            logger.info("Stopped background daemon for instrument '%s'", self.name)
        else:
            logger.info("Background daemon not running for instrument '%s'; stop() is a no-op", self.name)

    def get_channel(
        self, channel_name: str, length: int = 1, wait_for_new_samples: bool = False, timeout: float = 10.0
    ) -> Measurement:
        """Return the most recent ``length`` samples for ``channel_name`` from the in-memory buffer.

        If the channel does not exist yet, or no sample is available, the code will always block until ``timeout`` expires.

        Args:
            channel_name: Name of the channel to retrieve.
            length: Number of trailing samples to return.
            wait_for_new_samples: Block until at least ``length`` new values arrive.
            timeout: Seconds to wait when insufficient data exists or ``wait_for_new_samples=True``.

        Raises:
            RuntimeError: No background buffer; ``start()`` was not called.
            ChannelNotFoundError:
                channel had no values and no data appeared before ``timeout``.
                ``wait_for_new_samples=True`` and channel did not appear within ``timeout``.
            ChannelValueTimeoutError: ``wait_for_new_samples=True`` and values did not arrive within ``timeout``.
        """
        if self._background_thread and self._background_thread.is_alive():
            assert self._channel_buffer
            if not channel_name.startswith(f"{self.name}."):
                channel_name = f"{self.name}.{channel_name}"
            return self._channel_buffer.get(channel_name, length, wait_for_new_samples, timeout)

        raise RuntimeError("No channel buffer exists. Ensure start() was called on this instrument.")

    def get_single_channel_value(self, channel_name: str) -> float | str | None:
        """Return the most recent sample for ``channel_name`` from the in-memory buffer.

        This will not wait, if data is not available then ``None`` is returned.

        Args:
            channel_name: Name of the channel to retrieve.

        Raises:
            RuntimeError: No background buffer; ``start()`` was not called.
        """
        try:
            cached_measurement = self.get_channel(channel_name, length=1, wait_for_new_samples=False, timeout=0)
            return cached_measurement.latest
        except RuntimeError:  # expect: this means instrument not started, good to report
            raise
        except:  # other exceptions just mean data isn't available
            pass

        return None

    @property
    def background_running(self) -> bool:
        """Whether the background daemon thread is running."""
        return self._background_thread is not None and self._background_thread.is_alive()

    def __repr__(self) -> str:
        """Summarize the instrument from in-memory state; never talks to the hardware."""
        parts = [f"name={self.name!r}"]
        driver = getattr(self, "_driver", None)
        if driver is not None:
            parts.append(f"driver={type(driver).__name__}")
        parts.append(f"publishers=[{', '.join(type(p).__name__ for p in self.publishers)}]")
        parts.append(f"background_running={self.background_running}")
        return f"{type(self).__name__}({', '.join(parts)})"

    def _display_fields(self) -> list[tuple[str, str | None]]:
        """Category-specific rows for the notebook card, as label and escaped HTML. Must not talk to the hardware."""
        return []

    def _background_text(self) -> str:
        interval = self._background_config.interval
        cadence = "free-running" if interval <= 0 else f"every {_display.seconds(interval)}"
        return f"running, {cadence}" if self.background_running else f"stopped ({cadence} when started)"

    def _channels_section(self, latest: dict[str, tuple[int, float | str]]) -> _display.Section:
        prefix = f"{self.name}."
        return _display.Section(
            "Channels",
            [
                [
                    _display.code(name.removeprefix(prefix)),
                    _display.value(sample),
                    _display.timestamp(timestamp),
                ]
                for name, (timestamp, sample) in latest.items()
            ],
            columns=("Channel", "Latest", "Time"),
        )

    def _repr_html_(self) -> str | None:
        """Show the instrument as a notebook card, built from in-memory state; never talks to the hardware."""
        driver = getattr(self, "_driver", None)
        # Only categories with numbered channels (PSU, scope, AWG) set this.
        num_channels = getattr(self, "_num_channels", None)
        # Read once: stop() can drop the buffer from another thread while the card is built.
        buffer = self._channel_buffer if self.background_running else None
        latest = buffer.latest() if buffer is not None else {}
        loop_time = latest.get(f"{self.name}.loop_time")
        return _display.render(
            kind=type(self).__name__,
            title=self.name,
            fallback=repr(self),
            fields=[
                ("Driver", _display.code(type(driver).__name__) if driver is not None else None),
                ("Channel count", _display.escape(num_channels) if num_channels is not None else None),
                *self._display_fields(),
                ("Background", self._background_text()),
                ("Loop time", _display.seconds(float(loop_time[1])) if loop_time else None),
                ("Legacy naming", "on" if self.legacy_naming else None),
            ],
            sections=[
                _display.Section("Publishers", [[_display.summary(p)] for p in self.publishers]),
                _display.built("Channels", lambda: self._channels_section(latest)),
                _display.properties_section(self.default_tags, title="Default tags"),
            ],
            badges=["running"] if self.background_running else [],
        )

    @property
    def channel_names(self) -> tuple[str, ...]:
        """Return an insertion-ordered snapshot of all published channel names.

        Names are complete after one full daemon iteration: {name}.loop_time publishes
        every iteration, so call get_channel("loop_time", wait_for_new_samples=True)
        then read channel_names to ensure the complete set has arrived.

        Raises:
            RuntimeError: No background buffer; ``start()`` was not called.
        """
        if self._background_thread and self._background_thread.is_alive():
            assert self._channel_buffer
            return self._channel_buffer.channel_names

        raise RuntimeError("No channel buffer exists. Ensure start() was called on this instrument.")

    def _background_daemon_loop(self):
        """Daemon loop: run registered functions every ``background_interval``, publish loop timing."""
        while not self._background_stop_event.is_set():
            daemon_loop_start = time.time_ns()
            self._background_daemon()
            daemon_work_stop = time.time_ns()

            daemon_work_time_s = (daemon_work_stop - daemon_loop_start) * 1e-9
            self._check_achievable_interval(daemon_work_time_s)
            self._background_stop_event.wait(max(0, self._background_config.interval - daemon_work_time_s))

            daemon_loop_stop = time.time_ns()
            daemon_loop_time_s = (daemon_loop_stop - daemon_loop_start) * 1e-9
            self._publish_daemon_timing(daemon_loop_time_s, daemon_work_time_s, daemon_loop_stop)

    def _check_achievable_interval(self, work_time_s: float):
        """Warn once if the averaged work time shows the requested interval isn't achievable.

        This doesn't give timing guarantees about the background daemon rate,
        just warn when work_time > requested interval.
        """
        # An interval of 0 asks for free-running, so there is no rate to fall short of.
        if self._background_config.interval <= 0:
            return

        # Grab current version of work times so we don't have race condition between length check and division
        work_times = self._daemon_work_times
        work_times.append(work_time_s)
        if self._interval_warning_issued or len(work_times) != work_times.maxlen:
            return

        average_work_time_s = sum(work_times) / len(work_times)
        if average_work_time_s <= self._background_config.interval:
            return

        logger.warning(
            "Background daemon for instrument '%s' cannot achieve the requested interval of %.6f s; "
            "set background daemon interval to value greater than %.6f, which was the average work time.",
            self.name,
            self._background_config.interval,
            average_work_time_s,
        )
        self._interval_warning_issued = True

    def _background_daemon(self):
        """Invoke each registered daemon function once.

        Exceptions are caught per-function so one bad daemon doesn't stop the others.
        """
        for method, args, kwargs in self._background_methods:
            try:
                method(*args, **kwargs)
            except Exception as e:
                if self._background_stop_event.is_set():
                    return
                logger.exception(
                    "Background daemon error in instrument '%s' while calling %s: %s",
                    self.name,
                    method.__name__,
                    e,
                )

    def define_background_daemon(self, method: Callable, *args, **kwargs):
        """Replace all daemon functions with a single ``method`` (called with the given args)."""
        self._background_methods.clear()
        self.add_background_daemon_function(method, *args, **kwargs)
