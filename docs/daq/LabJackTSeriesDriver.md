---
orphan: true
card: LabJack T-Series
image: LabJackTSeriesDriver.png
keywords: [T4, T7, T7-Pro, T8]
---

# LabJackTSeriesDriver

{.lead}
Control the LabJack T-Series DAQ from Python through [`InstroDAQ`](/daq.md).

![LabJack T-Series](LabJackTSeriesDriver.png){.driver-image}

The {py:obj}`LabJackTSeriesDriver <instro.daq.drivers.labjack.t_series.LabJackTSeriesDriver>` provides a driver that can be used to instantiate an [InstroDAQ](/daq.md).

## Creating an [`InstroDAQ`](/daq.md) with {py:obj}`LabJackTSeriesDriver <instro.daq.drivers.labjack.t_series.LabJackTSeriesDriver>`

```python
from instro import InstroDAQ
from instro.drivers import LabJackTSeriesDriver

# serial number, device name, or IP address
daq = InstroDAQ(name="ljDAQ", driver=LabJackTSeriesDriver(device_id="440020473"))
```

Parameters and methods specific to {py:obj}`LabJackTSeriesDriver <instro.daq.drivers.labjack.t_series.LabJackTSeriesDriver>` can be found in the [Reference](/ref/index.md).
