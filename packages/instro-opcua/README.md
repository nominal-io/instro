# instro-opcua

OPC UA protocol primitives in `instro.unstable.opcua.types`.

Use `instro.unstable.opcua` to discover endpoints and connect to a server.
Connections use anonymous authentication by default. Pass an `IdentityToken`
to authenticate with a username or certificate.
Username authentication requires password encryption through the channel or the
server's username token policy by default. Set `allow_plaintext_creds=True` to
permit a plaintext password.

Discovery and connection use `instro/opcua` under your local data directory for the certificate store.
On Linux the base directory is `$XDG_DATA_HOME` or `~/.local/share`.
On macOS it is `~/Library/Application Support`, and on Windows it is `%LOCALAPPDATA%`.
If the operating system provides no local data directory, the client uses `./pki`.
Pass `pki_dir` to `get_endpoints()` to use a different certificate store for discovery.

Use Nodes for navigation, attribute access, and ordered batch reads.

Assign to `node.value` or `node.display_name` to write the corresponding
attribute. A Value write selects its wire type from the Python value and sends
one Write request. A Python `int` selects Int64, an `IntEnum` selects Int32,
and a `float` selects Double. A list or tuple takes its wire type from its first element.
Supply `dtype` for an empty list or tuple, or when the server expects a specific type,
for example `node.set_attribute("Value", 42, dtype=DataType.INT16)`.
Import `DataType` from `instro.unstable.opcua.types`.
Write an `EnumField` returned by a read with `node.set_attribute("Value", field, dtype=DataType.ENUM_FIELD)`.
Use `UUID` for Guid values, `XmlElement("<mode>on</mode>")` for XML values,
and `dtype=DataType.DATE_TIME` with integer Unix nanoseconds in multiples of 100 for DateTime values.
XML reads return `XmlElement` objects. Use `str(value)` to retrieve the XML text.
Ctrl-C can stop Python waiting. A submitted write may still take effect.

Subscriptions retain notifications and support optional fallback polling.

## Sample and command a configured device

Pass publishers to `OpcUaDevice`, then call `read()` or `write()` to publish the operation.
Both methods accept a browse path from RootFolder or a Node from the device's client.
Reuse a Node to skip path translation on repeated calls.

```python
from instro.lib import FilePublisher
from instro.unstable.opcua import OpcUaDevice

publisher = FilePublisher(format="jsonl", directory="telemetry")
with OpcUaDevice("line_1", "line_1.json", publishers=[publisher]) as device:
    setpoint = device.client.get_node("/Objects/2:Setpoint")
    sample = device.read(setpoint)
    print(sample.latest)
    device.write(setpoint, 42.0)
```

The channel name uses the device name and the rooted browse path with explicit
namespace indexes. Commands add the `.cmd` suffix. A command records intent before submission to the server,
so a rejected write can still have a command record. These methods publish
booleans, strings, floats, and integers that can be represented exactly as floats.
Use the native Node API for structured values or access to the complete OPC UA sample.

To publish background samples, add a `sampling` block alongside `connection`
and `nodes` in the device configuration:

```json
{
  "connection": {"endpoint_url": "opc.tcp://localhost:4840"},
  "nodes": {"setpoint": "/Objects/2:Setpoint"},
  "sampling": {
    "kind": "subscription",
    "sampling_interval_ms": 100
  }
}
```

Opening the device subscribes to the Value attribute of every configured node.
Pass `autostart=True` to open the connection and start the configured
subscription during construction. Call `close()` when you are done.
The publishing interval uses the sampling interval by default. A zero or negative
publishing interval requests the fastest supported publishing interval. The device
requests two queue entries per monitored item by default.
By default, the device reads nodes that haven't sent a notification during the
past second. Set `poll_interval_ms` in the sampling block to change that
period, or set it to `null` to disable fallback reads. Closing the device
finishes publishing retained samples before closing its publishers.
