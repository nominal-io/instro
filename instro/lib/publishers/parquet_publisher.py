"""Publisher that records Measurement/Command data as a directory of Parquet files (requires ``instro[storage]``)."""

from __future__ import annotations

import importlib.metadata
import json
import logging
import os
import threading
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path

from instro.lib import _display
from instro.lib.types import Command, Measurement

try:
    import pyarrow as pa
    import pyarrow.parquet as pq

    from instro.lib.publishers.recording import SCHEMA_VERSION, VALUE_FLOAT, VALUE_STRING, RecordingEncoder
except ImportError as e:
    raise ImportError('ParquetPublisher requires the storage extra: pip install "instro[storage]"') from e

logger = logging.getLogger(__name__)

METADATA_FILE = "_instro.json"
FORMAT_NAME = "instro-records"


class ParquetPublisher:
    """Record Measurement/Command data as a dataset of Parquet files.

    The directory holds ``part-00000.parquet``, ``part-00001.parquet``, ... in the long ``RECORDS`` schema
    (zstd-compressed), plus ``_instro.json`` with the schema version. Read it with
    ``duckdb.read_parquet('<dir>/part-*.parquet')`` or ``pyarrow.dataset.dataset(<dir>)``.

    Data is buffered in memory and written as a whole file when the buffer reaches ``max_rows_per_file`` rows
    or its oldest row is ``max_file_seconds`` old. Each file is written under a temporary name and renamed
    into place, so every ``part-*.parquet`` is complete and valid even if the process crashes. A crash loses
    at most the one unflushed buffer: up to ``max_rows_per_file`` rows or ``max_file_seconds`` of data.

    Reopening a directory continues the part numbering and ``ingest_seq``. Thread-safe.

    Requires the ``storage`` extra (``pip install "instro[storage]"``).
    """

    def __init__(
        self,
        directory: str | Path | None = None,
        *,
        max_rows_per_file: int = 1_000_000,
        max_file_seconds: float = 60.0,
    ) -> None:
        """Open or create the dataset directory.

        Args:
            directory: Dataset directory, created if missing. Defaults to
                ``instro-measurements/instro-<UTC timestamp>-<random suffix>`` in the current working directory.
            max_rows_per_file: Buffered rows that trigger a write.
            max_file_seconds: Age of the oldest buffered row that triggers a write.

        Raises:
            ValueError: If a limit is not positive, or the directory was written with a newer schema version.
        """
        if max_rows_per_file < 1 or max_file_seconds <= 0:
            raise ValueError("max_rows_per_file and max_file_seconds must be positive")
        if directory is None:
            stamp = datetime.now(timezone.utc).strftime("%Y-%m-%d-%H-%M-%S")
            directory = Path.cwd() / "instro-measurements" / f"instro-{stamp}-{uuid.uuid4().hex[:6]}"
        self.directory = Path(directory)
        self.directory.mkdir(parents=True, exist_ok=True)
        self.max_rows_per_file = max_rows_per_file
        self.max_file_seconds = max_file_seconds

        self._lock = threading.Lock()
        self._write_lock = threading.Lock()
        self._encoder = RecordingEncoder()
        self._tables: list[pa.Table] = []
        self._rows = 0
        self._oldest = 0.0
        self._error: BaseException | None = None
        self._closed = False
        self._stop = threading.Event()

        self._check_metadata()
        for stale in self.directory.glob(".part-*.tmp"):
            stale.unlink()
        parts = sorted(self.directory.glob("part-*.parquet"), key=self._part_number)
        self._next_part = self._part_number(parts[-1]) + 1 if parts else 0
        if parts:
            self._encoder.seed(self._last_seq(parts[-1]) + 1, self._channel_kinds(parts))

        self._timer = threading.Thread(target=self._flush_loop, name="ParquetPublisher-flush", daemon=True)
        self._timer.start()

    def publish(self, data: Measurement | Command, **kwargs) -> None:
        """Buffer one Measurement or Command, writing a file if the buffer is full.

        Raises:
            Exception: Any error from an earlier background write.
        """
        with self._lock:
            if self._closed:
                logger.warning(
                    "Dropping publish request because ParquetPublisher is closed (directory=%s)", self.directory
                )
                return
            self._raise_pending_error()
            table = self._encoder.encode(data).records
            if not self._tables:
                self._oldest = time.monotonic()
            self._tables.append(table)
            self._rows += table.num_rows
            full = self._rows >= self.max_rows_per_file
        if full:
            self._flush()

    def open(self) -> None:
        # The directory opens in __init__; kept so callers of open() do not break
        pass

    def close(self) -> None:
        """Write the last buffer and stop the background thread.

        Closing again does nothing, unless the last write failed: then it retries that write.

        Raises:
            Exception: Any error from a background write, or from writing the last buffer.
        """
        with self._lock:
            if self._closed and not self._tables:
                return
            self._closed = True
        self._stop.set()
        if threading.current_thread() is not self._timer:
            self._timer.join()
        self._flush()
        with self._lock:
            self._raise_pending_error()

    def __repr__(self) -> str:
        """Name the directory this publisher writes to."""
        return f"ParquetPublisher(directory={str(self.directory)!r})"

    def _display_summary(self) -> str:
        return f"parquet dataset {_display.code(self.directory)}"

    def _repr_html_(self) -> str | None:
        """Show the directory this publisher writes to."""
        return _display.render(
            kind="ParquetPublisher",
            title=self.directory.name,
            fallback=repr(self),
            fields=[("Path", _display.code(self.directory)), ("Format", "parquet")],
        )

    def _raise_pending_error(self) -> None:
        """Raise the stored background error. Callers hold ``_lock``."""
        error, self._error = self._error, None
        if error is not None:
            raise error

    def _check_metadata(self) -> None:
        path = self.directory / METADATA_FILE
        if path.exists():
            version = json.loads(path.read_text()).get("schema_version", 0)
            if version > SCHEMA_VERSION:
                raise ValueError(
                    f"{self.directory} uses schema version {version}, newer than the supported {SCHEMA_VERSION}; "
                    "upgrade instro"
                )
            return
        meta = {"schema_version": SCHEMA_VERSION, "format": FORMAT_NAME, "instro_version": _instro_version()}
        tmp = path.with_name(f".{METADATA_FILE}.tmp")
        tmp.write_text(json.dumps(meta, indent=2))
        os.replace(tmp, path)

    @staticmethod
    def _part_number(part: Path) -> int:
        return int(part.stem.removeprefix("part-"))

    @staticmethod
    def _channel_kinds(parts: list[Path]) -> list[tuple[int, str, str]]:
        """Read each channel's value type from existing parts, numbering channels in first-seen order."""
        kinds: dict[str, str] = {}
        for part in parts:
            counts = (
                pq.read_table(part, columns=["channel", "value_float64"])
                .group_by("channel")
                .aggregate([("value_float64", "count")])
            )
            for name, floats in zip(counts["channel"].to_pylist(), counts["value_float64_count"].to_pylist()):
                if floats or name not in kinds:
                    kinds[name] = VALUE_FLOAT if floats else VALUE_STRING
        return [(key, name, kind) for key, (name, kind) in enumerate(kinds.items())]

    @staticmethod
    def _last_seq(part: Path) -> int:
        column = pq.read_table(part, columns=["ingest_seq"]).column("ingest_seq")
        return max(column.to_pylist(), default=-1)

    def _flush_loop(self) -> None:
        poll = min(1.0, max(0.01, self.max_file_seconds / 4))
        while not self._stop.wait(poll):
            with self._lock:
                due = bool(self._tables) and time.monotonic() - self._oldest >= self.max_file_seconds
            if due:
                self._flush(background=True)

    def _flush(self, background: bool = False) -> None:
        """Write the buffered rows as the next part file. Writes happen one at a time, in part order."""
        with self._write_lock:
            with self._lock:
                tables, self._tables, self._rows = self._tables, [], 0
            if not tables:
                return
            final = self.directory / f"part-{self._next_part:05d}.parquet"
            tmp = self.directory / f".{final.name}.tmp"
            try:
                with open(tmp, "wb") as f:
                    pq.write_table(pa.concat_tables(tables), f, compression="zstd")
                    f.flush()
                    os.fsync(f.fileno())
                os.replace(tmp, final)
            except BaseException as e:
                tmp.unlink(missing_ok=True)
                with self._lock:
                    self._tables = tables + self._tables
                    self._rows = sum(t.num_rows for t in self._tables)
                    if background:
                        self._error = e
                        return
                raise
            self._next_part += 1


def _instro_version() -> str | None:
    try:
        return importlib.metadata.version("instro")
    except importlib.metadata.PackageNotFoundError:
        return None
