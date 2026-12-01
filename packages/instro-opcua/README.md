# instro-opcua

Precompiled wheels are available on PyPI for Python 3.11+*.

Install via `pip`

```bash
pip install 'instro[opcua]'
```

or `uv`

```bash
uv add 'instro[opcua]'
```

_*Only Python 3.11-3.14 are tested in CI_

## Quick Start

Both examples use a local test server at `opc.tcp://127.0.0.1:4840` with anonymous access and security mode and policy `None`.
Under `/Objects/2:PLC1/2:MAIN`, provide numeric variables `2:fTankTemperature` and `2:fTankFill` and a writable Boolean `2:bValve` initialized to `False`.

Use `OpcUaDevice` to define a connection to an OPC UA server declaratively, and use instro's `FilePublisher`
to log measurements in JSON Lines format under `./telemetry`.

```python
from instro.lib import FilePublisher
from instro.opcua import OpcUaDevice

log = FilePublisher(directory="telemetry", format="jsonl")

tank_temp = "/Objects/2:PLC1/2:MAIN/2:fTankTemperature"
config = {
    "connection": {"endpoint_url": "opc.tcp://127.0.0.1:4840"},
    "nodes": {"tank-temp": tank_temp},
    "sampling": {
        "kind": "subscription",
        "publishing_interval_ms": 100,  # Request notifications every 100 ms.
        "sampling_interval_ms": 50,  # Request a sample every 50 ms.
        "queue_size": 4,  # Request room for four samples per monitored node.
    },
}

with OpcUaDevice("test_server", config, publishers=[log]) as device:
    measurement = device.read(tank_temp)
    print(measurement.latest)
```

Use `OpcUaClient` and `Node` for direct access to the server. The example connects anonymously by default.
To use a test account, set `OPCUA_USERNAME` and `OPCUA_PASSWORD` and use a test endpoint that supports encrypted username tokens,
and trust its server certificate in the client's certificate store.

```python
import os

from instro.opcua import IdentityToken, OpcUaClient
from instro.opcua.types import AttributeId, DataType

ENDPOINT = "opc.tcp://127.0.0.1:4840"
identity = None
if "OPCUA_USERNAME" in os.environ:
    identity = IdentityToken.user_name(os.environ["OPCUA_USERNAME"], os.environ["OPCUA_PASSWORD"])

with OpcUaClient.connect(ENDPOINT, identity=identity) as client:
    # Use a fully specified path or browse one child at a time.
    tank_temp_node = client.get_node("/Objects/2:PLC1/2:MAIN/2:fTankTemperature")
    tank_fill_node = (
        client.objects.get_child("/2:PLC1")
        .get_child("/2:MAIN")
        .get_child("/2:fTankFill")
    )
    valve_node = client.objects.get_child("/2:PLC1/2:MAIN/2:bValve")

    # Read standard attributes with named getters or get_attribute().
    temp_sample = tank_temp_node.value
    print(tank_fill_node.get_attribute("DisplayName").value.text)
    print(valve_node.browse_name.value.name)

    if temp_sample.status.is_good:
        print(temp_sample.value, temp_sample.source_unix_timestamp)
    else:
        print(temp_sample.status.name())

    # Write the simulated valve, then restore it with a typed write.
    before_sample = valve_node.value
    assert before_sample.status.is_good and before_sample.value is False
    valve_node.value = True
    after_sample = valve_node.value
    assert after_sample.status.is_good and after_sample.value is True
    valve_node.set_attribute(AttributeId.VALUE, False, dtype=DataType.BOOLEAN)
```

## Docs

See the instro docs for more on `OpcUaClient`, `OpcUaDevice`, publishers, and measurements.

- [Device configuration and sampling](https://dev.nominal.io/instro/ref/protocols/opcua-device/)
- [Client, node attributes, and wire types](https://dev.nominal.io/instro/ref/protocols/opcua/)
- [Client guide for authentication and subscriptions](https://dev.nominal.io/instro/library/protocols/opcua/)
- [`Measurement` API](https://dev.nominal.io/instro/ref/library/instro.lib.types.Measurement/#instro.lib.types.Measurement)
- [`Publisher` API](https://dev.nominal.io/instro/ref/library/instro.lib.publishers.publisher.Publisher/#instro.lib.publishers.publisher.Publisher)
