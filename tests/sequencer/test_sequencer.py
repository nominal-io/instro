import json
from pathlib import Path

import openhtf as htf
import pytest
from openhtf.plugs import plug

from instro import InstroDMM, InstroPSU
from instro.dmm.drivers import VirtualDMM
from instro.lib import FilePublisher, SharedPublisher
from instro.psu.drivers import VirtualPSU
from instro.sequencer import InstroPlug, PublisherOutput


class FakePublisher:
    def __init__(self) -> None:
        self.records: list = []
        self.closed = False

    def publish(self, data, **kwargs) -> None:
        self.records.append(data)

    def close(self) -> None:
        self.closed = True


class Bench(InstroPlug):
    def build(self):
        return {
            "psu": InstroPSU(name="psu", driver=VirtualPSU(), num_channels=1),
            "dmm": InstroDMM(name="dmm", driver=VirtualDMM()),
        }


def test_plug_exposes_and_closes_instruments() -> None:
    bench = Bench()
    psu = bench.psu
    assert bench["psu"] is psu
    assert set(bench.instruments) == {"psu", "dmm"}
    psu.set_voltage(3.0, channel=1)
    closed: list[str] = []
    for name, inst in bench.instruments.items():
        inst.close = lambda n=name: closed.append(n)  # type: ignore[method-assign]
    bench.tearDown()
    assert closed == ["dmm", "psu"]


def test_teardown_closes_all_even_if_one_fails() -> None:
    bench = Bench()
    closed: list[str] = []

    def bad() -> None:
        closed.append("dmm")
        raise RuntimeError("boom")

    bench.dmm.close = bad  # type: ignore[method-assign]
    bench.psu.close = lambda: closed.append("psu")  # type: ignore[method-assign]
    with pytest.raises(RuntimeError, match="boom"):
        bench.tearDown()
    assert closed == ["dmm", "psu"]


def test_failed_open_closes_instruments_already_opened() -> None:
    events: list[str] = []

    class Good:
        def __enter__(self):
            events.append("open")
            return self

        def __exit__(self, *exc):
            events.append("close")

    class Bad:
        def __enter__(self):
            raise OSError("no device")

        def __exit__(self, *exc):
            events.append("bad-close")

    class Broken(InstroPlug):
        def build(self):
            return {"a": Good(), "b": Bad()}

    with pytest.raises(OSError):
        Broken()
    assert events == ["open", "close"]


def test_failed_open_closes_the_failing_and_later_instruments() -> None:
    closed: list[str] = []

    def instrument(name: str, fail: bool = False):
        class Fake:
            def __enter__(self):
                if fail:
                    raise OSError("no device")
                return self

            def __exit__(self, *exc):
                closed.append(f"{name}-exit")

            def close(self):
                closed.append(f"{name}-close")

        return Fake()

    class Broken(InstroPlug):
        def build(self):
            return {"a": instrument("a"), "b": instrument("b", fail=True), "c": instrument("c")}

    with pytest.raises(OSError):
        Broken()
    assert closed == ["c-close", "b-close", "a-exit"]


def test_reserved_name_rejected() -> None:
    class Clash(InstroPlug):
        def build(self):
            return {"build": InstroDMM(name="dmm", driver=VirtualDMM())}

    with pytest.raises(ValueError, match="reserved"):
        Clash()


def _run(publisher, bench_cls=None):
    @htf.measures(htf.Measurement("vout").in_range(4.5, 5.5).with_units("V"), htf.Measurement("label"))
    def good(test):
        test.measurements.vout = 5.0
        test.measurements.label = "ok"

    @htf.measures(htf.Measurement("iout").in_range(0, 1))
    def bad(test):
        test.measurements.iout = 2.0

    test = htf.Test(good, bad, test_name="board")
    test.add_output_callbacks(PublisherOutput([publisher]))
    return test.execute(test_start=lambda: "SN123")


def test_publisher_output_publishes_measurements_and_outcomes() -> None:
    fake = FakePublisher()
    _run(fake)
    by_channel = {next(iter(r.channel_data)): r for r in fake.records}
    assert set(by_channel) == {
        "board.vout",
        "board.label",
        "board.good.outcome",
        "board.iout",
        "board.bad.outcome",
        "board.outcome",
        "board.trigger_phase.outcome",  # OpenHTF phase that runs test_start
    }
    vout = by_channel["board.vout"]
    assert vout.channel_data["board.vout"] == [5.0]
    assert isinstance(vout.timestamps[0], int) and vout.timestamps[0] > 1e18
    assert vout.tags is not None
    assert vout.tags["dut_id"] == "SN123"
    assert vout.tags["phase"] == "good"
    assert vout.tags["units"] == "V"
    assert vout.tags["measurement_outcome"] == "PASS"
    assert vout.tags["phase_outcome"] == "PASS"
    assert vout.tags["outcome"] == "FAIL"  # the outcome of the whole test, not of the phase
    assert by_channel["board.label"].channel_data["board.label"] == ["ok"]
    assert (by_channel["board.iout"].tags or {})["measurement_outcome"] == "FAIL"
    assert by_channel["board.good.outcome"].channel_data["board.good.outcome"] == ["PASS"]
    assert by_channel["board.bad.outcome"].channel_data["board.bad.outcome"] == ["FAIL"]
    assert by_channel["board.outcome"].channel_data["board.outcome"] == ["FAIL"]
    assert not fake.closed


def test_unset_and_dimensioned_measurements_are_skipped() -> None:
    @htf.measures(htf.Measurement("never"), htf.Measurement("sweep").with_dimensions("V"))
    def phase(test):
        test.measurements.sweep[1.0] = 2.0

    fake = FakePublisher()
    test = htf.Test(phase, test_name="board")
    test.add_output_callbacks(PublisherOutput([fake]))
    test.execute(test_start=lambda: "SN1")
    assert {next(iter(r.channel_data)) for r in fake.records} == {
        "board.phase.outcome",
        "board.outcome",
        "board.trigger_phase.outcome",
    }


def test_end_to_end_with_plug_and_jsonl(tmp_path: Path) -> None:
    publisher = SharedPublisher(FilePublisher(directory=tmp_path, format="jsonl", custom_file_name="run"))

    class SharedBench(InstroPlug):
        def build(self):
            return {"dmm": InstroDMM(name="dmm", driver=VirtualDMM(), publishers=[publisher.clone()])}

    @plug(bench=SharedBench)
    def read(test, bench):
        test.measurements.vdc = bench.dmm.read_dc_voltage().latest

    read = htf.measures(htf.Measurement("vdc").in_range(1.0, 1.5))(read)
    test = htf.Test(read, test_name="board")
    test.add_output_callbacks(PublisherOutput([publisher]))
    record = test.execute(test_start=lambda: "SN9")
    publisher.close()
    assert record is not None

    rows = [json.loads(line) for line in (tmp_path / "run.jsonl").read_text().splitlines()]
    channels = {ch for row in rows for ch in row["channel_data"]}
    assert {"board.vdc", "board.outcome", "board.read.outcome"} <= channels
    outcome = next(r for r in rows if "board.outcome" in r["channel_data"])
    assert outcome["channel_data"]["board.outcome"] == ["PASS"]
    assert outcome["tags"]["dut_id"] == "SN9"
