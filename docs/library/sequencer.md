---
myst:
  html_meta:
    description: "Run OpenHTF test sequences on instro instruments and send instrument data and phase measurements through instro publishers"
---

# Test sequences with OpenHTF

{.lead}
Run [OpenHTF](https://www.openhtf.com/) test sequences on instro instruments. Instrument commands and readings, and the measurements your phases record, go through the same instro [publishers](publishers.md).

Attach a publisher once and every result lands in one place: a capture file, a custom publisher, or any other destination. A publisher you write for instro works here unchanged. Streaming results into the instro-ui app is planned, and will work by adding a publisher.

To upload results to Nominal, see [Send sequence results to Nominal](sequencer-nominal.md).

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

Two classes connect OpenHTF to instro.

- {py:class}`~instro.sequencer.InstroPlug` opens your instruments when the test starts and closes them when it ends.
- {py:class}`~instro.sequencer.PublisherOutput` forwards the results of the test to your publishers.

### Instruments

Subclass `InstroPlug` and return your instruments by name from `build()`. Phases receive the plug by type, and reach each instrument as an attribute, such as `bench.psu`, or by name, such as `bench["psu"]`. The plug opens the instruments when the test starts and closes them when it ends.

An instrument closes its publishers when it closes, but the test results are published after that. So wrap the publisher in a [`SharedPublisher`](publishers.md#sharedpublisher), give each instrument its own `clone()`, and close the shared publisher yourself after `test.execute` returns.

```python
shared = SharedPublisher(FilePublisher(directory="./captures", format="jsonl"))


class Bench(InstroPlug):
    def build(self):
        return {
            "psu": InstroPSU(name="psu", driver=VirtualPSU(num_channels=1), num_channels=1, publishers=[shared.clone()]),
            "dmm": InstroDMM(name="dmm", driver=VirtualDMM({MeasurementFunction.DC_VOLTAGE: 5.0}), publishers=[shared.clone()]),
        }


@htf.plug(bench=Bench)
def power_up(test, bench):
    bench.psu.set_voltage(5.0, channel=1)
```

### Phase measurements and outcomes

Add `PublisherOutput` to the test as an output callback. When the test finishes, it publishes each phase measurement, the outcome of each phase and the outcome of the test.

```python
test = htf.Test(power_up, check_rail, power_down, test_name="board_bringup")
test.add_output_callbacks(PublisherOutput([shared]))
test.execute(test_start=lambda: "SN-0001")
shared.close()  # flush and close the capture file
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

Replace the virtual drivers in `build()` with real ones. The phases don't change, because they call the instrument classes, not the drivers.

```python
from instro.drivers import Keysight34461A, RigolDP800

class Bench(InstroPlug):
    def build(self):
        return {
            "psu": InstroPSU(name="psu", driver=RigolDP800("TCPIP0::192.168.1.20::INSTR"), num_channels=3, publishers=[shared.clone()]),
            "dmm": InstroDMM(name="dmm", driver=Keysight34461A("TCPIP0::192.168.1.21::INSTR"), publishers=[shared.clone()]),
        }
```

See the [API reference](/ref/library/sequencer.md) for every option.
