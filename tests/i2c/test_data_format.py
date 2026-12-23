"""Unit tests for DataFormat packing and unpacking, including signed unscaled formats."""

import pytest

from instro.i2c.types import DataFormat, LinearScaling, RegisterDef


def test_signed_unscaled_raw_from_float_packs_twos_complement():
    fmt = DataFormat(transfer_bits=8, signed=True)

    assert fmt.raw_from_float(-5.0) == 0xFB
    assert fmt.float_from_raw(0xFB) == -5.0


@pytest.mark.parametrize("value", [-128.0, -1.0, 0.0, 127.0])
def test_signed_unscaled_round_trips_across_range(value: float):
    fmt = DataFormat(transfer_bits=8, signed=True)

    assert fmt.float_from_raw(fmt.raw_from_float(value)) == value


def test_signed_unscaled_round_trips_in_offset_narrow_field():
    fmt = DataFormat(transfer_bits=16, data_width_bits=12, data_lsb=4, signed=True)

    raw = fmt.raw_from_float(-2048.0)

    assert raw == 0x8000
    assert fmt.float_from_raw(raw) == -2048.0
    assert fmt.raw_from_float(-1.0) == 0xFFF0


def test_unsigned_unscaled_round_trips_in_offset_narrow_field():
    fmt = DataFormat(transfer_bits=16, data_width_bits=12, data_lsb=4)

    assert fmt.raw_from_float(4095.0) == 0xFFF0
    assert fmt.float_from_raw(fmt.raw_from_float(0x123)) == 0x123


@pytest.mark.parametrize("value", [-129.0, 128.0])
def test_signed_unscaled_rejects_out_of_range(value: float):
    with pytest.raises(ValueError, match="out of range"):
        DataFormat(transfer_bits=8, signed=True).raw_from_float(value)


@pytest.mark.parametrize("value", [-1.0, 256.0])
def test_unsigned_unscaled_rejects_out_of_range(value: float):
    with pytest.raises(ValueError, match="out of range"):
        DataFormat(transfer_bits=8).raw_from_float(value)


def test_register_def_delegates_signed_raw_from_float():
    reg = RegisterDef(alias="temp", register=0x00, format=DataFormat(transfer_bits=8, signed=True))

    assert reg.raw_from_float(-5.0) == 0xFB


def test_signed_scaled_raw_from_float_still_packs_negative():
    fmt = DataFormat(transfer_bits=8, signed=True, scaling=LinearScaling(gain=0.5))

    assert fmt.raw_from_float(-2.5) == 0xFB
