import threading

import pytest

pytest.importorskip("duckdb")
pytest.importorskip("pyarrow")

import duckdb  # noqa: E402

from instro.lib.publishers.duckdb_publisher import DuckDBPublisher  # noqa: E402
from instro.lib.publishers.recording import SCHEMA_VERSION  # noqa: E402
from instro.lib.types import Command, Measurement  # noqa: E402

T0 = 1_700_000_000_123_456_789


def _query(path, sql):
    con = duckdb.connect(str(path), read_only=True)
    try:
        return con.execute(sql).fetchall()
    finally:
        con.close()


def test_round_trip_through_records_view(tmp_path):
    path = tmp_path / "out.duckdb"
    publisher = DuckDBPublisher(path)
    publisher.publish(Measurement({"v": [1.5, 2.5], "state": ["a", "b"]}, [T0, T0 + 1], tags={"run": "1"}))
    publisher.publish(Command({"set": 3.0}, T0 + 2))
    publisher.close()

    rows = _query(
        path,
        "SELECT timestamp_ns, channel, record_kind, value_float64, value_string, tags_json FROM records "
        "ORDER BY ingest_seq, channel, timestamp_ns",
    )
    assert rows == [
        (T0, "state", "measurement", None, "a", '{"run": "1"}'),
        (T0 + 1, "state", "measurement", None, "b", '{"run": "1"}'),
        (T0, "v", "measurement", 1.5, None, '{"run": "1"}'),
        (T0 + 1, "v", "measurement", 2.5, None, '{"run": "1"}'),
        (T0 + 2, "set", "command", 3.0, None, None),
    ]
    assert dict(_query(path, "SELECT key, value FROM file_info"))["schema_version"] == str(SCHEMA_VERSION)


def test_reopen_appends_and_continues_keys(tmp_path):
    path = tmp_path / "out.duckdb"
    first = DuckDBPublisher(path)
    first.publish(Measurement({"a": [1.0]}, [1]))
    first.close()

    second = DuckDBPublisher(path)
    second.publish(Measurement({"a": [2.0], "b": [3.0]}, [2]))
    second.close()

    assert _query(path, "SELECT ingest_seq FROM batches ORDER BY ingest_seq") == [(0,), (1,)]
    assert _query(path, "SELECT channel_key, channel_id FROM channels ORDER BY channel_key") == [(0, "a"), (1, "b")]
    assert _query(path, "SELECT channel, value_float64 FROM records ORDER BY timestamp_ns, channel") == [
        ("a", 1.0),
        ("a", 2.0),
        ("b", 3.0),
    ]


def test_newer_schema_is_refused(tmp_path):
    path = tmp_path / "out.duckdb"
    DuckDBPublisher(path).close()
    con = duckdb.connect(str(path))
    con.execute("UPDATE file_info SET value = ? WHERE key = 'schema_version'", [str(SCHEMA_VERSION + 1)])
    con.close()

    with pytest.raises(ValueError, match="newer"):
        DuckDBPublisher(path)


def test_close_flushes_and_is_idempotent(tmp_path, caplog):
    path = tmp_path / "out.duckdb"
    publisher = DuckDBPublisher(path, flush_rows=10**9, flush_interval=3600)
    publisher.publish(Measurement({"a": [1.0]}, [1]))
    publisher.close()
    publisher.close()

    with caplog.at_level("WARNING"):
        publisher.publish(Measurement({"a": [2.0]}, [2]))
    assert "closed" in caplog.text
    assert _query(path, "SELECT count(*) FROM records") == [(1,)]


def test_concurrent_publishers_lose_nothing(tmp_path):
    path = tmp_path / "out.duckdb"
    publisher = DuckDBPublisher(path, flush_rows=50, flush_interval=0.01)
    threads, per_thread = 8, 200

    def work(n: int) -> None:
        for i in range(per_thread):
            publisher.publish(Measurement({f"ch{n}": [float(i)]}, [i]))

    pool = [threading.Thread(target=work, args=(n,)) for n in range(threads)]
    for t in pool:
        t.start()
    for t in pool:
        t.join()
    publisher.close()

    assert _query(path, "SELECT count(*) FROM records") == [(threads * per_thread,)]
    assert _query(path, "SELECT count(DISTINCT ingest_seq) FROM batches") == [(threads * per_thread,)]


def test_failed_write_is_retried_with_its_channels(tmp_path):
    publisher = DuckDBPublisher(tmp_path / "x.duckdb", flush_interval=3600)
    publisher.publish(Measurement({"a": [1.0]}, [T0]))
    real = publisher._con
    publisher._con = type(
        "Failing",
        (),
        {
            "execute": lambda self, sql, *a: (_ for _ in ()).throw(OSError("disk"))
            if sql.startswith("INSERT")
            else real.execute(sql, *a),
            "register": lambda self, *a: real.register(*a),
            "unregister": lambda self, *a: real.unregister(*a),
        },
    )()
    with pytest.raises(OSError):
        publisher._flush()
    publisher._con = real
    publisher.publish(Measurement({"a": [2.0]}, [T0 + 1]))
    publisher.close()
    assert _query(tmp_path / "x.duckdb", "SELECT value_float64 FROM records ORDER BY timestamp_ns") == [(1.0,), (2.0,)]
