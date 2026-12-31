"""Example: Run an OpenHTF board bring-up test with one plug for the whole bench.

The same test as board_bringup.py, with the PSU and DMM in a single InstroPlug subclass instead of one as_plug
plug each. Phases reach the instruments as bench.psu and bench.dmm. Nothing here needs hardware or a server, so
it runs as-is.

Run it with:
    python examples/sequencer/board_bringup_bench.py
"""

import openhtf as htf
from openhtf.output.callbacks import console_summary

from instro import InstroDMM, InstroPSU, MeasurementFunction
from instro.drivers import VirtualDMM, VirtualPSU
from instro.lib import FilePublisher, SharedPublisher
from instro.sequencer import InstroPlug, PublisherOutput

# One publisher feeds everything: each instrument command and reading, and each phase measurement below, is
# written to the same capture file. To publish somewhere else too (a custom publisher, or a NominalCorePublisher),
# add one more entry to the publisher lists. Instruments close their publishers, so each gets its own
# clone() of the shared one, and the file stays open for the test results until the end.
file_publisher = FilePublisher(directory="./captures", format="jsonl", custom_file_name="bringup_bench")
shared = SharedPublisher(file_publisher)


class Bench(InstroPlug):
    """The instruments, opened when the test starts and closed when it ends."""

    def build(self):
        return {
            "psu": InstroPSU(
                name="psu",
                driver=VirtualPSU(num_channels=1, load_resistance=10.0),
                num_channels=1,
                publishers=[shared.clone()],
            ),
            "dmm": InstroDMM(
                name="dmm",
                driver=VirtualDMM({MeasurementFunction.DC_VOLTAGE: 5.0}),
                publishers=[shared.clone()],
            ),
        }


@htf.plug(bench=Bench)
def power_up(test, bench):
    bench.psu.set_current_limit(1.0, channel=1)
    bench.psu.set_voltage(5.0, channel=1)
    bench.psu.output_enable(True, channel=1)


@htf.measures(
    htf.Measurement("rail_5v").in_range(4.9, 5.1).with_units("V"),
    htf.Measurement("supply_current").in_range(0.3, 0.7).with_units("A"),
)
@htf.plug(bench=Bench)
def check_rail(test, bench):
    test.measurements.rail_5v = bench.dmm.read_dc_voltage().latest
    test.measurements.supply_current = bench.psu.get_current(channel=1).latest  # 5 V / 10 ohm = 0.5 A


@htf.plug(bench=Bench)
def power_down(test, bench):
    bench.psu.output_enable(False, channel=1)


test = htf.Test(power_up, check_rail, power_down, test_name="board_bringup")
test.add_output_callbacks(PublisherOutput([shared]), console_summary.ConsoleSummary())

# The serial number comes from a lambda so the test runs unattended (CI). To ask the operator instead, pass
# test_start=htf.user_input.prompt_for_test_start().
result = test.execute(test_start=lambda: "SN-0001")
shared.close()  # flush and close the capture file

print(f"Result: {'PASS' if result else 'FAIL'}")
print(f"Capture: {file_publisher.file_path}")
lines = file_publisher.file_path.read_text().splitlines()
print(f"{len(lines)} records captured; first and last:")
print(lines[0])
print(lines[-1])
