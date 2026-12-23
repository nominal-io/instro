import json
from pathlib import Path

import openhtf as htf
import pytest

pytest.importorskip("pymeasure")

from pymeasure.adapters import ProtocolAdapter  # noqa: E402
from pymeasure.instruments import Instrument  # noqa: E402

from instro.lib import FilePublisher, SharedPublisher  # noqa: E402
from instro.pymeasure import PymeasureInstrument  # noqa: E402
from instro.sequencer import PublisherOutput, as_plug  # noqa: E402


class Supply(Instrument):
    voltage = Instrument.control("VOLT?", "VOLT %g", "Output voltage in V.")
    current = Instrument.measurement("MEAS:CURR?", "Output current in A.")

    def __init__(self, adapter, **kwargs):
        super().__init__(adapter, "Supply", includeSCPI=False, **kwargs)


def test_pymeasure_instrument_reopens_for_every_execute(tmp_path: Path) -> None:
    supply = Supply(ProtocolAdapter([("VOLT 5", None), ("MEAS:CURR?", "0.5")] * 2))
    shared = SharedPublisher(FilePublisher(directory=str(tmp_path), format="jsonl", custom_file_name="pm"))
    psu_plug = as_plug(PymeasureInstrument, name="psu", instrument=supply, close_device=False, publishers=[shared])

    @htf.plug(psu=psu_plug)
    @htf.measures(htf.Measurement("current").in_range(0.4, 0.6).with_units("A"))
    def check_current(test, psu) -> None:
        psu.device.voltage = 5
        test.measurements.current = psu.device.current

    for serial in ("SN1", "SN2"):
        test = htf.Test(check_current, test_name="pm")
        test.add_output_callbacks(PublisherOutput([shared]))
        assert test.execute(test_start=lambda serial=serial: serial)
    shared.close()

    channels = {
        name
        for line in (tmp_path / "pm.jsonl").read_text().splitlines()
        for name in (json.loads(line).get("channel_data") or {})
    }
    assert {"psu.voltage.cmd", "psu.current", "pm.current", "pm.outcome"} <= channels
