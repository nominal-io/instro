"""Example: send commands and read telemetry through a Vector CAN adapter on Windows, from a DBC file alone.

No JSON config is needed. The DBC next to this script describes every message, and the
connection dict names the adapter. The background daemon publishes every received frame.
Install the Vector XL Driver Library before you run this.

Run:
    uv run python examples/canbus/can_device_vector.py
"""

import time
from pathlib import Path

from instro import CanDevice

# Change these for your bench: the adapter's serial number, and the Motor_Command cycle time in seconds.
VECTOR_SERIAL = 12345
COMMAND_PERIOD = 0.02

bus = CanDevice(
    dbc=Path(__file__).parent / "vehicle.dbc",
    connection={"interface": "vector", "serial": VECTOR_SERIAL, "channel": 0, "bitrate": 500_000},
    autostart=True,
)
try:
    # One frame that sets both signals, then the same message every COMMAND_PERIOD seconds
    bus.send("Motor_Command", {"torque_request": 5.0, "enable": 1})
    bus.start_periodic("Motor_Command", period=COMMAND_PERIOD)
    time.sleep(1.0)

    bus.write("Motor_Command.torque_request", 10.0)  # the periodic frames now carry 10.0 Nm; enable stays 1
    time.sleep(1.0)

    print("Motor speed:", bus.read("Motor_Feedback.speed").latest, "rpm")
    print("Pack voltage:", bus.read("BMS_Status.pack_voltage").latest, "V")
finally:
    try:
        # Disable the motor with one last frame after the periodic send stops
        bus.stop_periodic("Motor_Command")
        bus.send("Motor_Command", {"torque_request": 0.0, "enable": 0})
    finally:
        bus.close()
