import pytest

pytest.importorskip("pyarrow")

from instro.lib.publishers.recording import KIND_COMMAND, KIND_MEASUREMENT, RecordingEncoder  # noqa: E402
from instro.lib.types import Command, Measurement  # noqa: E402


def test_measurement_encodes_samples_and_records():
    encoder = RecordingEncoder()
    batch = encoder.encode(
        Measurement({"a": [1.0, 2.0], "b": ["x", "y"]}, [10, 20], tags={"run": "1"}),
        ingest_time_ns=5,
    )

    assert batch.samples.column("timestamp_ns").to_pylist() == [10, 20, 10, 20]
    assert batch.samples.column("value_float64").to_pylist() == [1.0, 2.0, None, None]
    assert batch.samples.column("value_string").to_pylist() == [None, None, "x", "y"]
    assert batch.channels.to_pylist() == [
        {"channel_key": 0, "channel_id": "a", "value_kind": "float64"},
        {"channel_key": 1, "channel_id": "b", "value_kind": "string"},
    ]
    assert batch.batch.to_pylist() == [
        {"ingest_seq": 0, "record_kind": KIND_MEASUREMENT, "tags_json": '{"run": "1"}', "ingest_time_ns": 5}
    ]
    assert batch.records.column("channel").to_pylist() == ["a", "a", "b", "b"]


def test_sequence_and_channel_keys_persist_across_calls():
    encoder = RecordingEncoder()
    encoder.encode(Measurement({"a": [1.0]}, [1]))
    second = encoder.encode(Command({"a": 2.0, "c": 3.0}, 2))

    assert second.batch.column("ingest_seq").to_pylist() == [1]
    assert second.batch.column("record_kind").to_pylist() == [KIND_COMMAND]
    assert second.channels.column("channel_id").to_pylist() == ["c"]
    assert second.channels.column("channel_key").to_pylist() == [1]
    assert second.samples.column("channel_key").to_pylist() == [0, 1]


def test_type_change_is_rejected_without_consuming_state():
    encoder = RecordingEncoder()
    encoder.encode(Measurement({"a": [1.0]}, [1]))

    with pytest.raises(ValueError, match="changed value type"):
        encoder.encode(Measurement({"new": [1.0], "a": ["x"]}, [2]))

    after = encoder.encode(Measurement({"new": [1.0]}, [3]))
    assert after.batch.column("ingest_seq").to_pylist() == [1]
    assert after.channels.column("channel_key").to_pylist() == [1]


def test_mixed_values_in_one_channel_are_rejected():
    with pytest.raises(ValueError, match="mixes"):
        RecordingEncoder().encode(Measurement({"a": [1.0, "x"]}, [1, 2]))  # type: ignore[list-item]


def test_seed_continues_sequence_and_channel_keys():
    encoder = RecordingEncoder()
    encoder.seed(7, [(0, "a", "float64"), (4, "b", "string")])

    batch = encoder.encode(Measurement({"a": [1.0], "c": [2.0]}, [1]))

    assert batch.batch.column("ingest_seq").to_pylist() == [7]
    assert batch.samples.column("channel_key").to_pylist() == [0, 5]
    assert batch.channels.column("channel_id").to_pylist() == ["c"]
    with pytest.raises(ValueError, match="changed value type"):
        encoder.encode(Measurement({"b": [1.0]}, [2]))


def test_empty_channel_does_not_fix_its_type():
    encoder = RecordingEncoder()
    assert encoder.encode(Measurement({"a": []}, [])).samples.num_rows == 0
    batch = encoder.encode(Measurement({"a": [1.0]}, [1]))
    assert batch.channels.to_pylist() == [{"channel_key": 0, "channel_id": "a", "value_kind": "float64"}]
