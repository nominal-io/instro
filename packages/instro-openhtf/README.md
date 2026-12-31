# instro-openhtf

Run [OpenHTF](https://github.com/google/openhtf) test sequences on [instro](https://github.com/nominal-io/instro) instruments, and publish the results through any instro publisher.

This package is pre-1.0: its API may change between minor releases.

`as_plug` turns an instro instrument class into an OpenHTF plug that opens the instrument when a test starts and closes it when it ends. `InstroPlug` does the same for several instruments in one plug. `PublisherOutput` publishes each measurement, phase outcome, and the test outcome as instro measurements, on channels named `<test_name>.<measurement_name>`, `<test_name>.<phase_name>.outcome`, and `<test_name>.outcome`. Tags carry the DUT ID, station, phase, outcome, units, and validators.

```bash
pip install instro-openhtf
```

```python
import openhtf as htf
from openhtf.plugs import plug

from instro import InstroDMM
from instro.dmm.drivers import VirtualDMM
from instro.lib import FilePublisher, SharedPublisher
from instro.sequencer import PublisherOutput, as_plug

# Each test.execute clones the shared publisher for the instrument
publisher = SharedPublisher(FilePublisher(format="jsonl"))
dmm = as_plug(InstroDMM, name="dmm", driver=VirtualDMM(), publishers=[publisher])


@plug(dmm=dmm)
@htf.measures(htf.Measurement("vdc").in_range(1.0, 1.5).with_units("V"))
def read_voltage(test, dmm):
    test.measurements.vdc = dmm.read_dc_voltage().latest


test = htf.Test(read_voltage, test_name="board")
test.add_output_callbacks(PublisherOutput([publisher]))
test.execute(test_start=lambda: "SN123")
publisher.close()  # you own the publisher; close it after the last test
```

OpenHTF runs output callbacks after it tears down plugs, so the publisher must outlive the instruments. Close it yourself after `test.execute` returns. Unset, dimensioned, and non-numeric, non-string measurements are not published.
