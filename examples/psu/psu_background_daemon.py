"""Example: PSU with background daemon.

Monitor channel 1 every half second and save readings to a temporary CSV.
Use --simulate to start a local SCPI simulator instead of the virtual PSU.
For --nominal, set DATASET_RID below and configure your default Nominal profile.
See https://docs.nominal.io/python/guides/api-keys-setup/

After a one-second baseline, monitor the enabled output for about 10 seconds.
Set INSTRO_EXAMPLE_DURATION in seconds, or use 0 to run until Ctrl+C.
Example: INSTRO_EXAMPLE_DURATION=30 uv run python examples/psu/psu_background_daemon.py
"""

import argparse
import logging
import math
import os
import tempfile
import time
from contextlib import ExitStack

from instro import InstroPSU, drivers
from instro.lib import FilePublisher, NominalCorePublisher, install_nominal_core_log_handler

# enable logging
logging.basicConfig(level=logging.DEBUG)

# Example settings
VOLTAGE = 28
CURRENT_LIMIT = 1.5
POLL_INTERVAL = 0.5
DATASET_RID = "<dataset_rid>"  # Replace with your dataset RID.

# Physical hardware (optional). This example enables channel 1. Check voltage and current settings first.
# Run `uv run instro discover` to find your instrument's VISA address in the Resource column.
VISA_RESOURCE = None  # Replace None with your PSU's quoted VISA address.
PSU_DRIVER = drivers.BK9115  # Choose a compatible VISA driver, e.g. drivers.RigolDP800.

parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
parser.add_argument("--simulate", action="store_true")
parser.add_argument("--nominal", action="store_true")
args = parser.parse_args()
try:
    duration = float(os.getenv("INSTRO_EXAMPLE_DURATION", "10"))
    if not math.isfinite(duration) or duration < 0:
        raise ValueError
except ValueError:
    parser.error("INSTRO_EXAMPLE_DURATION must be a finite number of seconds >= 0 (0 runs until Ctrl+C).")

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

    psu.background_interval = POLL_INTERVAL
    stack.enter_context(psu)
    # Attempt shutdown even if the initial setup fails.
    stack.callback(psu.output_enable, False, channel=1)

    # With enable=False, apply turns off a live channel before changing either setpoint.
    psu.apply(current_limit=CURRENT_LIMIT, voltage=VOLTAGE, enable=False, channel=1)

    # This launches a background daemon that queries the measured voltage, current, and output state.
    psu.start()

    # Record a baseline with the output off.
    time.sleep(1)

    psu.output_enable(True, channel=1)

    start = time.monotonic()
    try:
        while duration == 0 or time.monotonic() - start < duration:
            # Wait for the next voltage sample collected by the background daemon.
            voltage = psu.get_channel("myPSU.ch1.voltage", 1, True)
            print(voltage.latest)
    except KeyboardInterrupt:
        pass

    print("Done")
