"""Tests for checked-in example assets."""

from __future__ import annotations

import csv
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from instro.dmm.config import DMMConfig
from instro.eload.config import ELoadConfig
from instro.ethernetip import EtherNetIPConfig
from instro.modbus import ModbusConfig
from instro.psu.config import PSUConfig
from instro.scope.config import ScopeConfig

REPO_ROOT = Path(__file__).resolve().parents[1]
EXAMPLES_DIR = REPO_ROOT / "examples"
EXAMPLE_JSON_CONFIGS = sorted(EXAMPLES_DIR.rglob("*.json"))
ETHERNETIP_EXAMPLES = sorted((EXAMPLES_DIR / "ethernetip").glob("*.py"))
ETHERNETIP_MYPY_PATHS = [
    REPO_ROOT,
    REPO_ROOT / "packages/instro-ethernetip",
]

# Protocol-style configs (Modbus, EtherNet/IP) declare a top-level "protocol" string and
# have their own from_json(path) classmethod. Instrument-style configs (PSU, DMM) declare
# "instrument" instead and are validated straight from the parsed dict, since those configs
# are built via Instro<Category>(config=...) at the HAL level, not their own from_json.
CONFIG_LOADERS = {
    "modbus": ModbusConfig,
    "ethernetip": EtherNetIPConfig,
}
INSTRUMENT_LOADERS = {
    "InstroPSU": PSUConfig,
    "InstroDMM": DMMConfig,
    "InstroELoad": ELoadConfig,
    "InstroScope": ScopeConfig,
}


@pytest.mark.parametrize("config_path", EXAMPLE_JSON_CONFIGS, ids=lambda path: str(path.relative_to(REPO_ROOT)))
def test_example_json_configs_parse(config_path: Path) -> None:
    """Example JSON configs should be valid for the protocol/instrument they declare."""
    raw_config = json.loads(config_path.read_text(encoding="utf-8"))
    protocol = raw_config.get("protocol")
    instrument = raw_config.get("instrument")

    if protocol is not None:
        assert protocol in CONFIG_LOADERS, f"{config_path} declares unsupported protocol {protocol!r}"
        config = CONFIG_LOADERS[protocol].from_json(config_path)
        assert config.protocol == protocol
    elif instrument is not None:
        assert instrument in INSTRUMENT_LOADERS, f"{config_path} declares unsupported instrument {instrument!r}"
        config = INSTRUMENT_LOADERS[instrument].model_validate(raw_config)
        assert config.instrument == instrument
    else:
        pytest.fail(f"{config_path} declares neither 'protocol' nor 'instrument'")


def test_ethernetip_examples_type_check(tmp_path: Path) -> None:
    """EtherNet/IP examples should keep matching the public Python API."""
    pytest.importorskip("mypy", reason="mypy is required to type-check examples")

    config = tmp_path / "mypy.ini"
    config.write_text(
        "\n".join(
            [
                "[mypy]",
                "namespace_packages = True",
                "explicit_package_bases = True",
                "",
            ]
        ),
        encoding="utf-8",
    )

    result = subprocess.run(
        [
            sys.executable,
            "-m",
            "mypy",
            f"--config-file={config}",
            *map(str, ETHERNETIP_EXAMPLES),
        ],
        cwd=REPO_ROOT,
        check=False,
        capture_output=True,
        text=True,
        env={
            **os.environ,
            "MYPYPATH": os.pathsep.join(map(str, ETHERNETIP_MYPY_PATHS)),
        },
    )

    assert result.returncode == 0, result.stdout + result.stderr


@pytest.mark.parametrize("script", ["psu.py", "psu_background_daemon.py"])
@pytest.mark.parametrize("args", [[], ["--simulate"]], ids=["virtual", "simulate"])
def test_psu_examples_run(script: str, args: list[str], tmp_path: Path) -> None:
    """Run each PSU example without hardware and check that it records voltage."""
    example = EXAMPLES_DIR / "psu" / script
    # A local checkout may have been edited to enable a physical supply.
    settings = example.read_text(encoding="utf-8").splitlines()
    assert any(line.partition("#")[0].strip() == "VISA_RESOURCE = None" for line in settings), (
        f"Set VISA_RESOURCE to None in {script} before running this test."
    )

    command = [sys.executable]
    if "--simulate" in args:
        command.append(str(REPO_ROOT / "tests/psu/simulated/simulated_psu_safe_startup_and_shutdown.py"))
    result = subprocess.run(
        [*command, str(example), *args],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        timeout=30,
        env={**os.environ, "TMPDIR": str(tmp_path), "INSTRO_EXAMPLE_DURATION": "1"},
    )
    assert result.returncode == 0, result.stdout + result.stderr

    files = list(tmp_path.rglob("*.csv"))
    assert len(files) == 1, files
    with files[0].open(encoding="utf-8", newline="") as stream:
        readings = csv.DictReader(stream)
        assert any(row["channel"].endswith(".voltage") and float(row["value"]) > 0 for row in readings)
