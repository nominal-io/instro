---
myst:
  html_meta:
    description: "Run OpenHTF test sequences on instro instruments and send instrument data and phase measurements through instro publishers"
---

# Test sequences with OpenHTF

{.lead}
Run [OpenHTF](https://www.openhtf.com/) test sequences on instro instruments. Instrument commands and readings, and the measurements your phases record, go through the same instro [publishers](publishers.md).

Attach a publisher once and every result lands in one place: a capture file, a custom publisher, or any other destination. A publisher you write for instro works here unchanged. Streaming results into the instro-ui app is planned, and will work by adding a publisher.

To upload results to Nominal, add a {py:class}`~instro.lib.publishers.nominal_core.NominalCorePublisher` to the publishers.

## Install

```bash
uv add "instro[openhtf]"
```

## Example

The example runs a board bring-up sequence with a virtual power supply and a virtual multimeter. It needs no hardware, and writes every result to a JSON Lines file.

```{literalinclude} ../../examples/sequencer/board_bringup.py
:language: python
```

Run it with `python examples/sequencer/board_bringup.py`.

## How it works

Two parts connect OpenHTF to instro.

- {py:func}`~instro.sequencer.as_plug` gives your phases an instrument. OpenHTF creates and opens it when the test starts, and closes it when the test ends.
- {py:class}`~instro.sequencer.PublisherOutput` forwards the results of the test to your publishers.

### Instruments

Pass `as_plug` an instrument class and the arguments you would give that class. It returns a plug for `@htf.plug`, and the phase receives a real instance of the class, such as an `InstroPSU`.

An instrument closes its publishers when it closes, but the test results are published after that. So wrap the publisher in a [`SharedPublisher`](publishers.md#sharedpublisher) and pass it as is. `as_plug` gives each run its own clone. Close the shared publisher yourself after the last `test.execute`.

```python
shared = SharedPublisher(FilePublisher(directory="./captures", format="jsonl"))

psu = as_plug(InstroPSU, name="psu", driver=VirtualPSU(num_channels=1), num_channels=1, publishers=[shared])


@htf.plug(psu=psu)
def power_up(test, psu):
    psu.set_voltage(5.0, channel=1)
```

OpenHTF creates the instrument again for every `test.execute`, with the same arguments. An object you pass in, such as a driver, is shared by all runs.

You can't turn an instrument you already created into a plug. OpenHTF creates plugs itself, with no arguments, and a closed instrument can't reopen with the same publishers. This is why `as_plug` takes the class and its arguments.

### Several instruments in one plug

Use `as_plug` for one plug per instrument, which takes the least code. To open a whole bench of instruments through one plug, subclass {py:class}`~instro.sequencer.InstroPlug` and return the instruments by name from `build()`. Phases reach each one as an attribute, such as `bench.psu`, or by name, such as `bench["psu"]`. Give each instrument its own `shared.clone()`.

```python
class Bench(InstroPlug):
    def build(self):
        return {
            "psu": InstroPSU(name="psu", driver=VirtualPSU(num_channels=1), num_channels=1, publishers=[shared.clone()]),
            "dmm": InstroDMM(name="dmm", driver=VirtualDMM({MeasurementFunction.DC_VOLTAGE: 5.0}), publishers=[shared.clone()]),
        }


@htf.plug(bench=Bench)
def check_rail(test, bench):
    bench.psu.set_voltage(5.0, channel=1)
```

### pymeasure instruments

`as_plug` also takes {py:class}`~instro.pymeasure.PymeasureInstrument`, which wraps an instrument from [pymeasure](https://pymeasure.readthedocs.io/). Install it with `uv add "instro[pymeasure]"`. Pass `close_device=False` so the pymeasure instrument stays connected between runs. The phase reaches the pymeasure instrument as `.device`.

```python
from pymeasure.instruments.keithley import Keithley2400

from instro.pymeasure import PymeasureInstrument

supply = Keithley2400("GPIB::24")
psu = as_plug(PymeasureInstrument, name="psu", instrument=supply, close_device=False, publishers=[shared])


@htf.plug(psu=psu)
def power_up(test, psu):
    psu.device.source_voltage = 5.0
```

Reads and writes on `.device` publish as channels named after the pymeasure property, and `PublisherOutput` adds the phase records as usual.

### Phase measurements and outcomes

Add `PublisherOutput` to the test as an output callback. When the test finishes, it publishes each phase measurement, the outcome of each phase and the outcome of the test.

```python
test = htf.Test(power_up, check_rail, power_down, test_name="board_bringup")
test.add_output_callbacks(PublisherOutput([shared]))
test.execute(test_start=lambda: "SN-0001")
shared.close()  # after the last test.execute: flush and close the capture file
```

`PublisherOutput` doesn't close its publishers. See [Publishers](publishers.md) for the built-in publishers and how to write your own.

## What the capture file contains

The instruments publish their commands and readings as always, on channels such as `psu.ch1.voltage.cmd` (see each instrument's guide). `PublisherOutput` adds these channels, where `<test>` is the OpenHTF `test_name`:

| Channel | Value |
|---|---|
| `<test>.<measurement>` | A phase measurement. Numbers and booleans are numbers (`true` is `1.0`), strings stay strings. |
| `<test>.<phase>.outcome` | `PASS`, `FAIL`, `SKIP` or `ERROR`. |
| `<test>.outcome` | The outcome of the whole test. |

Every record from `PublisherOutput` has the tags `dut_id`, `station_id`, `test_name` and `outcome`. Measurements also have `phase`, `measurement_outcome`, `units` and `validators`, and phase outcomes have `phase`. To find a unit's results, filter on the `dut_id` tag. OpenHTF measurements that are unset or dimensioned are skipped.

## Operator prompts

Use OpenHTF's own `user_input` plug to ask the operator a question on the console. For example, `htf.user_input.prompt_for_test_start()` asks for the serial number at the start of the test, in place of the `test_start` lambda in the example. See the [OpenHTF documentation](https://www.openhtf.com/) for the other prompts.

## Use real instruments

Replace the virtual drivers with real ones. The phases don't change, because they call the instrument classes, not the drivers.

```python
from instro.drivers import Keysight34461A, RigolDP800

psu = as_plug(InstroPSU, name="psu", driver=RigolDP800("TCPIP0::192.168.1.20::INSTR"), num_channels=3, publishers=[shared])
dmm = as_plug(InstroDMM, name="dmm", driver=Keysight34461A("TCPIP0::192.168.1.21::INSTR"), publishers=[shared])
```

See the [API reference](/ref/library/sequencer.md) for every option.
