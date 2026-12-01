# instro-opcua

`instro.opcua` reads and writes OPC UA nodes from Python and publishes measurements through instro.

Pre-compiled wheels are published to PyPI, and should be compatible with Python 3.10+*.

Install via `pip`

```bash
pip install instro[opcua]
```

or `uv`

```bash
uv add instro[opcua]
```

_*Only Python 3.11-3.14 are tested in CI._

## Quick Start

Use `OpcUaDevice` to define a connection to an OPC UA server declaratively, and use `instro`'s `FilePublisher`
to log JSON-formatted values to a file in the `./telemetry` directory.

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
        "publishing_interval_ms": 100 # required: configure how quickly the server returns samples to the client
        "sampling_rate_ms": 50 # optional: configure how quickly the server scans the underlying source (20 Hz as shown)
        "queue_size": 4 # optional: configure the queue to ensure that samples aren't lost if sampling faster than publishing
    }
}

with OpcUaDevice("test_server", config, publishers=[log], autostart=True) as device:
    # access the configured channels programmatically and query their values
    measurement = device.get_channel(channel_name="tank-temp")
    print(measurement.latest)
```

Use `OpcUaClient` & `Node`s for more flexibility when interacting with the server.

```python
import os
from instro.opcua import OpcUaClient, IdentityToken, Attribute, DataType

ENDPOINT = "opc.tcp://localhost"
USER = os.getenv("OPCUA_USERNAME")
PASS = os.getenv("OPCUA_PASSWORD")

# Connect anonymously ...
client = OpcUaClient.connect(ENDPOINT)

# ... or with credentials
with OpcUaClient.connect(
    ENDPOINT,
    identity=IdentityToken.user_name(username=USER, password=PASS)
) as client:
    # use a fully specified path ...
    tank_temp_node = client.get_child("/Objects/2:PLC1/2:MAIN/2:fTankTemperature")

    # ... or query the server's address space more granularly
    tank_fill_node = client
        .objects
        .get_child("/2:PLC1")
        .get_child("/2:MAIN")
        .get_child("/2:fTankFill")

    valve_node = client
        .objects
        .get_child("/2:PLC1/2:MAIN/2:bValve")

    # access standard OPC UA node attributes via well-defined getters or via `get_attribute`
    temp_sample = tank_temp_node.value
    assert str(tank_fill_node.get_attribute("DisplayName").value) == "fTankTemperature"
    assert str(valve_node.browse_name.value) == "2:bValve"

    # check the quality of a sample
    if temp_sample.status.is_good:
        print(temp_sample.value, temp_sample.source_unix_timestamp)

    else:
        print(temp_sample.status.name())

    # set the value of an attribute on a `Node`
    before_sample = valve_node.value
    valve_node.value = True
    # or via `set_attribute`
    valve_node.set_attribute(Attribute.VALUE, True, DataType.BOOLEAN)
    after_sample = valve_node.value

    assert before_sample.status.is_good
    assert before_sample.value == False
    assert after_sample.status.is_good
    assert after_sample.value == True
    assert after_sample.value != before_sample.value
```

## Docs

See the instro docs for more information on `OpcUaClient`, `OpcUaDevice`, `Publisher`s, `Measurement`s, and other `instro` concepts

- [Device configuration and sampling](https://dev.nominal.io/instro/ref/protocols/opcua-device/)
- [Client, node attributes, and wire types](https://dev.nominal.io/instro/ref/protocols/opcua/)
- [Client guide for authentication and subscriptions](https://dev.nominal.io/instro/library/protocols/opcua/)
