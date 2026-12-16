from types import SimpleNamespace

import pydantic
import pytest

from instro import InstroPSU
from instro.drivers import VirtualPSU
from instro.lib import Instrument, Measurement
from instro.lib import catalog as catalog_module
from instro.lib.catalog import Catalog, Driver

VIRTUAL_PSU = {
    "device": {"name": "bench"},
    "driver": {"connection_type": "virtual", "name": "VirtualPSU", "num_channels": 2},
}


class _Meter(Instrument):
    def __init__(self, config: pydantic.BaseModel) -> None:
        super().__init__(config.name)  # type: ignore[attr-defined]

    def read(self) -> Measurement:
        return Measurement({f"{self.name}.value": [1.0]}, [1])


class _MeterConfig(pydantic.BaseModel):
    model_config = pydantic.ConfigDict(extra="forbid")
    name: str


METER = Driver(
    id="meters.dmm.Meter",
    category="dmm",
    display_name="Meter",
    implementation=f"{__name__}._Meter",
    config_model=_MeterConfig,
    construct=_Meter,
)


def _entry(name: str, load, dist=None):
    return SimpleNamespace(name=name, value=f"{name}:value", load=load, dist=dist)


def test_builtin_drivers_construct_unopened_instruments_from_pinned_schemas() -> None:
    catalog = Catalog(plugins=False)
    assert "instro.modbus.ModbusDevice" in catalog.drivers
    assert all(driver.construction_supported and driver.config_schema for driver in catalog.drivers.values())
    virtual = catalog.drivers["instro.psu.VirtualPSU"]
    assert virtual.describe()["distribution"] == "instro"
    schema = virtual.config_schema
    assert schema is not None
    assert schema["$defs"]["VirtualPSUDriverConfig"]["properties"]["name"]["const"] == "VirtualPSU"
    with pytest.raises(pydantic.ValidationError):
        catalog.validate("instro.psu.SimulatedPSU", VIRTUAL_PSU)
    psu = catalog.create("instro.psu.VirtualPSU", VIRTUAL_PSU)
    assert isinstance(psu, InstroPSU) and psu.name == "bench" and not psu.background_running


def test_describe_matches_installed_drivers_for_directly_constructed_instruments() -> None:
    catalog = Catalog(plugins=False)
    psu = InstroPSU(name="direct", driver=VirtualPSU(num_channels=1), num_channels=1)
    description = catalog.describe(psu)
    assert description["driver_id"] == "instro.psu.VirtualPSU"
    assert description["implementation"] == "instro.psu.drivers.virtual.VirtualPSU"
    assert description["config_schema"] == catalog.drivers["instro.psu.VirtualPSU"].config_schema
    assert description["channels"] == []
    assert "set_voltage" in {method["name"] for method in description["methods"]}
    unknown = catalog.describe(_Meter(_MeterConfig(name="meter")))
    assert unknown["driver_id"] is None and unknown["config_schema"] is None
    assert [method["name"] for method in unknown["methods"]] == ["read"]


def test_installed_packages_declare_drivers_and_failures_stay_isolated(monkeypatch: pytest.MonkeyPatch) -> None:
    def broken():
        raise ImportError("missing vendor SDK")

    entries = [
        _entry("meters", lambda: [METER], SimpleNamespace(name="meters", version="2.0")),
        _entry("broken", broken),
        _entry("other", lambda: METER),
        _entry("wrong", lambda: ["not a driver"]),
    ]
    monkeypatch.setattr(catalog_module, "entry_points", lambda group: entries)
    catalog = Catalog()
    meter = catalog.drivers["meters.dmm.Meter"]
    assert (meter.distribution, meter.version) == ("meters", "2.0")
    assert catalog.unavailable == {
        "broken": "ImportError: missing vendor SDK",
        "meters.dmm.Meter": "Duplicate driver identifier",
        "wrong": "TypeError: Entry point must provide a Driver or a list of Driver values",
    }
    created = catalog.create("meters.dmm.Meter", {"name": "lab"})
    assert catalog.describe(created)["driver_id"] == "meters.dmm.Meter"
    with pytest.raises(pydantic.ValidationError):
        catalog.validate("meters.dmm.Meter", {"name": "lab", "secret": "x"})


class _Stopping(_Meter):
    @property
    def background_running(self) -> bool:
        return True

    @property
    def channel_names(self) -> tuple[str, ...]:
        raise RuntimeError("No channel buffer exists. Ensure start() was called on this instrument.")


def test_describe_survives_the_daemon_stopping_mid_description() -> None:
    assert Catalog(plugins=False).describe(_Stopping(_MeterConfig(name="m")))["channels"] == []


def test_driver_for_matches_an_implementation_declared_through_a_package_export() -> None:
    exported = Driver(
        id="meters.dmm.Exported",
        category="dmm",
        display_name="Exported",
        implementation=f"{__name__}._ExportedMeter",
        config_model=_MeterConfig,
        construct=_Meter,
    )
    catalog = Catalog(plugins=False)
    catalog.drivers[exported.id] = exported
    assert catalog.driver_for(_Meter(_MeterConfig(name="m"))) is exported


_ExportedMeter = _Meter


class _NoBuffer(_Meter):
    background_running = True

    @property
    def channel_names(self) -> tuple[str, ...]:
        raise AttributeError("'NoneType' object has no attribute 'channel_names'")


def test_describe_survives_the_daemon_stopping_when_asserts_are_stripped() -> None:
    assert Catalog(plugins=False).describe(_NoBuffer(_MeterConfig(name="m")))["channels"] == []
