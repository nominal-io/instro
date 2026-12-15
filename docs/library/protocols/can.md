---
orphan: true
myst:
  html_meta:
    description: "Using CanDevice to read and write CAN bus signals described by a DBC file"
---

# CAN

{.lead}
Using CanDevice to read and write CAN bus signals described by a DBC file

:::{warning}
`CanDevice` ships in the `instro-unstable` package, whose API may change without notice.
:::

## CanDevice

CanDevice is a config-driven CAN client. The DBC file describes every message and signal (bit
layout, scaling, units), so you read and write signals by name instead of packing bytes. Signals
are defined only in the DBC; the JSON config never redefines them.

### Quickstart

```python
from instro.unstable.canbus import CanDevice

# autostart opens the bus and starts the background daemon
bus = CanDevice("bench_can.json", autostart=True)

bus.read("BMS_Status.pack_voltage")             # latest received value, in volts
bus.write("Motor_Command.torque_request", 5.0)  # sends the whole Motor_Command frame
bus.close()
```

`bench_can.json` sits next to the DBC it names:

```{literalinclude} ../../../packages/instro-unstable/instro/unstable/canbus/examples/bench_can.json
:language: json
```

Without a JSON config, pass the DBC and the adapter directly:
`CanDevice(dbc="vehicle.dbc", connection={"interface": "vector", "serial": 12345, "channel": 0}, node="ECU")`.
The full field reference is on the [CAN SDK page](/ref/protocols/can.md).

### Key Concepts

#### Signal names

By default every DBC signal is available under its DBC name, `"Message.signal"`. To use your own
names, set `input_signals` and `output_signals` in the config, or call `define_input_signal()` and
`define_output_signal()`. Once a direction has a defined signal, only the defined signals of that
direction are read, written, and published. An input name cannot end in `.state`, which is kept
for value-table labels (see [Polling](#polling)).

#### Reading

CAN devices broadcast, so `read(name)` requests nothing from the bus. It returns the value from
the newest frame received since `open()`, and raises if none has arrived yet. A sample's timestamp
is the adapter's receive time when the adapter reports Unix time (Vector adapters do). Otherwise it
is host time when the frame is drained from the bus (by `read()` or `poll()`): some adapters, gs_usb
for one, report a device counter instead.

Frames that carry no signal data are skipped: remote requests, error frames, and frames that do not
match the DBC. A skipped frame never replaces the last good value.

A message that the DBC marks as J1939 is received at any priority. It is also received from any
source address when no other received message has the same PGN; messages that share a PGN are told
apart by their source address.

#### Polling

The background daemon runs `poll()`, which publishes every frame received since the last poll,
one sample per frame with its own timestamp, on a channel per input: `vehicle_bus.BMS_Status.pack_voltage`.
A signal with a DBC value table also publishes its label on `<channel>.state`. A message that goes
quiet stops publishing. Up to 10,000 frames are kept between polls; past that the oldest are dropped.
Pass `unpublished_frame_limit` to `CanDevice()` to change that limit.

#### Writing

`write(name, value)` takes the value in the DBC's units, or a label from the signal's value table,
and sends the whole frame. The message's other signals keep the last value written to them (their
DBC initial value until then), so writing one signal never resets its neighbours. Values outside the
signal's DBC range raise `cantools.database.EncodeError` and nothing is sent. `send()` sets several
signals at once, one frame per message. Each write publishes a Command on `<channel>.cmd`, e.g.
`vehicle_bus.Motor_Command.torque_request.cmd`.

`start_periodic(name, period)` sends a message's frame every `period` seconds (the DBC cycle time
when omitted) until `stop_periodic()` or `close()`; later writes change the payload in place.
`send_frame(arbitration_id, data, is_extended_id=...)` sends a raw frame, bypassing the DBC.

Set `j1939_source_address` in the config to send every J1939 message from your own source address
instead of the one in the DBC.

#### Sharing an Adapter

To put several devices on one adapter, pass the same
{py:class}`~instro.unstable.transports.can.CanTransport` to each. The bus stays open until the
last one closes, and each device receives only its own `rx_messages`:

```python
from instro.unstable.transports import CanConfig, CanTransport

transport = CanTransport(CanConfig(channel=0, interface="gs_usb"))
bms = CanDevice("bms.json", connection=transport)
inverter = CanDevice("inverter.json", connection=transport)
```

#### CAN FD and listen-only

Set `data_bitrate` in the connection to use CAN FD with bit rate switching. Set `listen_only` to
receive without acknowledging frames (Vector, Kvaser, PEAK, and slcan adapters); sends then raise.

### Limitations

Not yet supported: writing multiplexed messages (reading them works).
