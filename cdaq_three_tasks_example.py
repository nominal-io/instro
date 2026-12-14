"""Example: three DAQmx tasks on one cDAQ chassis, one InstroDAQ per task.

Each module gets its own InstroDAQ, so each one is its own DAQmx task with its
own sample rate, and starts and stops independently:

- NI 9224 (voltage): AI0 and AI2 to AI7, +/-10 V, high-speed ADC timing, hardware-timed.
- NI 9203 (current): AI0 and AI1, hardware-timed.
- NI 9326 (counter): channel 0 measures frequency on rising edges, with a 2.5 V
  threshold and 0.5 V hysteresis. Counter reads are software-timed: the background
  thread polls the counter, so COUNTER_SAMPLE_RATE is a ceiling that the PC limits.
"""

import time

from instro import InstroDAQ
from instro.drivers import NIDAQCounterDriver, NIDAQDriver

# NI device names, as defined in NI MAX.
CHASSIS = "cDAQ2"
VOLTAGE_MODULE = f"{CHASSIS}Mod1"  # NI 9224
CURRENT_MODULE = f"{CHASSIS}Mod2"  # NI 9203
COUNTER_MODULE = f"{CHASSIS}Mod3"  # NI 9326

VOLTAGE_CHANNELS = [0, 2, 3, 4, 5, 6, 7]
CURRENT_CHANNELS = [0, 1]

VOLTAGE_SAMPLE_RATE = 1000  # Hz per channel, hardware-timed
CURRENT_SAMPLE_RATE = 1000  # Hz per channel, hardware-timed
COUNTER_SAMPLE_RATE = 1000  # Hz, software-timed poll rate

# Expected range of the measured frequency.
FREQUENCY_MIN = 2  # Hz
FREQUENCY_MAX = 10000  # Hz

### Main code

voltage = InstroDAQ(name="voltage", driver=NIDAQDriver(device_id=VOLTAGE_MODULE))
current = InstroDAQ(name="current", driver=NIDAQDriver(device_id=CURRENT_MODULE))
counter = InstroDAQ(name="counter", driver=NIDAQCounterDriver(device_id=COUNTER_MODULE))

with voltage, current, counter:
    # Task 1: NI 9224 voltage inputs.
    for i in VOLTAGE_CHANNELS:
        voltage.configure_voltage_input(
            physical_channel=f"{VOLTAGE_MODULE}/ai{i}",
            alias=f"v{i}",
            range_min=-10,
            range_max=10,
            adc_timing_mode="HIGH_SPEED",
        )
    voltage.configure_ai_hw_sample_rate(sample_rate=VOLTAGE_SAMPLE_RATE)

    # Task 2: NI 9203 current inputs. The module has a built-in shunt resistor.
    for i in CURRENT_CHANNELS:
        current.configure_current_input(
            physical_channel=f"{CURRENT_MODULE}/ai{i}",
            alias=f"i{i}",
            range_min=0.0,
            range_max=0.02,
        )
    current.configure_ai_hw_sample_rate(sample_rate=CURRENT_SAMPLE_RATE)

    # Task 3: NI 9326 frequency input. The module accepts only the DYNAMIC_AVERAGING method.
    counter.configure_frequency_counter_input(
        physical_channel=f"/{COUNTER_MODULE}/PFI0",
        counter_source=f"{COUNTER_MODULE}/ctr0",
        alias="frequency",
        edge_type="RISING",
        threshold=2.5,
        hysteresis=0.5,
        range_min=FREQUENCY_MIN,
        range_max=FREQUENCY_MAX,
        measurement_method="DYNAMIC_AVERAGING",
    )
    counter.configure_ai_sw_sample_rate(sample_rate=COUNTER_SAMPLE_RATE)

    # Each start() starts that instance's DAQmx task and its own background thread.
    voltage.start()
    current.start()
    counter.start()

    while True:
        try:
            # Each instance buffers into its own channel buffer; read() returns its latest acquisition.
            print(f"v0: {voltage.read('v0').latest:.4f} V")
            print(f"i0: {current.read('i0').latest * 1e3:.3f} mA")
            print(f"frequency: {counter.read('frequency').latest:.2f} Hz")
            time.sleep(1)
        except KeyboardInterrupt:
            print("Exiting main loop")
            break

    # The tasks are independent: stopping one does not affect the others.
    voltage.stop()
    current.stop()
    counter.stop()
