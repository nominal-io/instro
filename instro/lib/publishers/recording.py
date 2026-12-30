"""Shared on-disk schema and encoder for the DuckDB and Parquet publishers (requires ``instro[storage]``)."""

from __future__ import annotations

import json
import time
from collections.abc import Iterable
from dataclasses import dataclass, field

import pyarrow as pa

from instro.lib.types import Command, Measurement

SCHEMA_VERSION = 1

KIND_MEASUREMENT = "measurement"
KIND_COMMAND = "command"
VALUE_FLOAT = "float64"
VALUE_STRING = "string"

SAMPLES = pa.schema(
    [
        ("ingest_seq", pa.int64()),
        ("channel_key", pa.int32()),
        ("sample_index", pa.int32()),
        ("timestamp_ns", pa.int64()),
        ("value_float64", pa.float64()),
        ("value_string", pa.string()),
    ]
)
BATCHES = pa.schema(
    [
        ("ingest_seq", pa.int64()),
        ("record_kind", pa.string()),
        ("tags_json", pa.string()),
        ("ingest_time_ns", pa.int64()),
    ]
)
CHANNELS = pa.schema(
    [
        ("channel_key", pa.int32()),
        ("channel_id", pa.string()),
        ("value_kind", pa.string()),
    ]
)
RECORDS = pa.schema(
    [
        ("timestamp_ns", pa.int64()),
        ("channel", pa.string()),
        ("record_kind", pa.string()),
        ("value_float64", pa.float64()),
        ("value_string", pa.string()),
        ("tags_json", pa.string()),
        ("ingest_seq", pa.int64()),
        ("ingest_time_ns", pa.int64()),
    ]
)

RECORDS_VIEW_SQL = """
CREATE OR REPLACE VIEW records AS
SELECT s.timestamp_ns, c.channel_id AS channel, b.record_kind, s.value_float64, s.value_string,
       b.tags_json, s.ingest_seq, b.ingest_time_ns
FROM samples s
JOIN channels c USING (channel_key)
JOIN batches b USING (ingest_seq)
"""


@dataclass
class EncodedBatch:
    """One published ``Measurement`` or ``Command`` as Arrow tables.

    ``channels`` holds only channels first seen in this batch. ``records`` is the same data denormalized
    to the long ``RECORDS`` schema.
    """

    samples: pa.Table
    batch: pa.Table
    channels: pa.Table
    records: pa.Table


@dataclass
class RecordingEncoder:
    """Turn published data into Arrow tables, assigning ``ingest_seq`` and ``channel_key`` in order."""

    _next_seq: int = 0
    _channel_keys: dict[str, int] = field(default_factory=dict)
    _channel_kinds: dict[str, str] = field(default_factory=dict)

    def seed(self, next_seq: int, channels: Iterable[tuple[int, str, str]]) -> None:
        """Continue an existing recording: start at ``next_seq`` and reuse ``(channel_key, channel_id, value_kind)`` rows."""
        self._next_seq = next_seq
        for key, name, value_kind in channels:
            self._channel_keys[name] = key
            self._channel_kinds[name] = value_kind

    def encode(self, data: Measurement | Command, ingest_time_ns: int | None = None) -> EncodedBatch:
        """Encode one record.

        Raises:
            TypeError: If ``data`` is not a ``Measurement`` or ``Command``.
            ValueError: If a channel mixes float and string values, or changes type between calls.
        """
        columns: dict[str, tuple[list[float | str], list[int]]]
        if isinstance(data, Measurement):
            kind = KIND_MEASUREMENT
            columns = {name: (list(values), list(data.timestamps)) for name, values in data.channel_data.items()}
        elif isinstance(data, Command):
            kind = KIND_COMMAND
            columns = {name: ([value], [data.timestamp]) for name, value in data.channel_data.items()}
        else:
            raise TypeError(f"Cannot encode {type(data).__name__}; expected Measurement or Command")

        seq = self._next_seq
        now = time.time_ns() if ingest_time_ns is None else ingest_time_ns
        tags_json = json.dumps(data.tags, sort_keys=True) if data.tags else None

        new_channels: list[tuple[int, str, str]] = []
        keys: list[int] = []
        indexes: list[int] = []
        stamps: list[int] = []
        floats: list[float | None] = []
        strings: list[str | None] = []
        names: list[str] = []
        pending_kinds: dict[str, str] = {}
        for name, (values, timestamps) in columns.items():
            if not values:
                continue
            value_kind = self._kind_of(values, name)
            known = self._channel_kinds.get(name, value_kind)
            if known != value_kind:
                raise ValueError(f"Channel '{name}' changed value type from {known} to {value_kind}")
            pending_kinds[name] = value_kind
            key = self._channel_keys.get(name)
            if key is None:
                key = max(self._channel_keys.values(), default=-1) + 1 + len(new_channels)
                new_channels.append((key, name, value_kind))
            for index, (value, stamp) in enumerate(zip(values, timestamps, strict=True)):
                keys.append(key)
                names.append(name)
                indexes.append(index)
                stamps.append(stamp)
                floats.append(float(value) if value_kind == VALUE_FLOAT else None)
                strings.append(str(value) if value_kind == VALUE_STRING else None)

        for key, name, value_kind in new_channels:
            self._channel_keys[name] = key
        self._channel_kinds.update(pending_kinds)
        self._next_seq += 1
        rows = len(keys)
        seqs = [seq] * rows
        return EncodedBatch(
            samples=pa.table([seqs, keys, indexes, stamps, floats, strings], schema=SAMPLES),
            batch=pa.table([[seq], [kind], [tags_json], [now]], schema=BATCHES),
            channels=pa.table(
                [[c[0] for c in new_channels], [c[1] for c in new_channels], [c[2] for c in new_channels]],
                schema=CHANNELS,
            ),
            records=pa.table(
                [stamps, names, [kind] * rows, floats, strings, [tags_json] * rows, seqs, [now] * rows],
                schema=RECORDS,
            ),
        )

    @staticmethod
    def _kind_of(values: list[float | str], name: str) -> str:
        if all(isinstance(v, str) for v in values):
            return VALUE_STRING
        if any(isinstance(v, str) for v in values):
            raise ValueError(f"Channel '{name}' mixes string and numeric values")
        return VALUE_FLOAT
