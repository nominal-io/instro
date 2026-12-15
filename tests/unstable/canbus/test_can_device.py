"""Tests for CanDevice against python-can's in-process virtual bus (issue #641)."""

from collections.abc import Iterator
from pathlib import Path
from unittest.mock import Mock
from uuid import uuid4

import can
import cantools
import pytest

from instro.unstable.canbus import CanDevice
from instro.unstable.transports.can import CanConfig, CanTransport

DBC = Path(__file__).parent / "vehicle.dbc"
J1939_DBC = Path(__file__).parent / "j1939.dbc"


@pytest.fixture
def channel() -> str:
    """A virtual-bus channel name no other test shares."""
    return f"test-{uuid4()}"


@pytest.fixture
def peer(channel: str) -> Iterator[can.BusABC]:
    """The other node on the bus: sends frames to the device and receives what it writes."""
    bus = can.Bus(interface="virtual", channel=channel)
    yield bus
    bus.shutdown()


def _device(connection: str | CanTransport, **overrides: object) -> CanDevice:
    config = {"device": {"name": "vehicle_bus"}, "dbc": DBC, **overrides}
    if isinstance(connection, CanTransport):
        return CanDevice(config, connection=connection)
    return CanDevice(config, connection={"interface": "virtual", "channel": connection})


@pytest.fixture
def device(channel: str) -> Iterator[CanDevice]:
    """An open device receiving every DBC message."""
    bus = _device(channel)
    bus.open()
    yield bus
    bus.close()


def _bms_status(volts_raw: bytes, amps_raw: bytes) -> can.Message:
    return can.Message(arbitration_id=0x123, data=volts_raw + amps_raw + bytes(4), is_extended_id=False)


def test_devices_sharing_a_transport_keep_the_bus_open_until_the_last_closes(channel: str) -> None:
    transport = CanTransport(CanConfig(channel=channel, interface="virtual"))
    first, second = _device(transport), _device(transport)

    first.open()
    second.open()
    first.close()
    assert transport.is_open

    second.close()
    assert not transport.is_open


def test_read_decodes_the_newest_frame_with_dbc_scaling(device: CanDevice, peer: can.BusABC) -> None:
    peer.send(_bms_status(volts_raw=(10_000).to_bytes(2, "little"), amps_raw=bytes(2)))
    # pack_voltage: raw 40000 * 0.01 V; pack_current: raw -125 * 0.1 A
    peer.send(_bms_status(volts_raw=(40_000).to_bytes(2, "little"), amps_raw=(-125).to_bytes(2, "little", signed=True)))

    voltage = device.read("BMS_Status.pack_voltage")
    current = device.read("BMS_Status.pack_current")

    assert voltage.channel_data == {"vehicle_bus.BMS_Status.pack_voltage": [400.0]}
    assert current.latest == -12.5


def test_frames_match_on_id_and_id_type(device: CanDevice, peer: can.BusABC) -> None:
    peer.send(can.Message(arbitration_id=0x123, data=bytes(8), is_extended_id=True))  # not BMS_Status: wrong id type
    peer.send(can.Message(arbitration_id=0x18FF50E5, data=(-1500).to_bytes(2, "little", signed=True) + bytes(6)))

    assert device.read("Motor_Feedback.speed").latest == -1500
    with pytest.raises(RuntimeError, match="No 'BMS_Status.pack_voltage' value received"):
        device.read("BMS_Status.pack_voltage")


def test_read_rejects_messages_outside_rx_messages(channel: str) -> None:
    bus = _device(channel, rx_messages=["BMS_Status"])
    bus.open()
    try:
        with pytest.raises(KeyError, match="'Motor_Feedback.speed' is not an input signal"):
            bus.read("Motor_Feedback.speed")
    finally:
        bus.close()


def test_poll_publishes_each_message_with_a_new_frame_once(device: CanDevice, peer: can.BusABC) -> None:
    peer.send(_bms_status(volts_raw=(40_000).to_bytes(2, "little"), amps_raw=bytes(2)))

    [measurement] = device.poll()

    assert measurement.channel_data == {
        "vehicle_bus.BMS_Status.pack_voltage": [400.0],
        "vehicle_bus.BMS_Status.pack_current": [0.0],
    }
    assert device.poll() == []  # nothing new on the bus


def test_poll_keeps_only_the_newest_frames_past_the_unpublished_frame_limit(channel: str, peer: can.BusABC) -> None:
    bus = CanDevice(
        {"device": {"name": "vehicle_bus"}, "dbc": DBC},
        connection={"interface": "virtual", "channel": channel},
        unpublished_frame_limit=2,
    )
    bus.open()
    try:
        for volts_raw in (10_000, 20_000, 30_000):
            peer.send(_bms_status(volts_raw=volts_raw.to_bytes(2, "little"), amps_raw=bytes(2)))

        [measurement] = bus.poll()

        assert measurement.channel_data["vehicle_bus.BMS_Status.pack_voltage"] == [200.0, 300.0]
    finally:
        bus.close()


@pytest.fixture
def tx_device(channel: str) -> Iterator[CanDevice]:
    """An open device allowed to send Motor_Command."""
    bus = _device(channel, tx_messages=["Motor_Command"])
    bus.open()
    yield bus
    bus.close()


def test_write_sends_the_whole_frame_keeping_earlier_signal_values(tx_device: CanDevice, peer: can.BusABC) -> None:
    tx_device.write("Motor_Command.torque_request", 12.5)
    command = tx_device.write("Motor_Command.enable", 1)

    peer.recv(timeout=1.0)
    frame = peer.recv(timeout=1.0)
    assert frame is not None
    assert (frame.arbitration_id, frame.is_extended_id) == (0x200, False)
    # torque_request kept at raw 125 (12.5 Nm / 0.1) while enable is set
    assert bytes(frame.data[:3]) == bytes([125, 0, 1])
    assert command.channel_data == {"vehicle_bus.Motor_Command.enable.cmd": 1}


def test_write_outside_the_dbc_range_sends_nothing(tx_device: CanDevice, peer: can.BusABC) -> None:
    with pytest.raises(cantools.database.EncodeError, match="torque_request"):
        tx_device.write("Motor_Command.torque_request", 999)

    assert peer.recv(timeout=0.05) is None


def test_remote_frames_are_skipped_and_truncated_frames_decode_the_signals_that_fit(
    device: CanDevice, peer: can.BusABC
) -> None:
    peer.send(_bms_status(volts_raw=(40_000).to_bytes(2, "little"), amps_raw=bytes(2)))
    peer.send(can.Message(arbitration_id=0x123, is_extended_id=False, is_remote_frame=True, dlc=8))
    peer.send(can.Message(arbitration_id=0x123, is_extended_id=False, data=b"\x01\x02"))  # DLC 2, DBC says 8
    peer.send(can.Message(arbitration_id=0x18FF50E5, data=(-1500).to_bytes(2, "little", signed=True) + bytes(6)))

    published = [m.channel_data for m in device.poll()]

    assert published == [
        {"vehicle_bus.BMS_Status.pack_voltage": [400.0], "vehicle_bus.BMS_Status.pack_current": [0.0]},
        {"vehicle_bus.BMS_Status.pack_voltage": [5.13]},  # raw 0x0201 * 0.01 V; pack_current does not fit
        {"vehicle_bus.Motor_Feedback.speed": [-1500]},
    ]


def test_send_frame_sends_raw_bytes_outside_the_dbc(device: CanDevice, peer: can.BusABC) -> None:
    device.send_frame(0x7DF, b"\x02\x01\x0d", is_extended_id=False)

    frame = peer.recv(timeout=1.0)
    assert frame is not None
    assert (frame.arbitration_id, frame.is_extended_id, bytes(frame.data)) == (0x7DF, False, b"\x02\x01\x0d")


def test_defined_input_signals_rename_channels_and_drop_the_rest(channel: str, peer: can.BusABC) -> None:
    bus = _device(channel, input_signals={"pack_voltage": "BMS_Status.pack_voltage"})
    bus.open()
    try:
        peer.send(_bms_status(volts_raw=(40_000).to_bytes(2, "little"), amps_raw=bytes(2)))

        [measurement] = bus.poll()

        assert measurement.channel_data == {"vehicle_bus.pack_voltage": [400.0]}
    finally:
        bus.close()


def test_periodic_send_repeats_the_frame_and_takes_later_writes(tx_device: CanDevice, peer: can.BusABC) -> None:
    tx_device.write("Motor_Command.torque_request", 1.0)
    peer.recv(timeout=1.0)  # the write's own frame
    tx_device.start_periodic("Motor_Command.torque_request", period=0.01)
    first = peer.recv(timeout=1.0)

    tx_device.write("Motor_Command.torque_request", 2.0)
    later = [peer.recv(timeout=1.0) for _ in range(20)]
    tx_device.stop_periodic("Motor_Command.torque_request")

    assert first is not None and first.data[0] == 10  # 1.0 Nm / 0.1
    assert any(frame is not None and frame.data[0] == 20 for frame in later)


def test_input_names_ending_in_state_are_rejected(channel: str) -> None:
    bus = _device(channel)

    with pytest.raises(ValueError, match=r"\.state"):
        bus.define_input_signal("pack_voltage.state", "BMS_Status.pack_voltage")


def test_poll_publishes_a_value_table_label_on_the_state_channel(device: CanDevice, peer: can.BusABC) -> None:
    peer.send(can.Message(arbitration_id=0x200, data=bytes([0, 0, 1]) + bytes(5), is_extended_id=False))

    [measurement] = device.poll()

    assert measurement.channel_data == {
        "vehicle_bus.Motor_Command.torque_request": [0.0],
        "vehicle_bus.Motor_Command.enable": [1],
        "vehicle_bus.Motor_Command.enable.state": ["ON"],
    }


def test_write_takes_a_value_table_label(tx_device: CanDevice, peer: can.BusABC) -> None:
    tx_device.write("Motor_Command.enable", "ON")

    frame = peer.recv(timeout=1.0)
    assert frame is not None and frame.data[2] == 1


def test_send_sets_several_signals_in_one_frame(tx_device: CanDevice, peer: can.BusABC) -> None:
    tx_device.send({"Motor_Command.torque_request": 12.5, "Motor_Command.enable": 1})

    frame = peer.recv(timeout=1.0)
    assert frame is not None and bytes(frame.data[:3]) == bytes([125, 0, 1])
    assert peer.recv(timeout=0.05) is None


def test_defined_output_signals_rename_commands_and_reject_the_rest(channel: str) -> None:
    bus = _device(channel, output_signals={"torque": "Motor_Command.torque_request"})
    bus.open()
    try:
        command = bus.write("torque", 12.5)

        assert command.channel_data == {"vehicle_bus.torque.cmd": 12.5}
        with pytest.raises(KeyError, match="'Motor_Command.enable' is not an output signal"):
            bus.write("Motor_Command.enable", 1)
    finally:
        bus.close()


def test_a_name_or_dbc_signal_defined_twice_is_rejected(channel: str) -> None:
    bus = _device(channel, input_signals={"volts": "BMS_Status.pack_voltage"})

    with pytest.raises(ValueError, match="'volts' is already an input"):
        bus.define_input_signal("volts", "BMS_Status.pack_current")
    with pytest.raises(ValueError, match="'BMS_Status.pack_voltage' is already an input"):
        bus.define_input_signal("pack_volts", "BMS_Status.pack_voltage")


def test_stop_periodic_ends_the_frames(tx_device: CanDevice, peer: can.BusABC) -> None:
    tx_device.start_periodic("Motor_Command.enable", period=0.005)
    assert peer.recv(timeout=1.0) is not None

    tx_device.stop_periodic("Motor_Command.enable")
    while peer.recv(timeout=0.0) is not None:  # the frames sent before the stop
        pass

    assert peer.recv(timeout=0.05) is None


def test_failed_open_releases_the_transport(channel: str, monkeypatch: pytest.MonkeyPatch) -> None:
    transport = CanTransport(CanConfig(channel=channel, interface="virtual"))
    bus = _device(transport)
    monkeypatch.setattr(transport, "subscribe", Mock(side_effect=RuntimeError("no subscription")))

    with pytest.raises(RuntimeError, match="no subscription"):
        bus.open()

    assert not transport.is_open


@pytest.fixture
def j1939_device(channel: str) -> Iterator[CanDevice]:
    """An open device on the J1939 DBC, which sends from source address 0x25."""
    bus = _device(channel, dbc=J1939_DBC, j1939_source_address=0x25)
    bus.open()
    yield bus
    bus.close()


def test_j1939_message_matches_at_any_priority_and_from_any_source_when_its_pgn_is_unique(
    j1939_device: CanDevice, peer: can.BusABC
) -> None:
    # Engine_Speed is 0x0CF00400 in the DBC: priority 3, PGN 0xF004, source address 0x00. 1000 rpm is raw 8000.
    peer.send(can.Message(arbitration_id=0x18F00400, data=bytes(3) + (8000).to_bytes(2, "little") + bytes(3)))
    assert j1939_device.read("Engine_Speed.rpm").latest == 1000

    peer.send(can.Message(arbitration_id=0x0CF00431, data=bytes(3) + (16000).to_bytes(2, "little") + bytes(3)))
    assert j1939_device.read("Engine_Speed.rpm").latest == 2000


def test_j1939_messages_that_share_a_pgn_match_on_their_source_address(
    j1939_device: CanDevice, peer: can.BusABC
) -> None:
    # Battery_A (source address 0x10) and Battery_B (0x20) share PGN 0xFEF7. 50 V is raw 1000.
    peer.send(can.Message(arbitration_id=0x0CFEF720, data=(1000).to_bytes(2, "little") + bytes(6)))
    peer.send(can.Message(arbitration_id=0x18FEF730, data=(2000).to_bytes(2, "little") + bytes(6)))  # neither source

    assert j1939_device.read("Battery_B.volts").latest == 50
    with pytest.raises(RuntimeError, match="No 'Battery_A.volts' value received"):
        j1939_device.read("Battery_A.volts")


def test_j1939_source_address_replaces_the_source_address_of_sent_frames(
    j1939_device: CanDevice, peer: can.BusABC
) -> None:
    j1939_device.write("Torque_Command.torque", 5.0)

    frame = peer.recv(timeout=1.0)
    assert frame is not None and frame.arbitration_id == 0x18FF1025  # 0x18FF10FE in the DBC
