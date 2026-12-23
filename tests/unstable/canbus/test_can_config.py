"""Tests for CanDeviceConfig: DBC loading, path resolution, and message-name validation (issue #641)."""

import json
import shutil
from pathlib import Path

import pytest

from instro.unstable.canbus import CanDevice, CanDeviceConfig

DBC = Path(__file__).parent / "vehicle.dbc"


def _config(**overrides: object) -> CanDeviceConfig:
    return CanDeviceConfig.model_validate({"device": {"name": "vehicle_bus"}, "dbc": DBC, **overrides})


def test_from_json_resolves_dbc_next_to_the_json_file(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    shutil.copy(DBC, tmp_path / "vehicle.dbc")
    config_path = tmp_path / "bench.json"
    config_path.write_text(json.dumps({"device": {"name": "vehicle_bus"}, "dbc": "vehicle.dbc"}))
    monkeypatch.chdir(Path(__file__).parent.parent)  # somewhere with no vehicle.dbc

    config = CanDeviceConfig.from_json(config_path)

    assert config.dbc == tmp_path / "vehicle.dbc"
    assert config.get_message("BMS_Status").frame_id == 0x123


def test_rx_and_tx_default_to_every_dbc_message() -> None:
    config = _config()

    assert [m.name for m in config.rx_dbc_messages] == [
        "BMS_Status",
        "Motor_Feedback",
        "Motor_Command",
        "Diagnostics",
    ]
    assert config.tx_dbc_messages == config.rx_dbc_messages


def test_unknown_message_name_fails_at_load_with_the_closest_match() -> None:
    with pytest.raises(KeyError, match="Did you mean 'BMS_Status'"):
        _config(rx_messages=["BMS_Stats"])


def test_multiplexed_tx_message_loads_and_is_not_an_output() -> None:
    bus = CanDevice(_config(tx_messages=["Diagnostics"]), connection={"interface": "virtual", "channel": "unused"})

    assert bus.get_output_signals() == []
    with pytest.raises(KeyError, match="is not an output signal"):
        bus.write("Diagnostics.page", 1)


def test_node_sends_the_messages_it_transmits_and_receives_the_rest() -> None:
    config = _config(node="BMS")

    assert [m.name for m in config.tx_dbc_messages] == ["BMS_Status"]
    assert [m.name for m in config.rx_dbc_messages] == ["Motor_Feedback", "Motor_Command", "Diagnostics"]


def test_dbc_argument_builds_a_device_named_after_the_file() -> None:
    bus = CanDevice(dbc=DBC, node="BMS", connection={"interface": "virtual", "channel": "unused"})

    assert bus.name == "vehicle"
    assert bus.get_output_signals() == ["BMS_Status.pack_voltage", "BMS_Status.pack_current"]
