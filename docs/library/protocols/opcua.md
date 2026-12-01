---
orphan: true
myst:
  html_meta:
    description: "Publish OPC UA measurements with OpcUaDevice or browse, read, and subscribe to nodes with OpcUaClient."
---

# OPC UA

{.lead}
Use `OpcUaDevice` to [publish measurements and commands](/library/protocols/opcua.md#opcuadevice).
Use `OpcUaClient` to [browse a server and read individual samples](/library/protocols/opcua.md#opcuaclient).

Install `instro[opcua]` with `uv add "instro[opcua]"` or `pip install "instro[opcua]"`.
The examples assume a running server that accepts anonymous connections.
Replace the endpoint and rig paths with those from your server.
See [installation](/installation.md#additional-packages) for the standalone package.
For `OpcUaDevice`, configure `username` and `password_env` under `connection.authentication`.
See [device connection settings](/ref/protocols/opcua-device.md#connection-settings) for username mode and channel security.
With `OpcUaClient`, pass `IdentityToken.user_name(username, password)` as `identity`.
See [Connect with a username](/ref/protocols/opcua.md#connect-with-a-username) for the client example.

## OpcUaDevice

```python
from instro.lib import FilePublisher
from instro.opcua import OpcUaDevice

temperature = "/Objects/2:Rig/2:Temperature"
config = {
    "connection": {"endpoint_url": "opc.tcp://localhost:4840"},
    "nodes": {"temperature": temperature},
}
publisher = FilePublisher(directory="telemetry", format="jsonl")
with OpcUaDevice("rig", config, publishers=[publisher]) as device:
    print(device.read(temperature).channel_data)
```

This reads the temperature once, prints its channel and value, and writes the
measurement to a JSONL file in `telemetry/`. If the sample status is Bad or
Uncertain, `device.read()` raises `ValueError` before publishing. To inspect its
status directly, read `device.client.get_node(temperature).value.status` while the device is open.

### Configuration

To collect temperature readings in the background, save this configuration as
`rig.json` and pass the filename to `OpcUaDevice` in place of `config`.

```json
{
  "connection": {"endpoint_url": "opc.tcp://localhost:4840"},
  "nodes": {"temperature": "/Objects/2:Rig/2:Temperature"},
  "sampling": {"kind": "subscription", "sampling_interval_ms": 250}
}
```

To build the same configuration in Python, pass the following object to the device.

```python
from instro.opcua import (
    OpcUaConnectionConfig,
    OpcUaDeviceConfig,
    OpcUaSubscriptionConfig,
)

config = OpcUaDeviceConfig(
    connection=OpcUaConnectionConfig(endpoint_url="opc.tcp://localhost:4840"),
    nodes={"temperature": "/Objects/2:Rig/2:Temperature"},
    sampling=OpcUaSubscriptionConfig(sampling_interval_ms=250),
)
```

| Field | What it controls |
| --- | --- |
| `connection` | The server endpoint, authentication, security settings, and request timeout. |
| `nodes` | The browse paths the device resolves when it opens. The keys label config entries. Pass a browse path or a node from the open device to `read()` or `write()`. |
| `sampling` | Background collection for all configured nodes. Omit it for on-demand reads and writes. See [Subscriptions](/library/protocols/opcua.md#subscriptions) for timing. |

### Publishing

Opening the device with `sampling` configured starts publishing measurements in
the background. A direct `device.read(temperature)` also publishes a measurement
and returns it. Both use the same channel, such as `rig./0:Objects/2:Rig/2:Temperature`.

For a writable setpoint, `device.write("/Objects/2:Rig/2:Setpoint", 42.0)`
publishes a command on the setpoint's `.cmd` channel before submitting the write.
A rejected write can therefore leave a record of the requested value.
Choose a destination in the [publisher guide](/library/publishers.md).

Publishers accept booleans, strings, floats, and integers exactly representable
as floats. For arrays, structured values, or a sample's quality and timestamps,
use the [client](/library/protocols/opcua.md#opcuaclient). The open device exposes its session as `device.client`.

## OpcUaClient

```python
from instro.opcua import OpcUaClient

endpoint = "opc.tcp://localhost:4840"
with OpcUaClient.connect(endpoint) as client:
    clock = client.get_node("/Objects/Server/ServerStatus/CurrentTime")
    sample = clock.value
    if sample.status.is_good:
        print(sample.value)
    else:
        print(sample.status.name())
```

`OpcUaClient` owns the session and disconnects when the block ends. A `Node`
is a handle to a node on that server. Resolve a path from RootFolder with
`client.get_node()`, or browse from a known node with `node.children` and
`node.get_child()`. Reading the server clock returns Unix nanoseconds when
the server supplies a value. A missing value returns `None`.

### Read one node or a batch

For repeated reads of one node, keep the handle and read `node.value` each time.
Each read returns a sample with a payload, quality, and timestamps. Check
`sample.status` before using the payload.

For several nodes, `client.read_nodes()` groups path lookups and reads into
batches to reduce server round trips. Pass paths, handles from the same client,
or a mix. Results follow input order.

```python
with OpcUaClient.connect(endpoint) as client:
    clock = client.get_node("/Objects/Server/ServerStatus/CurrentTime")
    clock_sample, state_sample = client.read_nodes([
        clock,
        "/Objects/Server/ServerStatus/State",
    ])
```

#### Construct paths with multi-digit namespace indexes

For namespace indexes of 10 or higher, use
`RelativePath.from_qualified_names()`. The string parser can treat `12:Machine`
as the literal name in namespace 0. See the
[structured path example](/ref/protocols/opcua.md#identifiers-and-paths).

### Value types

| OPC UA type | Python value |
| --- | --- |
| Boolean | `bool` |
| Integer types | `int` |
| Float, Double | `float` |
| String, ByteString | `str`, `bytes`, respectively |
| DateTime | `int` in Unix nanoseconds |

On writes, a Python `int` defaults to Int64. For an Int16 setpoint, import
`DataType` from `instro.opcua.types` and use
`setpoint.set_attribute("Value", 42, dtype=DataType.INT16)`. See
[supported values](/ref/protocols/opcua.md#supported-values) and
[write type defaults](/ref/protocols/opcua.md#attribute-writes) for other types.

### Subscriptions

Subscribe to receive a node and its sample together. This reads one update and
closes the subscription on leaving the inner block.

```python
with OpcUaClient.connect(endpoint) as client:
    paths = ["/Objects/Server/ServerStatus/CurrentTime"]
    with client.subscribe(paths, publishing_interval_ms=500) as updates:
        node, sample = next(updates)
        print(node.node_id, sample.status.name())
```

The sampling interval requests how often the server checks a value. The publishing
interval requests how often it sends notifications. The poll interval controls
fallback reads for quiet nodes. It defaults to 2,000 ms on the client and
1,000 ms on the device. Set `poll_interval_ms` to `None` (`null` in JSON) to
use notifications alone. A slow consumer can accumulate samples. See the
[subscription settings](/ref/protocols/opcua.md#subscription-iteration).

#### Recovery and shutdown

:::{warning}
If reconnecting recreates a subscription with a new server ID, `close()` can
raise and leave the replacement active. If the server has reassigned the old ID
during recovery, `close()` can delete the subscription that now owns that ID.
:::

### Trust the server certificate

If a server certificate appears in `<pki_dir>/rejected/`, verify its fingerprint
with the server administrator. Move the verified file to `<pki_dir>/trusted/`
under its original filename, then reconnect. See the
[secured connection example](/ref/protocols/opcua.md#connect-with-a-username).
