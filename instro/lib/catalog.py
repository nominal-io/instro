"""Installed drivers that can be configured, constructed, and described without driver-specific code.

The catalog lists the built-in drivers of the configurable categories, config-driven Modbus, and
the drivers that installed packages declare in the ``instro.drivers`` entry-point group. Listing
the catalog imports modules only; it never constructs a driver or opens a connection.
"""

from __future__ import annotations

import functools
import importlib
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, replace
from importlib.metadata import entry_points, packages_distributions, version
from typing import Any, Literal, cast

from pydantic import BaseModel, create_model

from instro.lib.instrument import Instrument
from instro.lib.methods import methods
from instro.lib.registry import iter_driver_entries

__all__ = ["Catalog", "Driver"]

ENTRY_POINT_GROUP = "instro.drivers"

_HALS = {
    "psu": ("PSUConfig", "InstroPSU"),
    "dmm": ("DMMConfig", "InstroDMM"),
    "eload": ("ELoadConfig", "InstroELoad"),
    "scope": ("ScopeConfig", "InstroScope"),
    "awg": ("AWGConfig", "InstroAWG"),
}


@dataclass(frozen=True)
class Driver:
    """An installed driver: how to configure it and how to construct an instrument from that configuration.

    Packages declare drivers by exposing a ``Driver``, or a list of them, through an ``instro.drivers``
    entry point. ``distribution`` and ``version`` default to the declaring package's metadata.

    Attributes:
        id: Stable, unique identifier, conventionally ``<distribution>.<category>.<name>``.
        category: Instrument category, such as ``"psu"``, or a package-defined category.
        display_name: Short human-readable name.
        implementation: Dotted import path of the class that identifies instances of this driver:
            the driver class for category instruments, otherwise the instrument class.
        config_model: Pydantic model of the construction configuration, or ``None``.
        construct: Builds an unopened instrument from a validated ``config_model`` instance, or ``None``.
        distribution: Name of the distribution that provides the driver.
        version: Version of that distribution.

    Example::

        from instro.lib.catalog import Driver
        from my_package import MyMeter, MyMeterConfig

        DRIVER = Driver(
            id="my-package.dmm.MyMeter",
            category="dmm",
            display_name="MyMeter",
            implementation="my_package.MyMeter",
            config_model=MyMeterConfig,
            construct=lambda config: MyMeter(config=config),
        )
    """

    id: str
    category: str
    display_name: str
    implementation: str
    config_model: type[BaseModel] | None = None
    construct: Callable[[Any], Instrument] | None = None
    distribution: str = ""
    version: str = ""

    @property
    def construction_supported(self) -> bool:
        """Whether instruments can be constructed from a configuration."""
        return self.config_model is not None and self.construct is not None

    @property
    def config_schema(self) -> dict[str, Any] | None:
        """JSON Schema of the construction configuration, or ``None``."""
        return None if self.config_model is None else self.config_model.model_json_schema()

    def describe(self) -> dict[str, Any]:
        """Return the driver's identity, ``construction_supported`` and ``config_schema`` as JSON data."""
        return {
            "id": self.id,
            "category": self.category,
            "display_name": self.display_name,
            "implementation": self.implementation,
            "distribution": self.distribution,
            "version": self.version,
            "construction_supported": self.construction_supported,
            "config_schema": self.config_schema,
        }


class Catalog:
    """Installed drivers, keyed by identifier.

    Attributes:
        drivers: Installed drivers by identifier, in identifier order.
        unavailable: Entry-point names, or duplicated driver identifiers, that were skipped,
            each with the reason.
    """

    def __init__(self, *, plugins: bool = True) -> None:
        """Load the built-in drivers and, optionally, those declared by installed packages.

        Entry points are trusted installed code. One that fails to load, declares something other
        than ``Driver`` values, or reuses an identifier is skipped and recorded in ``unavailable``.

        Args:
            plugins: Whether to load ``instro.drivers`` entry points.

        Example::

            from instro.lib.catalog import Catalog

            catalog = Catalog()
            psu = catalog.create("instro.psu.VirtualPSU", {
                "device": {"name": "bench"},
                "driver": {"connection_type": "virtual", "name": "VirtualPSU", "num_channels": 1},
            })
            psu.open()
        """
        self.drivers: dict[str, Driver] = {}
        self.unavailable: dict[str, str] = {}
        for driver in _builtin_drivers():
            self.drivers[driver.id] = driver
        if plugins:
            for entry in sorted(entry_points(group=ENTRY_POINT_GROUP), key=lambda item: (item.name, item.value)):
                try:
                    declared = _declared(entry.load())
                except Exception as error:
                    self.unavailable[entry.name] = f"{type(error).__name__}: {error}"
                    continue
                for driver in declared:
                    if driver.id in self.drivers:
                        self.unavailable[driver.id] = "Duplicate driver identifier"
                        continue
                    if entry.dist is not None:
                        driver = replace(
                            driver,
                            distribution=driver.distribution or entry.dist.name,
                            version=driver.version or entry.dist.version,
                        )
                    self.drivers[driver.id] = driver
        self.drivers = dict(sorted(self.drivers.items()))

    def validate(self, driver_id: str, config: Mapping[str, Any] | BaseModel) -> BaseModel:
        """Validate a construction configuration without constructing anything.

        Returns:
            BaseModel: The validated configuration. It may hold credentials; keep it private.

        Raises:
            KeyError: No driver has this identifier.
            ValueError: The driver does not support construction.
            pydantic.ValidationError: The configuration is invalid.
        """
        driver = self.drivers[driver_id]
        if driver.config_model is None or driver.construct is None:
            raise ValueError(f"{driver_id} does not support construction")
        if isinstance(config, driver.config_model):
            return config
        if isinstance(config, BaseModel):
            config = config.model_dump()
        return driver.config_model.model_validate(dict(config))

    def create(self, driver_id: str, config: Mapping[str, Any] | BaseModel) -> Instrument:
        """Validate ``config`` and construct an unopened instrument in this process.

        The caller owns the instrument: open, start, stop and close it as with direct construction.

        Raises:
            KeyError: No driver has this identifier.
            ValueError: The driver does not support construction.
            TypeError: The driver's constructor did not return an ``Instrument``.
            pydantic.ValidationError: The configuration is invalid.
        """
        validated = self.validate(driver_id, config)
        construct = cast(Callable[[Any], Instrument], self.drivers[driver_id].construct)
        instrument = construct(validated)
        if not isinstance(instrument, Instrument):
            raise TypeError(f"{driver_id} constructed {type(instrument).__name__}, not an Instrument")
        return instrument

    def driver_for(self, instrument: Instrument) -> Driver | None:
        """Return the installed driver whose ``implementation`` matches ``instrument``, if any."""
        implementation = _implementation(instrument)
        target = type(getattr(instrument, "_driver", None) or instrument)
        return next(
            (
                driver
                for driver in self.drivers.values()
                if driver.implementation == implementation or _resolve(driver.implementation) is target
            ),
            None,
        )

    def describe(self, instrument: Instrument) -> dict[str, Any]:
        """Describe any instrument, however it was constructed, as JSON data.

        The description never calls the instrument or its driver.

        Returns:
            dict[str, Any]: ``name``; ``driver_id``, ``category`` and ``config_schema`` from the matching
            installed driver, or ``None``; ``implementation``; ``distribution`` and ``version`` of the
            package that provides the implementation; ``channels``, the channel names published so far
            (empty until the background daemon runs); and ``methods``, each as
            :meth:`~instro.lib.methods.Method.describe` returns it.
        """
        driver = self.driver_for(instrument)
        implementation = _implementation(instrument)
        distribution, distribution_version = _distribution(implementation)
        return {
            "name": instrument.name,
            "driver_id": None if driver is None else driver.id,
            "category": None if driver is None else driver.category,
            "implementation": implementation,
            "distribution": distribution if driver is None else driver.distribution,
            "version": distribution_version if driver is None else driver.version,
            "config_schema": None if driver is None else driver.config_schema,
            "channels": _channel_names(instrument),
            "methods": [method.describe() for method in methods(instrument).values()],
        }


def _channel_names(instrument: Instrument) -> list[str]:
    if not instrument.background_running:
        return []
    try:
        return list(instrument.channel_names)
    except (RuntimeError, AssertionError, AttributeError):
        return []


def _declared(loaded: object) -> list[Driver]:
    items: list[object] = [loaded] if isinstance(loaded, Driver) else list(cast(Iterable[object], loaded))
    drivers = [item for item in items if isinstance(item, Driver)]
    if len(drivers) != len(items):
        raise TypeError("Entry point must provide a Driver or a list of Driver values")
    return drivers


@functools.cache
def _resolve(path: str) -> type | None:
    """Import the class a dotted path names, which may be a package re-export; ``None`` if it cannot be imported."""
    module_name, _, qualname = path.rpartition(".")
    try:
        found: Any = importlib.import_module(module_name)
        found = getattr(found, qualname)
    except (ImportError, AttributeError, ValueError):
        return None
    return found if isinstance(found, type) else None


def _implementation(instrument: Instrument) -> str:
    target = getattr(instrument, "_driver", None) or instrument
    return f"{type(target).__module__}.{type(target).__qualname__}"


@functools.cache
def _distribution(implementation: str) -> tuple[str | None, str | None]:
    names = packages_distributions().get(implementation.split(".", 1)[0], [])
    if not names:
        return None, None
    return names[0], version(names[0])


def _construct(instrument_class: type[Instrument], config: BaseModel) -> Instrument:
    return instrument_class(config=config)  # type: ignore[call-arg]


def _builtin_drivers() -> list[Driver]:
    instro_version = version("instro")
    drivers = []
    for category, name, entry in iter_driver_entries():
        model_name, hal_name = _HALS[category]
        config_module = importlib.import_module(f"instro.{category}.config")
        hal = getattr(importlib.import_module(f"instro.{category}.{category}"), hal_name)
        virtual = name.startswith("Virtual") and hasattr(config_module, "VirtualDriverConfig")
        driver_base = getattr(config_module, "VirtualDriverConfig" if virtual else "VisaDriverConfig")
        driver_model = create_model(f"{name}DriverConfig", __base__=driver_base, name=(cast(Any, Literal[name]), name))
        config_model = create_model(
            f"{name}Config", __base__=getattr(config_module, model_name), driver=(driver_model, ...)
        )
        drivers.append(
            Driver(
                id=f"instro.{category}.{name}",
                category=category,
                display_name=name,
                implementation=entry.path,
                config_model=config_model,
                construct=functools.partial(_construct, hal),
                distribution="instro",
                version=instro_version,
            )
        )
    from instro.modbus.modbus import ModbusDevice
    from instro.modbus.types import ModbusConfig, _ConnectionConfig

    drivers.append(
        Driver(
            id="instro.modbus.ModbusDevice",
            category="modbus",
            display_name="ModbusDevice",
            implementation="instro.modbus.modbus.ModbusDevice",
            config_model=create_model(
                "ModbusDeviceConfig", __base__=ModbusConfig, connection=(cast(Any, _ConnectionConfig), ...)
            ),
            construct=functools.partial(_construct, ModbusDevice),
            distribution="instro",
            version=instro_version,
        )
    )
    return drivers
