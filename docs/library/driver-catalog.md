---
myst:
  html_meta:
    description: "List installed drivers, construct instruments from a configuration, and call their methods with JSON arguments."
---

# Driver catalog

{.lead}
List installed drivers, construct instruments from a configuration, and call their methods with JSON arguments, without code for each driver

Applications and agents that work with instruments they don't know in advance use the catalog. Listing it imports modules only: it never constructs a driver or connects to hardware.

## Construct an instrument from a configuration

```python
from instro.lib.catalog import Catalog

catalog = Catalog()
for driver in catalog.drivers.values():
    print(driver.id, driver.distribution, driver.version, driver.construction_supported)

config = {
    "device": {"name": "bench"},
    "driver": {"connection_type": "virtual", "name": "VirtualPSU", "num_channels": 1},
}
catalog.validate("instro.psu.VirtualPSU", config)
psu = catalog.create("instro.psu.VirtualPSU", config)
psu.open()
```

{py:attr}`Driver.config_schema <instro.lib.catalog.Driver.config_schema>` is the JSON Schema of the driver's construction configuration. For the built-in categories it is the category's [configuration file](/library/config-files.md) format with `driver.name` fixed to that driver. `validate` returns the validated model without constructing anything; it can hold credentials, so keep it private. `create` returns an unopened instrument that you own, exactly as direct construction does.

The catalog covers the PSU, DMM, ELoad, scope and AWG vendor registries and config-driven Modbus.

Install `instro[opcua]` to add [OPC UA](/library/protocols/opcua.md) to the catalog. Use the fields from `OpcUaDeviceConfig` and an optional `name` for the instrument. The name defaults to `OpcUaDevice`.

```python
device = catalog.create(
    "instro-opcua.opcua.OpcUaDevice",
    {"name": "rig", "connection": {"endpoint_url": "opc.tcp://localhost:4840"}},
)
```

## Describe an instrument and call its methods

{py:meth}`Catalog.describe <instro.lib.catalog.Catalog.describe>` describes any instrument, whether the catalog created it or a script constructed it directly: its driver identity, distribution and version, configuration schema, the channels published so far, and its methods.

```python
from instro.lib.methods import methods

description = catalog.describe(psu)
command = methods(psu)["set_voltage"].invoke({"voltage": 2.5, "channel": 1})
```

A described method is a public method of the instrument class with annotated parameters that returns a `Measurement` or a `Command`. {py:meth}`Method.invoke <instro.lib.methods.Method.invoke>` validates JSON arguments strictly against `arguments_schema`, calls the method under the instrument's own locking, and returns the result as JSON data matching `result_schema`. Whether the connected hardware supports a method is only known when it runs; an unsupported optional method raises as a direct call does.

## Declare drivers from your package

Packages add drivers to every catalog through the `instro.drivers` entry-point group. The entry point names a {py:class}`~instro.lib.catalog.Driver`, or a list of them:

```toml
[project.entry-points."instro.drivers"]
my_meter = "my_package.catalog:DRIVER"
```

```python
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
```

`distribution` and `version` default to your package's metadata. `implementation` is the class that identifies instances of the driver, so `describe` can match instruments a script constructed directly. Importing the entry point's module must not construct or connect anything. An entry point that fails to load, or reuses an identifier, is skipped and recorded in {py:attr}`Catalog.unavailable <instro.lib.catalog.Catalog.unavailable>`; the other drivers stay available.
