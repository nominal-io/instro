# CAN

CanDevice is a config-driven CAN client. One JSON file names the adapter and a DBC file;
the DBC describes every message and signal (bit layout, scaling, units), so you read and
write signals by name instead of packing bytes.

:::{warning}
`CanDevice` ships in the `instro-unstable` package, whose API may change without notice.
:::

```python
from instro.unstable.canbus import CanDevice

bus = CanDevice("bench_can.json", autostart=True)
bus.read("BMS_Status.pack_voltage")            # latest received value, in volts
bus.write("Motor_Command.torque_request", 5.0) # sends the whole Motor_Command frame
bus.close()
```

## Sample Config

```{literalinclude} ../../../packages/instro-unstable/instro/unstable/canbus/examples/bench_can.json
:language: json
```

## JSON Config Reference

| Field | Type | Default | Description |
|-------|------|---------|-------------|
| `version` | int | `1` | Config format version |
| `protocol` | string | `"can"` | Must be `"can"` |
| `device` | object | *required* | {py:class}`~instro.lib.types.DeviceInfo`; `name` is the channel prefix |
| `connection` | object | `null` | The CAN adapter; see [Connection](#connection) |
| `timing` | object | `{"poll_interval": 0.1}` | Background polling interval, in seconds |
| `dbc` | string | *required* | Path to the DBC file, relative to the JSON file |
| `node` | string | `null` | DBC node this device acts as: it sends the messages that node transmits and receives the others |
| `rx_messages` | list | every DBC message (with `node`, every message it does not transmit) | DBC message names to receive |
| `tx_messages` | list | every DBC message (with `node`, every message it transmits) | DBC message names this device may send |
| `input_signals` | object | `{}` | Input name to DBC signal (`"Message.signal"`); empty: every received signal under its DBC name |
| `output_signals` | object | `{}` | Output name to DBC signal; empty: every sendable signal under its DBC name |
| `j1939_source_address` | int | `null` | Source address put in the frame ID of every J1939 message sent |

Node and message names are checked against the DBC when the config loads, and signal names when
the device is built, so a typo fails before the bus is opened.

### Connection

Connection can be provided in the config or passed to the constructor, which takes precedence:

| Field | Type | Default | Description |
|-------|------|---------|-------------|
| `interface` | string | *required* | python-can interface: `"gs_usb"`, `"slcan"`, `"socketcan"`, `"vector"`, ... |
| `channel` | string or int | *required* | Adapter channel, e.g. `0` for gs_usb or `"COM4"` for slcan |
| `bitrate` | int | `500000` | Bit rate in bit/s; the nominal (arbitration) rate for CAN FD |
| `serial` | int | `null` | Adapter serial number; `channel` is then the channel on that adapter |
| `data_bitrate` | int | `null` | CAN FD data-phase bit rate in bit/s; enables CAN FD |
| `sample_point` | float | `80.0` | CAN FD nominal sample point, in percent |
| `data_sample_point` | float | `80.0` | CAN FD data-phase sample point, in percent |
| `listen_only` | bool | `false` | Receive only; Vector, Kvaser, PEAK, and slcan adapters |
| `receive_own_messages` | bool | `false` | The adapter also reports the frames it sends |
| `bus_kwargs` | object | `{}` | Extra keyword arguments for `can.Bus` |

Sharing one adapter between several devices, and how reading, polling, and writing behave,
are covered in the [CAN guide](/library/protocols/can.md).

## API Reference

```{eval-rst}
.. autosummary::
   :toctree: .
   :nosignatures:

   ~instro.unstable.canbus.CanDevice
   ~instro.unstable.canbus.CanDeviceConfig
   ~instro.unstable.canbus.CanConnectionInfo
   ~instro.unstable.transports.can.CanTransport
   ~instro.unstable.transports.can.CanConfig
   ~instro.unstable.transports.can.CanSubscription
   ~instro.unstable.transports.can.CanPeriodicSend
```
