"""Verify safe PSU startup and shutdown with output initially enabled.

Simulate connecting to a physical PSU with channel 1 already enabled at 5 V.
Verify that the example disables output before changing the voltage or
current limit and disables output again on exit.
"""

import runpy
import sys
from unittest.mock import patch

from instro.psu import scpi_sim_server

supply = scpi_sim_server.SimulatedPSU(num_channels=1)
supply.process_scpi_command(":SOUR1:VOLT 5.000")
supply.process_scpi_command(":OUTP1:STAT ON")
channel = supply.channels[0]
assert channel.output_enabled and channel.voltage_setpoint == 5

# Keep the real SCPI server and VISA driver, but give the example our preconfigured supply.
with (
    patch.object(scpi_sim_server, "SimulatedPSU", return_value=supply),
    patch.object(supply, "process_scpi_command", wraps=supply.process_scpi_command) as record,
    patch.object(sys, "argv", sys.argv[1:]),
):
    runpy.run_path(sys.argv[0], run_name="__main__")

writes = [call.args[0].strip().lstrip(":") for call in record.call_args_list if "?" not in call.args[0]]
assert writes and writes[0] == "OUTP1:STAT OFF", writes
assert "OUTP1:STAT ON" in writes, writes
setup = writes[: writes.index("OUTP1:STAT ON")]
assert any(cmd.startswith("SOUR1:CURR ") for cmd in setup), setup
assert any(cmd.startswith("SOUR1:VOLT ") for cmd in setup), setup
assert writes[-1] == "OUTP1:STAT OFF" and not channel.output_enabled, writes
