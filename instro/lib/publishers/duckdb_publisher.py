"""Publisher that records Measurement/Command data in a DuckDB file."""

from __future__ import annotations

import logging
import threading
import time
from datetime import datetime, timezone
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path

from instro.lib import _display
from instro.lib.types import Command, Measurement

try:
    import duckdb  # type: ignore[import-not-found, import-untyped, unused-ignore]
    import pyarrow as pa

    from instro.lib.publishers.recording import (
        BATCHES,
        CHANNELS,
        RECORDS_VIEW_SQL,
        SAMPLES,
        SCHEMA_VERSION,
        EncodedBatch,
        RecordingEncoder,
    )
except ImportError as e:
    raise ImportError(
        'DuckDBPublisher requires the "storage" extra. Install it with: pip install "instro[storage]"'
    ) from e

logger = logging.getLogger(__name__)

_TABLES = (("samples", SAMPLES), ("batches", BATCHES), ("channels", CHANNELS))


def _create_table_sql(name: str) -> str:
    # Create from an empty Arrow table so the column types come from the shared schema
    return f"CREATE TABLE IF NOT EXISTS {name} AS SELECT * FROM _schema_{name} WHERE false"


class DuckDBPublisher:
    """Record Measurement/Command data in a DuckDB file.

    Requires the ``storage`` extra (``pip install "instro[storage]"``). Data is buffered in memory and appended in
    batches. Query the ``records`` view for one row per sample, or the ``samples``, ``batches``, and ``channels``
    tables for the normalized data. Opening an existing file appends to it.
    """

    def __init__(
        self,
        path: str | Path | None = None,
        *,
        flush_rows: int = 10_000,
        flush_interval: float = 1.0,
    ) -> None:
        """Open or create the DuckDB file and start the background flush thread.

        Args:
            path: DuckDB file to write. Defaults to ``instro-measurements/instro-<UTC timestamp>.duckdb`` in the
                current working directory. Parent directories are created if missing.
            flush_rows: Write the buffer once it holds this many samples.
            flush_interval: Write the buffer at least this many seconds after the last write.

        Raises:
            ValueError: If the file was written by a newer version of instro.
        """
        if path is None:
            path = Path.cwd() / "instro-measurements" / f"instro-{datetime.now(timezone.utc):%Y-%m-%d-%H-%M-%S}.duckdb"
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._flush_rows = flush_rows
        self._flush_interval = flush_interval

        self._lock = threading.Lock()
        self._write_lock = threading.Lock()
        self._buffer: list[EncodedBatch] = []
        self._buffered_rows = 0
        self._error: BaseException | None = None
        self._closed = False
        self._encoder = RecordingEncoder()

        self._con = duckdb.connect(str(self.path))
        try:
            self._init_schema()
        except BaseException:
            self._con.close()
            raise

        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._run, name="DuckDBPublisher-flush", daemon=True)
        self._thread.start()

    def _init_schema(self) -> None:
        con = self._con
        con.execute("CREATE TABLE IF NOT EXISTS file_info (key VARCHAR PRIMARY KEY, value VARCHAR)")
        rows = con.execute("SELECT value FROM file_info WHERE key = 'schema_version'").fetchall()
        if rows and int(rows[0][0]) > SCHEMA_VERSION:
            raise ValueError(
                f"{self.path} has instro schema version {rows[0][0]}, newer than the supported version "
                f"{SCHEMA_VERSION}. Upgrade instro to open it."
            )
        for name, schema in _TABLES:
            con.register(f"_schema_{name}", schema.empty_table())
            con.execute(_create_table_sql(name))
            con.unregister(f"_schema_{name}")
        try:
            instro_version = version("instro")
        except PackageNotFoundError:
            instro_version = "unknown"
        con.execute(
            "INSERT OR IGNORE INTO file_info VALUES ('schema_version', ?), ('instro_version', ?)",
            [str(SCHEMA_VERSION), instro_version],
        )
        con.execute(RECORDS_VIEW_SQL)

        next_seq = con.execute("SELECT coalesce(max(ingest_seq) + 1, 0) FROM batches").fetchall()
        channels = con.execute("SELECT channel_key, channel_id, value_kind FROM channels").fetchall()
        self._encoder.seed(int(next_seq[0][0]), channels)

    def publish(self, data: Measurement | Command, **kwargs) -> None:
        """Buffer data, writing the buffer if it is full.

        Raises:
            ValueError: If a channel mixes float and string values, or changes type between calls.
            Exception: The error from an earlier failed write, if any.
        """
        with self._lock:
            if self._closed:
                logger.warning("Dropping publish request because DuckDBPublisher is closed (path=%s)", self.path)
                return
            self._raise_pending_error()
            encoded = self._encoder.encode(data)
            self._buffer.append(encoded)
            self._buffered_rows += encoded.samples.num_rows
            full = self._buffered_rows >= self._flush_rows
        if full:
            self._flush()

    def close(self) -> None:
        """Write the buffer, checkpoint, and close the file. Later calls do nothing.

        Raises:
            Exception: The error from a failed write, if any. The file is closed regardless.
        """
        with self._lock:
            if self._closed:
                return
            self._closed = True
        self._stop.set()
        if self._thread is not threading.current_thread():
            self._thread.join()
        try:
            self._flush()
            with self._write_lock:
                self._con.execute("CHECKPOINT")
        except Exception as e:
            with self._lock:
                earlier, self._error = self._error, None
            if earlier is not None:
                raise e from earlier
            raise
        finally:
            self._con.close()
        with self._lock:
            self._raise_pending_error()

    def _raise_pending_error(self) -> None:
        error, self._error = self._error, None
        if error is not None:
            raise error

    def _run(self) -> None:
        while not self._stop.wait(self._flush_interval):
            try:
                self._flush()
            except Exception as e:
                logger.exception("DuckDBPublisher background flush failed (path=%s)", self.path)
                with self._lock:
                    self._error = e

    def _flush(self) -> None:
        with self._write_lock:
            with self._lock:
                pending, self._buffer, self._buffered_rows = self._buffer, [], 0
            if not pending:
                return
            tables = {
                "samples": [b.samples for b in pending],
                "batches": [b.batch for b in pending],
                "channels": [b.channels for b in pending],
            }
            con = self._con
            con.execute("BEGIN")
            try:
                for name, parts in tables.items():
                    con.register("_pending", pa.concat_tables(parts))
                    # name is one of the fixed keys of `tables` above, never user input
                    con.execute(f"INSERT INTO {name} SELECT * FROM _pending")  # nosemgrep
                    con.unregister("_pending")
                con.execute("COMMIT")
            except BaseException:
                try:
                    con.execute("ROLLBACK")
                except Exception:
                    logger.exception("DuckDBPublisher ROLLBACK failed (path=%s)", self.path)
                # Put the batches back so the rows, and the channel rows they carry, are retried
                with self._lock:
                    self._buffer = pending + self._buffer
                    self._buffered_rows = sum(b.samples.num_rows for b in self._buffer)
                raise

    def __repr__(self) -> str:
        """Name the file this publisher writes to."""
        return f"DuckDBPublisher(path={str(self.path)!r})"

    def _display_summary(self) -> str:
        return f"DuckDB file {_display.code(self.path)}"

    def _repr_html_(self) -> str | None:
        """Show the file this publisher writes to."""
        return _display.render(
            kind="DuckDBPublisher",
            title=self.path.name,
            fallback=repr(self),
            fields=[("Path", _display.code(self.path))],
        )
