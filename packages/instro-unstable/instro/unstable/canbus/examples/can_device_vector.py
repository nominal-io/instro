"""Example: send commands and read telemetry through a Vector CAN adapter on Windows, from a DBC file alone.

No JSON config is needed. The DBC next to this script describes every message, and the
connection dict names the adapter. The device acts as the DBC node ECU, and the background
daemon publishes the defined inputs.
Install the Vector XL Driver Library before you run this.

Run:
    uv run python packages/instro-unstable/instro/unstable/canbus/examples/can_device_vector.py
"""

import time
from pathlib import Path

from instro.unstable.canbus import CanDevice

# Change these for your bench: the adapter's serial number, and the Motor_Command cycle time in seconds.
VECTOR_SERIAL = 12345
COMMAND_PERIOD = 0.02

bus = CanDevice(
    dbc=Path(__file__).parent / "vehicle.dbc",
    connection={"interface": "vector", "serial": VECTOR_SERIAL, "channel": 0, "bitrate": 500_000},
    node="ECU",
)

# Name the signals; only these are read, written, and published
bus.define_input_signal("pack_voltage", "BMS_Status.pack_voltage")
bus.define_input_signal("motor_speed", "Motor_Feedback.speed")
bus.define_output_signal("torque", "Motor_Command.torque_request")
bus.define_output_signal("enable", "Motor_Command.enable")

bus.open()
bus.start()
try:
    # One frame that sets both signals, then the same frame every COMMAND_PERIOD seconds
    bus.send({"torque": 5.0, "enable": 1})
    bus.start_periodic("enable", period=COMMAND_PERIOD)
    time.sleep(1.0)

    bus.write("torque", 10.0)  # the periodic frames now carry 10.0 Nm; enable stays 1
    time.sleep(1.0)

    print("Motor speed:", bus.read("motor_speed").latest, "rpm")
    print("Pack voltage:", bus.read("pack_voltage").latest, "V")
finally:
    try:
        # Disable the motor with one last frame after the periodic send stops
        bus.stop_periodic("enable")
        bus.send({"torque": 0.0, "enable": 0})
    finally:
        bus.close()
