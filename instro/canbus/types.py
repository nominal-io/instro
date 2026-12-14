"""JSON config for `CanDevice`: which adapter to open, which DBC describes the bus, and which messages to use."""

# No `from __future__ import annotations`: Sphinx resolves a string-typed `timing: TimingConfig`
# ambiguously (the repo has several TimingConfig classes), which fails the strict docs build.

import difflib
import json
from pathlib import Path
from typing import Any, Literal

import cantools
from cantools.database.can import Database, Message
from pydantic import BaseModel, ConfigDict, Field, PrivateAttr

from instro.lib.config import TimingConfig
from instro.lib.transports.can import CanConfig, CanTransport
from instro.lib.types import DeviceInfo


class CanConnectionInfo(BaseModel):
    """The CAN adapter to open. ``build()`` maps the fields onto the transport's `CanConfig`.

    ``serial``, ``listen_only`` and ``data_bitrate`` become python-can bus arguments and win over
    the same key in ``bus_kwargs``.
    """

    model_config = ConfigDict(extra="forbid")

    interface: str
    channel: str | int
    bitrate: int = 500_000
    serial: int | None = Field(
        default=None,
        description="Adapter serial number. With it, channel is the channel on that adapter (Vector: no Hardware Config setup).",
    )
    listen_only: bool = Field(default=False, description="Receive only; do not acknowledge or send frames.")
    data_bitrate: int | None = Field(default=None, description="CAN FD data-phase bit rate in bit/s. Enables CAN FD.")
    bus_kwargs: dict[str, Any] = Field(default_factory=dict)

    def build(self) -> CanTransport:
        """Build a private `CanTransport` for this adapter."""
        # Fold the named fields into a copy of bus_kwargs.
        bus_kwargs = dict(self.bus_kwargs)
        if self.serial is not None:
            bus_kwargs["serial"] = self.serial
        if self.listen_only:
            bus_kwargs["listen_only"] = True
        if self.data_bitrate is not None:
            bus_kwargs["fd"] = True
            bus_kwargs["data_bitrate"] = self.data_bitrate

        # Build the transport.
        return CanTransport(
            CanConfig(channel=self.channel, interface=self.interface, bitrate=self.bitrate, bus_kwargs=bus_kwargs)
        )


class CanDeviceConfig(BaseModel):
    """Complete `CanDevice` configuration. Load from JSON via ``CanDeviceConfig.from_json(path)``.

    Signal definitions (bit layout, scaling, units) come only from the DBC file, which is
    parsed once here so a bad file or a misspelled message name fails before any hardware
    is touched.

    Example:
        >>> config = CanDeviceConfig(
        ...     device=DeviceInfo(name="vehicle_bus"),
        ...     connection=CanConnectionInfo(interface="gs_usb", channel=0),
        ...     dbc=Path("vehicle.dbc"),
        ...     rx_messages=["BMS_Status"],
        ...     tx_messages=["Motor_Command"],
        ... )  # doctest: +SKIP
    """

    model_config = ConfigDict(extra="forbid")

    version: int = 1
    protocol: Literal["can"] = "can"
    device: DeviceInfo
    timing: TimingConfig = Field(
        default_factory=lambda: TimingConfig(poll_interval=0.1),
        description="Background polling. Defaults to a 0.1 s poll interval.",
    )
    connection: CanConnectionInfo | None = None
    dbc: Path = Field(description="DBC file. Relative paths resolve against the JSON file when loaded with from_json.")
    node: str | None = Field(
        default=None,
        description="DBC node this device acts as: it sends the messages that node transmits and receives the others.",
    )
    rx_messages: list[str] | None = Field(
        default=None,
        description="Messages to receive. Omit for every DBC message, or with node, every message it does not transmit.",
    )
    tx_messages: list[str] | None = Field(
        default=None,
        description="Messages this device may send. Omit for every DBC message, or with node, every message it transmits.",
    )

    _database: Database = PrivateAttr()

    def model_post_init(self, __context: Any) -> None:
        """Load the DBC and check the configured node and message names against it."""
        database = cantools.database.load_file(self.dbc)
        if not isinstance(database, Database):
            raise ValueError(f"{self.dbc} is not a CAN database (got {type(database).__name__}).")
        self._database = database

        nodes = [node.name for node in database.nodes]
        if self.node is not None and self.node not in nodes:
            raise ValueError(f"Node '{self.node}' is not in {self.dbc.name}. Available: {nodes}")

        for name in [*(self.rx_messages or []), *(self.tx_messages or [])]:
            self.get_message(name)

    @classmethod
    def from_json(cls, path: Path | str) -> "CanDeviceConfig":
        """Load and validate a config from a JSON file, resolving ``dbc`` relative to that file."""
        path = Path(path)
        raw = json.loads(path.read_text())
        if "dbc" in raw:
            # An absolute dbc path survives the join unchanged.
            raw["dbc"] = path.parent / raw["dbc"]
        return cls.model_validate(raw)

    @property
    def database(self) -> Database:
        """The parsed DBC."""
        return self._database

    @property
    def rx_dbc_messages(self) -> list[Message]:
        """DBC messages to receive: ``rx_messages``, else every message that ``node`` does not transmit."""
        if self.rx_messages is None:
            return [message for message in self._database.messages if self.node not in message.senders]
        return [self.get_message(name) for name in self.rx_messages]

    @property
    def tx_dbc_messages(self) -> list[Message]:
        """DBC messages this device may send: ``tx_messages``, else every message ``node`` transmits, else every message."""
        if self.tx_messages is None:
            return [m for m in self._database.messages if self.node is None or self.node in m.senders]
        return [self.get_message(name) for name in self.tx_messages]

    def get_message(self, name: str) -> Message:
        """Return the DBC message called ``name``. Raises ``KeyError`` naming the closest match if there is none."""
        try:
            return self._database.get_message_by_name(name)
        except KeyError:
            known = [message.name for message in self._database.messages]
            hint = difflib.get_close_matches(name, known, n=1)
            suggestion = f" Did you mean '{hint[0]}'?" if hint else ""
            raise KeyError(f"Message '{name}' is not in {self.dbc.name}.{suggestion} Available: {known}") from None
