# instro-opcua

`instro.opcua` reads and writes OPC UA nodes from Python and publishes measurements through instro.

Install via `pip`

```bash
pip install instro[opcua]
```

or `uv`

```bash
uv add instro[opcua]
```

Use Python 3.11–3.14. Start a local test server at `opc.tcp://127.0.0.1:4840` with anonymous access, security mode and policy `None`, and a readable `/Objects/Server/ServiceLevel` node.

## OpcUaDevice quick start

Record the server's service level in a JSON Lines file under `telemetry/` and print the value.

```python
from instro.lib import FilePublisher
from instro.opcua import OpcUaDevice

service_level = "/Objects/Server/ServiceLevel"
config = {
    "connection": {"endpoint_url": "opc.tcp://127.0.0.1:4840"},
    "nodes": {"service_level": service_level},
}
log = FilePublisher(directory="telemetry", format="jsonl")

with OpcUaDevice("test_server", config, publishers=[log]) as device:
    measurement = device.read(service_level)
    print(measurement.latest)
```

## OpcUaClient quick start

Read the same node directly and check the server's status for the sample.

```python
from instro.opcua import OpcUaClient

with OpcUaClient.connect("opc.tcp://127.0.0.1:4840") as client:
    node = client.get_node("/Objects/Server/ServiceLevel")
    sample = node.value
    if sample.status.is_good:
        print(sample.value, sample.source_unix_timestamp)
    else:
        print(sample.status.name())
```

## Client, node, and device

`OpcUaClient` owns a session and resolves browse paths from the server's root. Each `Node` belongs to that client and provides access to attributes such as `value`. `OpcUaDevice` opens a client, resolves its configured paths, and can publish reads and writes. Use `device.client` for direct access within the same session.

## Publishing

`device.read()` sends a timestamped `Measurement` to each publisher. `device.write()` publishes to the corresponding `.cmd` channel before submitting the write. The command records the requested value even if the server rejects it.

For background measurements, add `"sampling": {"kind": "subscription", "sampling_interval_ms": 100}` to the device configuration. Opening the device then subscribes to the values of all configured nodes.

## Direct reads and writes

Create a writable `Double` variable named `ExampleTemperature` in namespace 2 under `Objects` on the local test server. Assign a Python `float` to write the variable, then read it back with its status.

```python
from instro.opcua import OpcUaClient

with OpcUaClient.connect("opc.tcp://127.0.0.1:4840") as client:
    temperature = client.get_node("/Objects/2:ExampleTemperature")
    temperature.value = 21.5
    sample = temperature.value
    print(sample.status.name(), sample.value)
```

## References

- [Device configuration and sampling](https://dev.nominal.io/instro/ref/protocols/opcua-device/)
- [Client, node attributes, and wire types](https://dev.nominal.io/instro/ref/protocols/opcua/)
- [Client guide for authentication and subscriptions](https://dev.nominal.io/instro/library/protocols/opcua/)
