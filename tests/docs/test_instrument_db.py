import importlib.util
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parents[2] / "docs" / "_ext"))

import instrument_db  # noqa: E402
from instrument_db.mock import traces_for, workbook_svg  # noqa: E402
from instrument_db.records import InstrumentRecord  # noqa: E402
from instrument_db.render import home_page, library_pages, rel_url, stub_page  # noqa: E402
from instrument_db.sources import (  # noqa: E402
    InstroSource,
    QcodesSource,
    _base_category,
    _first_line,
    pymeasure_category,
    qcodes_category,
)


def _scope() -> InstrumentRecord:
    return InstrumentRecord(
        driver_type="instro",
        category="scope",
        manufacturer="Keysight",
        model="1200X",
        name="Keysight1200X",
        import_path="instro.scope.drivers.keysight_1200x.Keysight1200X",
        extra={
            "required_params": ["visa_resource"],
            "param_names": ["visa_resource"],
            "num_channels": 2,
            "import_from": "instro.drivers",
            "instrument_module": "instro",
            "instrument_class": "InstroScope",
        },
    )


def _smu() -> InstrumentRecord:
    return InstrumentRecord(
        driver_type="pymeasure",
        category="dmm",
        manufacturer="Keithley",
        model="2400",
        name="Keithley2400",
        import_path="pymeasure.instruments.keithley.keithley2400.Keithley2400",
        extra={
            "id": "keithley-Keithley2400",
            "vendor_package": "keithley",
            "package_import": "pymeasure.instruments.keithley",
            "required_params": ["adapter"],
            "read_example": "current",
        },
    )


def test_stub_code_follows_the_driver_type(tmp_path):
    instro_page = stub_page(_scope(), tmp_path)
    assert 'driver=Keysight1200X("<visa_resource>")' in instro_page
    assert "num_channels=2" in instro_page

    pymeasure_page = stub_page(_smu(), tmp_path)
    assert "from pymeasure.instruments.keithley import Keithley2400" in pymeasure_page
    assert "print(keithley2400.current)" in pymeasure_page
    assert "PymeasureInstrument(" in pymeasure_page
    assert "InstroScope" not in pymeasure_page


def test_stub_links_the_reference_api(tmp_path):
    scope = _scope()
    assert f"**Reference API:** {{py:obj}}`{scope.name} <{scope.import_path}>`" in stub_page(scope, tmp_path)
    smu = _smu()
    assert (
        "**Reference API:** [`Keithley2400`](https://pymeasure.readthedocs.io/en/latest/api/instruments/keithley/"
        "keithley2400.html#pymeasure.instruments.keithley.keithley2400.Keithley2400)"
    ) in stub_page(smu, tmp_path)


def test_stub_shows_the_picture_found_by_convention(tmp_path):
    (tmp_path / "instruments/images/pymeasure").mkdir(parents=True)
    (tmp_path / "instruments/images/pymeasure/keithley-keithley2400.png").write_bytes(b"")

    assert "![Keithley 2400](/instruments/images/pymeasure/keithley-keithley2400.png)" in stub_page(_smu(), tmp_path)
    assert "![" not in stub_page(_scope(), tmp_path)


def test_home_lists_every_instrument_with_relative_links(tmp_path):
    page = home_page([_scope(), _smu()], tmp_path)

    assert 'href="instro/keysight1200x/"' in page
    assert 'href="pymeasure/keithley-keithley2400/"' in page
    assert rel_url("instruments/type/scope", "instruments/instro/keysight1200x") == "../../instro/keysight1200x/"


def test_home_cards_show_the_photo_found_by_convention_else_the_type_drawing(tmp_path):
    (tmp_path / "instruments/images/pymeasure").mkdir(parents=True)
    (tmp_path / "instruments/images/pymeasure/keithley-keithley2400.webp").write_bytes(b"")
    (tmp_path / "_static/instrument-types").mkdir(parents=True)
    (tmp_path / "_static/instrument-types/scope.svg").write_text("<svg/>")

    page = home_page([_scope(), _smu()], tmp_path)

    assert 'src="images/pymeasure/keithley-keithley2400.webp"' in page
    assert 'src="../_static/instrument-types/scope.svg"' in page  # the scope has no photo
    assert 'data-category="dmm"' in page  # a tile for each type
    # a card's library is its own link, to the library's page, that the page's script turns into a filter
    assert '<a class="idb-card-lib" href="library/pymeasure/" data-driver="pymeasure"' in page
    assert (
        '<span class="idb-type-count">1</span></a>' in page
    )  # the count is the tile's last child, pinned to its corner


@pytest.mark.parametrize(
    ("setting", "env", "expected"),
    [
        ("build", None, "build"),
        ({"pymeasure": "release", "default": "build"}, None, "release"),
        ({"instro": "release"}, None, "build"),
        ("build", "release", "release"),
    ],
)
def test_refresh_mode(monkeypatch, setting, env, expected):
    monkeypatch.delenv(instrument_db.ENV_VAR, raising=False)
    if env:
        monkeypatch.setenv(instrument_db.ENV_VAR, env)

    assert instrument_db.refresh_mode(setting, "pymeasure") == expected


def test_release_mode_reads_the_snapshot_and_refresh_forces_live(tmp_path, monkeypatch):
    monkeypatch.delenv(instrument_db.ENV_VAR, raising=False)
    path = tmp_path / "snapshot.json"
    instrument_db.write_snapshot(path, {"pymeasure": [_smu()]})

    records, live = instrument_db.collect("release", {"pymeasure": {}}, path)
    assert records["pymeasure"] == [_smu()]
    assert live == set()

    monkeypatch.setattr(
        instrument_db, "make_source", lambda name, **_: type("S", (), {"discover": lambda s: [_scope()]})()
    )
    records, live = instrument_db.collect("release", {"pymeasure": {}}, path, refresh=["pymeasure"])
    assert records["pymeasure"] == [_scope()]
    assert live == {"pymeasure"}


def test_snapshot_is_stable_so_refreshes_diff_cleanly(tmp_path):
    path = tmp_path / "snapshot.json"
    assert instrument_db.write_snapshot(path, {"instro": [_scope()]})
    assert not instrument_db.write_snapshot(path, {"instro": [_scope()]})
    assert json.loads(path.read_text())["sources"]["instro"][0]["name"] == "Keysight1200X"


def test_pymeasure_category_uses_overrides_before_keywords():
    assert pymeasure_category("Foo", "A digital oscilloscope") == "scope"
    assert pymeasure_category("Foo", "A digital oscilloscope", {"Foo": "rf"}) == "rf"
    assert pymeasure_category("Foo", "Something unusual") == "other"


def test_first_line_joins_a_wrapped_first_sentence():
    doc = "Represent the Keithley 2400 SourceMeter and provide a\nhigh-level interface. More detail.\n\nLater."

    assert _first_line(doc) == "Represent the Keithley 2400 SourceMeter and provide a high-level interface"


def test_docstring_examples_take_python_blocks_and_skip_other_languages():
    from instrument_db.sources import docstring_examples

    doc = (
        "A thing.\n\n.. code-block:: python\n    :linenos:\n\n    smu = Thing(1)\n    smu.reset()\n\n"
        ".. code-block:: console\n\n    $ not python\n\nUsage::\n\n    thing.read()\n\nAfter."
    )

    assert docstring_examples(doc) == ["smu = Thing(1)\nsmu.reset()", "thing.read()"]


def test_with_instro_attaches_after_construction_and_keeps_the_rest():
    from instrument_db.render import with_instro

    code = "smu = Keithley2400(\n    'GPIB::1',\n)\nsmu.reset()\nprint(smu.voltage)"

    adapted = with_instro(_smu(), code)

    assert adapted.splitlines() == [
        "from pymeasure.instruments.keithley import Keithley2400",
        "from instro.lib import NominalCorePublisher",
        "from instro.pymeasure import attach",
        "",
        "smu = Keithley2400(",
        "    'GPIB::1',",
        ")",
        'recorder = attach(smu, "smu", [NominalCorePublisher(dataset_rid="<dataset rid>")])',
        "smu.reset()",
        "print(smu.voltage)",
        "",
        "recorder.close()  # flush and close the publishers",
    ]


def test_with_wrapper_moves_the_example_inside_pymeasure_instrument():
    from instrument_db.render import with_wrapper

    code = "from pymeasure.instruments.keithley import Keithley2400\n\nsmu = Keithley2400('GPIB::1')\nsmu.reset()\nx = 1\nprint(smu.voltage)"

    adapted = with_wrapper(_smu(), code)

    assert adapted.splitlines() == [
        "from pymeasure.instruments.keithley import Keithley2400",
        "from instro.pymeasure import PymeasureInstrument",
        "",
        "with PymeasureInstrument(",
        '    name="smu",',
        "    instrument=Keithley2400('GPIB::1'),",
        '    dataset_rid="<dataset rid>",',
        ") as smu:",
        "    smu.device.reset()",
        "    x = 1",
        "    print(smu.device.voltage)",
    ]


def test_with_wrapper_flattens_a_multiline_constructor():
    from instrument_db.render import with_wrapper

    adapted = with_wrapper(
        _smu(), 'smu = Keithley2400("GPIB::1",\n                  timeout=5000,\n                  )\nsmu.reset()'
    )

    assert "    instrument=Keithley2400('GPIB::1', timeout=5000)," in adapted


def test_with_instro_leaves_examples_that_never_build_the_driver():
    from instrument_db.render import with_instro, with_wrapper

    assert with_instro(_smu(), "smu.reset()") is None
    assert with_wrapper(_smu(), "smu = Keithley2400(1)") is None  # nothing to run inside the with block
    assert with_instro(_smu(), "this is not python(") is None


def test_stub_shows_the_instro_adapted_docstring_example(tmp_path):
    record = _smu()
    record = InstrumentRecord(
        **{**record.__dict__, "extra": {**record.extra, "examples": ["smu = Keithley2400(1)\nsmu.reset()"]}}
    )

    page = stub_page(record, tmp_path)

    assert "emphasize" not in page
    assert 'recorder = attach(smu, "smu"' in page
    assert "### With a PymeasureInstrument" in page
    assert "### With existing pymeasure code (`attach()`)" in page
    assert ") as smu:" in page
    assert "## Using the pymeasure driver" not in page


def test_instro_category_follows_the_base_class_and_nested_vendor_packages_are_walked(tmp_path):
    assert _base_category(["ELoadDriverBase"]) == "eload"
    assert _base_category(["object"]) is None

    nested = tmp_path / "ni"
    nested.mkdir()
    (nested / "__init__.py").write_text("")
    (nested / "nidaq.py").write_text("")
    names = [n for n, _ in InstroSource._modules("pkg.drivers", [str(tmp_path)])]
    assert names == ["pkg.drivers.ni", "pkg.drivers.ni.nidaq"]


def test_vendor_sdk_driver_packages_are_found_without_being_installed():
    """Drivers in ``packages/`` (``instro-daq-ni`` ...) are read from source, so a docs build needs no vendor SDK."""
    found = {r.name: r for r in InstroSource().discover()}
    for name in ("NIDAQDriver", "LabJackTSeriesDriver", "MCCDriver", "Aardvark"):
        assert name in found, f"{name} is missing from the instrument database"
        assert found[name].manufacturer != "Other"
    # a driver the importable walk also finds is listed once
    paths = [r.import_path for r in InstroSource().discover()]
    assert len(paths) == len(set(paths))


def test_stub_ends_with_the_code_that_sends_the_data_to_nominal_and_a_mock_of_the_workbook(tmp_path):
    scope = stub_page(_scope(), tmp_path)
    assert scope.index("## Send the data to Nominal") > scope.index("## Creating the instrument")
    assert "workbook = run.create_workbook(" in scope
    assert "Open the Workbook link and plot the instrument's channels, as in the mock below." in scope
    assert "The new workbook has no panels" not in scope
    # the workbook and its link are the last two lines of the code
    code = scope.split("```python\n")[-1].split("```")[0].rstrip("\n").splitlines()
    assert code[-2].startswith("workbook = run.create_workbook(") and code[-1].startswith("print(workbook.nominal_url)")
    assert "publishers=[NominalCorePublisher(dataset=dataset)]" in scope
    assert 'class="nbm"' in scope
    assert "myScope.ch1.waveform" in scope  # the channel the scope's mock plots, named for the instrument
    assert "https://app.gov.nominal.io/w/[workbook_id]..." in scope
    assert "https://nominal.io/demo?from=%2Finstro%2Fdocs&amp;cta=find-out" in scope
    assert "Find out if your company is using Nominal" in scope

    pymeasure = stub_page(_smu(), tmp_path)
    assert "PymeasureInstrument(" in pymeasure
    assert 'poll=["current"]' in pymeasure
    pm_code = pymeasure.split("```python\n")[-1].split("```")[0].rstrip("\n").splitlines()
    assert pm_code[-2].startswith("workbook = run.create_workbook(") and pm_code[-1].startswith(
        "print(workbook.nominal_url)"
    )
    assert "keithley2400.current" in pymeasure


def test_the_workbook_mock_is_reproducible_and_plots_the_category_s_channels():
    assert workbook_svg(_scope(), "myScope", "Keysight 1200X") == workbook_svg(_scope(), "myScope", "Keysight 1200X")
    # a pymeasure property that names a quantity leads, in that quantity's unit
    assert traces_for(_smu())[0].unit == "A"


def test_library_pages_count_each_library_and_the_home_filters_by_it(tmp_path):
    pages = library_pages([_scope(), _smu()], tmp_path)

    assert "# pymeasure instruments" in pages["instruments/library/pymeasure"]
    assert "1 instrument has a pymeasure driver" in pages["instruments/library/pymeasure"]
    assert "[pymeasure](/instruments/library/pymeasure.md): 1 instrument" in pages["instruments/library/index"]
    home = home_page([_scope(), _smu()], tmp_path)
    assert 'data-driver="pymeasure"' in home
    assert '<span class="idb-chip-count">1</span>' in home


def _tek(category: str) -> InstrumentRecord:
    return InstrumentRecord(
        driver_type="pymeasure",
        category=category,
        manufacturer="Tektronix",
        model="X1",
        name="TekX1",
        import_path="pymeasure.instruments.tektronix.tekx1.TekX1",
        extra={"vendor_package": "tektronix", "package_import": "pymeasure.instruments.tektronix"},
    )


def test_a_short_is_embedded_by_vendor_and_type_not_model(tmp_path):
    (tmp_path / "_data").mkdir()
    (tmp_path / "_data/instrument_videos.json").write_text(
        json.dumps(
            [
                {
                    "manufacturer": "Tektronix",
                    "category": "scope",
                    "youtube_id": "abc123",
                    "title": "Nominal x Tektronix 4 Series MSO",
                    "caption": "Streams a scope into Nominal.",
                }
            ]
        )
    )

    page = stub_page(_tek("scope"), tmp_path)

    assert 'data-yt="abc123"' in page
    assert "## Nominal x Tektronix 4 Series MSO" in page
    assert "youtube-nocookie" not in page  # the player loads on a click, so the page carries only the thumbnail
    assert "abc123" not in stub_page(_tek("awg"), tmp_path)  # another type of instrument
    assert "abc123" not in stub_page(_scope(), tmp_path)  # another vendor


def _dac() -> InstrumentRecord:
    return InstrumentRecord(
        driver_type="qcodes",
        category="dmm",
        manufacturer="Keithley",
        model="2450",
        name="Keithley2450",
        import_path="qcodes.instrument_drivers.Keithley.Keithley_2450.Keithley2450",
        extra={
            "id": "Keithley-Keithley2450",
            "vendor_package": "Keithley",
            "package_import": "qcodes.instrument_drivers.Keithley",
            "required_params": ["name", "address"],
        },
    )


def test_qcodes_stub_shows_both_instro_forms(tmp_path):
    page = stub_page(_dac(), tmp_path)

    assert "from qcodes.instrument_drivers.Keithley import Keithley2450" in page
    assert 'instrument=Keithley2450("keithley2450_driver", "<address>")' in page
    assert "QcodesInstrument(" in page
    assert 'recorder = attach(keithley2450, "keithley2450"' in page
    assert "PymeasureInstrument" not in page
    assert page.count("read or set parameters here") == 2  # both forms say where the measurement code goes


def test_qcodes_stub_ends_with_the_code_that_sends_the_data_to_nominal(tmp_path):
    page = stub_page(_dac(), tmp_path)

    assert page.index("## Send the data to Nominal") > page.index("## Publishing through instro")
    assert "publishers=[NominalCorePublisher(dataset=dataset)]" in page
    assert "workbook = run.create_workbook(" in page
    assert 'class="nbm"' in page
    pages = library_pages([_dac()], tmp_path)
    assert "# QCoDeS instruments" in pages["instruments/library/qcodes"]
    assert "QCoDeS is an open-source Python framework" in pages["instruments/library/qcodes"]


def test_qcodes_category_uses_the_shared_rules_and_overrides():
    assert qcodes_category("Foo", "A digital oscilloscope") == "scope"
    assert qcodes_category("Foo", "A digital oscilloscope", {"Foo": "rf"}) == "rf"


def test_preamplifiers_are_not_lasers():
    snapshot = json.loads((Path(__file__).parents[2] / "docs" / "_data" / "instrument_snapshot.json").read_text())
    categories = {r["name"]: r["category"] for r in snapshot["sources"]["qcodes"]}
    assert categories["SR560"] == categories["Ithaco1211"] == "other"


@pytest.mark.skipif(importlib.util.find_spec("qcodes") is None, reason="qcodes isn't installed on this Python version")
def test_qcodes_source_lists_drivers_not_base_classes_or_channels():
    found = {r.name: r for r in QcodesSource().discover()}

    assert found["Keithley2450"].manufacturer == "Keithley"
    assert found["Keithley2450"].extra["required_params"] == ["name", "address"]
    assert found["DummyInstrument"].simulated
    assert "KeysightPNABase" not in found  # building block, not an instrument
    assert "DummyChannel" not in found  # a channel, not an instrument
    assert "KeysightInfiniiumBoundMeasurement" not in found  # needs a parent instrument
    paths = [r.import_path for r in found.values()]
    assert len(paths) == len(set(paths))


def test_keywords_from_the_driver_page_and_the_data_file_reach_search_and_the_stub(tmp_path):
    (tmp_path / "scope").mkdir()
    (tmp_path / "scope/Keysight1200X.md").write_text(
        "---\ncard: Keysight 1200X\nkeywords: [DSOX1204G, EDUX1052A]\n---\n"
    )
    (tmp_path / "_data").mkdir()
    (tmp_path / "_data/instrument_keywords.yaml").write_text(
        "instro/keysight1200x: [dsox1204g, DSOX1202A]\npymeasure/keithley-keithley2400: 2401\n"
    )

    page = home_page([_scope(), _smu()], tmp_path)
    data = json.loads(page.split('id="idb-data">', 1)[1].split("</script>", 1)[0])

    assert {e["cl"]: e["kw"] for e in data} == {
        "Keysight1200X": ["dsox1204g", "DSOX1202A", "EDUX1052A"],
        "Keithley2400": ["2401"],
    }
    assert "**Covers:** dsox1204g, DSOX1202A, EDUX1052A" in stub_page(_scope(), tmp_path)


def test_empty_or_boolean_keywords_do_not_break_the_build(tmp_path):
    (tmp_path / "scope").mkdir()
    (tmp_path / "scope/Keysight1200X.md").write_text("---\ncard: Keysight 1200X\nkeywords:\n---\n")
    (tmp_path / "_data").mkdir()
    (tmp_path / "_data/instrument_keywords.yaml").write_text("instro/keysight1200x: [T7, yes]\n")

    with pytest.raises(ValueError, match="keywords must be"):
        home_page([_scope()], tmp_path)

    (tmp_path / "_data/instrument_keywords.yaml").write_text("instro/keysight1200x: [T7]\n")
    page = home_page([_scope()], tmp_path)
    data = json.loads(page.split('id="idb-data">', 1)[1].split("</script>", 1)[0])
    assert data[0]["kw"] == ["T7"]
