import json
from pathlib import Path

import openhtf as htf
import pytest
from openhtf.plugs import BasePlug

from instro import InstroPSU
from instro.lib import FilePublisher, SharedPublisher
from instro.psu.drivers import VirtualPSU
from instro.sequencer import PublisherOutput, as_plug


class FakePublisher:
    def __init__(self) -> None:
        self.closed = False

    def publish(self, data, **kwargs) -> None:
        pass

    def close(self) -> None:
        self.closed = True


def make_psu_plug(**kwargs):
    return as_plug(
        InstroPSU, name="psu", driver=VirtualPSU(num_channels=1, load_resistance=10.0), num_channels=1, **kwargs
    )


def test_plug_is_a_real_instrument_and_a_plug() -> None:
    psu_plug = make_psu_plug()
    assert issubclass(psu_plug, InstroPSU)
    assert issubclass(psu_plug, BasePlug)
    psu = psu_plug()
    try:
        assert isinstance(psu, InstroPSU)
        psu.set_voltage(5.0, channel=1)
    finally:
        psu.tearDown()


def test_teardown_closes_the_instrument_and_its_publishers() -> None:
    publisher = FakePublisher()
    psu = make_psu_plug(publishers=[publisher])()
    psu.tearDown()
    assert publisher.closed


def test_failed_open_closes_the_instrument() -> None:
    publisher = FakePublisher()

    class Broken(InstroPSU):
        def open(self) -> None:
            raise RuntimeError("no instrument")

    with pytest.raises(RuntimeError, match="no instrument"):
        as_plug(Broken, name="psu", driver=VirtualPSU(), num_channels=1, publishers=[publisher])()
    assert publisher.closed


def test_shared_publisher_is_cloned_for_each_instrument() -> None:
    root = FakePublisher()
    shared = SharedPublisher(root)
    psu_plug = make_psu_plug(publishers=[shared])
    first, second = psu_plug(), psu_plug()
    first.tearDown()
    assert not root.closed
    second.tearDown()
    assert not root.closed
    shared.close()
    assert root.closed


def test_reopens_for_every_execute(tmp_path: Path) -> None:
    shared = SharedPublisher(FilePublisher(directory=str(tmp_path), format="jsonl", custom_file_name="reopen"))
    psu_plug = make_psu_plug(publishers=[shared])
    seen: list[object] = []

    @htf.plug(psu=psu_plug)
    @htf.measures(htf.Measurement("current").in_range(0.4, 0.6).with_units("A"))
    def check_current(test, psu) -> None:
        seen.append(psu)
        psu.set_voltage(5.0, channel=1)
        psu.output_enable(True, channel=1)
        test.measurements.current = psu.get_current(channel=1).latest

    for serial in ("SN1", "SN2"):
        test = htf.Test(check_current, test_name="reopen")
        test.add_output_callbacks(PublisherOutput([shared]))
        assert test.execute(test_start=lambda serial=serial: serial)
    shared.close()

    assert len(seen) == 2 and seen[0] is not seen[1]
    records = [json.loads(line) for line in (tmp_path / "reopen.jsonl").read_text().splitlines()]
    assert {r["tags"]["dut_id"] for r in records if r.get("tags") and "dut_id" in r["tags"]} == {"SN1", "SN2"}


def test_positional_shared_publisher_is_cloned_each_run() -> None:
    fake = FakePublisher()
    shared = SharedPublisher(fake)
    # name, driver, num_channels, publishers: publishers passed positionally
    cls = as_plug(InstroPSU, "psu", VirtualPSU(num_channels=1), 1, [shared])
    for _ in range(2):
        cls().tearDown()
    assert not fake.closed  # the root handle was never handed to an instrument
    shared.close()
    assert fake.closed


def test_publishers_none_is_accepted() -> None:
    psu = make_psu_plug(publishers=None)()
    psu.tearDown()
