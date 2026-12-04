"""Example: Run an OpenHTF board bring-up test and publish every reading.

Powers a virtual board through a PSU, checks the 5 V rail with a DMM, and powers it down. Nothing here needs
hardware or a server, so it runs as-is. Swap in real drivers and the test is unchanged.

Run it with:
    python examples/sequencer/board_bringup.py
"""

import openhtf as htf
from openhtf.output.callbacks import console_summary

from instro import InstroDMM, InstroPSU, MeasurementFunction
from instro.drivers import VirtualDMM, VirtualPSU
from instro.lib import FilePublisher, SharedPublisher
from instro.sequencer import PublisherOutput, as_plug

# One publisher feeds everything: each instrument command and reading, and each phase measurement below, is
# written to the same capture file. To publish somewhere else too (a custom publisher, or a NominalCorePublisher),
# add one more entry to the publisher lists.
file_publisher = FilePublisher(directory="./captures", format="jsonl", custom_file_name="bringup")
shared = SharedPublisher(file_publisher)

# as_plug turns an instrument class and its arguments into a plug. OpenHTF creates, opens and closes the
# instrument for each test.execute, and the phases receive a real InstroPSU and InstroDMM.
psu = as_plug(
    InstroPSU,
    name="psu",
    driver=VirtualPSU(num_channels=1, load_resistance=10.0),
    num_channels=1,
    publishers=[shared],
)
dmm = as_plug(
    InstroDMM,
    name="dmm",
    driver=VirtualDMM({MeasurementFunction.DC_VOLTAGE: 5.0}),
    publishers=[shared],
)


@htf.plug(psu=psu)
def power_up(test, psu):
    psu.set_current_limit(1.0, channel=1)
    psu.set_voltage(5.0, channel=1)
    psu.output_enable(True, channel=1)


@htf.measures(
    htf.Measurement("rail_5v").in_range(4.9, 5.1).with_units("V"),
    htf.Measurement("supply_current").in_range(0.3, 0.7).with_units("A"),
)
@htf.plug(psu=psu, dmm=dmm)
def check_rail(test, psu, dmm):
    test.measurements.rail_5v = dmm.read_dc_voltage().latest
    test.measurements.supply_current = psu.get_current(channel=1).latest  # 5 V / 10 ohm = 0.5 A


@htf.plug(psu=psu)
def power_down(test, psu):
    psu.output_enable(False, channel=1)


test = htf.Test(power_up, check_rail, power_down, test_name="board_bringup")
test.add_output_callbacks(PublisherOutput([shared]), console_summary.ConsoleSummary())

# The serial number comes from a lambda so the test runs unattended (CI). To ask the operator instead, pass
# test_start=htf.user_input.prompt_for_test_start().
result = test.execute(test_start=lambda: "SN-0001")
# Close it yourself: OpenHTF closes the instruments, and so their clones, before it runs the output callbacks.
shared.close()  # flush and close the capture file

print(f"Result: {'PASS' if result else 'FAIL'}")
print(f"Capture: {file_publisher.file_path}")
lines = file_publisher.file_path.read_text().splitlines()
print(f"{len(lines)} records captured; first and last:")
print(lines[0])
print(lines[-1])
