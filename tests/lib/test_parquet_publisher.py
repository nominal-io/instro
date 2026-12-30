import os
import threading

import pytest

pytest.importorskip("pyarrow")
duckdb = pytest.importorskip("duckdb")

import pyarrow.dataset as ds  # noqa: E402

from instro.lib.publishers.parquet_publisher import ParquetPublisher  # noqa: E402
from instro.lib.types import Command, Measurement  # noqa: E402


def _parts(directory):
    return sorted(p.name for p in directory.iterdir() if p.name.startswith("part-"))


def test_round_trip_through_pyarrow_and_duckdb(tmp_path):
    publisher = ParquetPublisher(tmp_path)
    publisher.publish(
        Measurement(
            {"v": [1.5, 2.5], "s": ["a", "b"]},
            [1_700_000_000_000_000_001, 1_700_000_000_000_000_002],
            tags={"run": "1"},
        )
    )
    publisher.publish(Command({"set": 3.0}, 1_700_000_000_000_000_003))
    publisher.close()

    rows = sorted(ds.dataset(tmp_path / "part-00000.parquet").to_table().to_pylist(), key=lambda r: r["timestamp_ns"])
    assert [r["timestamp_ns"] for r in rows] == [1_700_000_000_000_000_000 + i for i in (1, 1, 2, 2, 3)]
    assert {r["record_kind"] for r in rows} == {"measurement", "command"}

    result = duckdb.sql(
        f"SELECT timestamp_ns, value_float64, value_string, tags_json FROM read_parquet('{tmp_path}/part-*.parquet') "
        "WHERE channel IN ('v', 's') ORDER BY timestamp_ns, channel"
    ).fetchall()
    assert result == [
        (1_700_000_000_000_000_001, None, "a", '{"run": "1"}'),
        (1_700_000_000_000_000_001, 1.5, None, '{"run": "1"}'),
        (1_700_000_000_000_000_002, None, "b", '{"run": "1"}'),
        (1_700_000_000_000_000_002, 2.5, None, '{"run": "1"}'),
    ]
    assert (tmp_path / "_instro.json").exists()


def test_rolls_files_and_leaves_no_temp_files(tmp_path):
    publisher = ParquetPublisher(tmp_path, max_rows_per_file=3)
    for i in range(7):
        publisher.publish(Measurement({"x": [float(i)]}, [i]))
    publisher.close()

    assert _parts(tmp_path) == ["part-00000.parquet", "part-00001.parquet", "part-00002.parquet"]
    assert not [p for p in tmp_path.iterdir() if p.name.endswith(".tmp")]
    assert ds.dataset(tmp_path).count_rows() == 7


def test_time_based_flush_and_idempotent_close(tmp_path, caplog):
    publisher = ParquetPublisher(tmp_path, max_file_seconds=0.05)
    publisher.publish(Measurement({"x": [1.0]}, [1]))
    for _ in range(100):
        if _parts(tmp_path):
            break
        threading.Event().wait(0.05)
    assert _parts(tmp_path) == ["part-00000.parquet"]
    publisher.close()
    publisher.close()
    publisher.publish(Measurement({"x": [2.0]}, [2]))
    assert "closed" in caplog.text
    assert ds.dataset(tmp_path).count_rows() == 1


def test_reopen_continues_numbering_and_sequence(tmp_path):
    first = ParquetPublisher(tmp_path)
    first.publish(Measurement({"x": [1.0]}, [1]))
    first.publish(Measurement({"x": [2.0]}, [2]))
    first.close()
    second = ParquetPublisher(tmp_path)
    second.publish(Measurement({"x": [3.0]}, [3]))
    second.close()

    assert _parts(tmp_path) == ["part-00000.parquet", "part-00001.parquet"]
    seqs = sorted(ds.dataset(tmp_path).to_table().column("ingest_seq").to_pylist())
    assert seqs == [0, 1, 2]


def test_reopen_rejects_newer_schema(tmp_path):
    (tmp_path / "_instro.json").write_text('{"schema_version": 999}')
    with pytest.raises(ValueError, match="newer"):
        ParquetPublisher(tmp_path)


def test_concurrent_publishers_lose_nothing(tmp_path):
    publisher = ParquetPublisher(tmp_path, max_rows_per_file=50)

    def work(n):
        for i in range(100):
            publisher.publish(Measurement({f"c{n}": [float(i)]}, [i]))

    threads = [threading.Thread(target=work, args=(n,)) for n in range(8)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    publisher.close()

    table = ds.dataset(tmp_path).to_table()
    assert table.num_rows == 800
    assert len(set(table.column("ingest_seq").to_pylist())) == 800


def test_default_directories_are_unique(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    first, second = ParquetPublisher(), ParquetPublisher()
    first.close()
    second.close()
    assert first.directory != second.directory


def test_reopen_orders_parts_numerically_and_keeps_channel_types(tmp_path):
    publisher = ParquetPublisher(tmp_path)
    publisher.publish(Measurement({"x": [1.0], "s": ["a"]}, [1]))
    publisher.close()
    (tmp_path / "part-00000.parquet").rename(tmp_path / "part-100000.parquet")
    (tmp_path / "part-99999.parquet").write_bytes((tmp_path / "part-100000.parquet").read_bytes())

    reopened = ParquetPublisher(tmp_path)
    assert reopened._next_part == 100001
    with pytest.raises(ValueError, match="changed value type"):
        reopened.publish(Measurement({"x": ["oops"]}, [2]))
    reopened.close()


def test_failed_close_can_be_retried(tmp_path, monkeypatch):
    publisher = ParquetPublisher(tmp_path)
    publisher.publish(Measurement({"x": [1.0]}, [1]))
    real = os.replace
    monkeypatch.setattr(os, "replace", lambda *a: (_ for _ in ()).throw(OSError("disk")))
    with pytest.raises(OSError):
        publisher.close()
    monkeypatch.setattr(os, "replace", real)
    publisher.close()
    assert ds.dataset(tmp_path).count_rows() == 1
