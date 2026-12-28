"""Example: PSU voltage sweep without background daemon.

Measurements are requested explicitly during each voltage step,
rather than collected automatically in the background.

By default a virtual PSU runs in this process and saves a local CSV.
The full file path is printed in the terminal when the example runs.
Copy the temporary file to keep it. Use --simulate to start a local SCPI simulator automatically.

For --nominal, set DATASET_RID below and configure an API key in your default Nominal profile.
See https://docs.nominal.io/python/guides/api-keys-setup/
"""

import argparse
import logging
import tempfile
import time
from contextlib import ExitStack

from instro import InstroPSU, drivers
from instro.lib import FilePublisher, NominalCorePublisher, install_nominal_core_log_handler

# enable logging
logging.basicConfig(level=logging.DEBUG)

# Example settings
CURRENT_LIMIT = 0.2  # Amps
INITIAL_VOLTAGE = 0.5  # Volts when the output is enabled, before the sweep
SETTLE_TIME = 0.5  # Seconds before the initial measurements
SWEEP_VOLTAGES = range(10)  # 0 through 9 V in 1 V steps
STEP_DELAY = 1  # Seconds to wait before measuring each step
DATASET_RID = "<dataset_rid>"  # Replace with your dataset RID.

# Physical hardware (optional). This example enables channel 1. Check voltage and current settings first.
# Run `uv run instro discover` to find your instrument's VISA address in the Resource column.
VISA_RESOURCE = None  # Replace None with your PSU's quoted VISA address.
PSU_DRIVER = drivers.BK9115  # Choose a compatible VISA driver, e.g. drivers.RigolDP800.

parser = argparse.ArgumentParser()
parser.add_argument("--simulate", action="store_true")
parser.add_argument("--nominal", action="store_true")
args = parser.parse_args()

with ExitStack() as stack:
    if args.simulate:
        if VISA_RESOURCE is not None:
            parser.error("Set VISA_RESOURCE to None to use --simulate.")

        from instro.psu.scpi_sim_server import SimulatedPSU as Supply
        from instro.psu.scpi_sim_server import SimulatedPSUServer

        server = SimulatedPSUServer(Supply(num_channels=1), host="127.0.0.1", port=0)
        server.start()
        stack.callback(server.shutdown)
        driver = drivers.SimulatedPSU(f"TCPIP0::127.0.0.1::{server.port}::SOCKET")
    elif VISA_RESOURCE is not None:
        driver = PSU_DRIVER(VISA_RESOURCE)
    else:
        driver = drivers.VirtualPSU(num_channels=1)

    psu = InstroPSU(
        name="myPSU",
        driver=driver,
        num_channels=1,
    )

    if args.nominal:
        # forward all debug logs to Nominal Core
        install_nominal_core_log_handler(DATASET_RID, level=logging.DEBUG)
        psu.add_publisher(NominalCorePublisher(dataset_rid=DATASET_RID))
    else:
        publisher = FilePublisher(format="csv", directory=tempfile.mkdtemp(prefix="instro-psu-"))
        psu.add_publisher(publisher)
        print(f"Saving locally because --nominal was not specified. Temporary CSV: {publisher.file_path}")

    # Alternatively, construct from JSON config file (see bench_psu.json):
    # Replace the setup above with the following after editing the USB address and publisher in the file.
    # psu = InstroPSU(config="examples/psu/bench_psu.json")

    stack.enter_context(psu)
    # Set up initial state of test: current limit, then voltage, then output off
    psu.apply(current_limit=CURRENT_LIMIT, voltage=0, channel=1)

    time.sleep(SETTLE_TIME)

    psu.get_current(channel=1)
    psu.get_voltage(channel=1)

    # Disable output before closing the PSU, even if the sweep is interrupted.
    stack.callback(psu.output_enable, False, channel=1)
    psu.apply(current_limit=CURRENT_LIMIT, voltage=INITIAL_VOLTAGE, enable=True, channel=1)

    # Voltage sweep
    for v in SWEEP_VOLTAGES:
        psu.set_voltage(v, channel=1)
        time.sleep(STEP_DELAY)
        reading = psu.get_voltage(channel=1)
        psu.get_current(channel=1)
        if reading is not None:
            print(f"Channel 1: set {v} V, measured {reading.latest:.3f} V")
