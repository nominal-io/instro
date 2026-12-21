---
orphan: true
card: National Instruments
image: NIDAQDriver.png
keywords: [cDAQ, CompactDAQ, C Series, PXI, PXIe]
---

# NIDAQDriver

{.lead}
Control the National Instruments DAQ from Python through [`InstroDAQ`](/daq.md).

![National Instruments](NIDAQDriver.png){.driver-image}

The {py:obj}`NIDAQDriver <instro.daq.drivers.ni.nidaq.NIDAQDriver>` provides a driver that can be used to instantiate an [InstroDAQ](/daq.md).

## Creating an [`InstroDAQ`](/daq.md) with {py:obj}`NIDAQDriver <instro.daq.drivers.ni.nidaq.NIDAQDriver>`

```python
from instro import InstroDAQ
from instro.drivers import NIDAQDriver

# device name from NI-MAX
daq = InstroDAQ(name="niDAQ", driver=NIDAQDriver(device_id="Dev1"))
```

Parameters and methods specific to {py:obj}`NIDAQDriver <instro.daq.drivers.ni.nidaq.NIDAQDriver>` can be found in the [Reference](/ref/index.md).
