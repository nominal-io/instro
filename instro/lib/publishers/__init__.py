"""Publishers that deliver Measurement/Command data to destinations (Nominal Core/Connect, files, buffers)."""

import importlib
from typing import TYPE_CHECKING, Any

from instro.lib.publishers.files import FilePublisher
from instro.lib.publishers.nominal_connect import NominalConnectPublisher
from instro.lib.publishers.nominal_core import NominalCorePublisher
from instro.lib.publishers.plot import PlotlyPublisher
from instro.lib.publishers.publisher import (
    BasicBufferedPublisher,
    BufferedPublisher,
    Publisher,
    QueuedPublisher,
    SharedPublisher,
)

if TYPE_CHECKING:
    from instro.lib.publishers.duckdb_publisher import DuckDBPublisher
    from instro.lib.publishers.parquet_publisher import ParquetPublisher

__all__ = [
    "FilePublisher",
    "NominalConnectPublisher",
    "NominalCorePublisher",
    "PlotlyPublisher",
    "Publisher",
    "BufferedPublisher",
    "BasicBufferedPublisher",
    "QueuedPublisher",
    "SharedPublisher",
]


_STORAGE_PUBLISHERS = {
    "DuckDBPublisher": "instro.lib.publishers.duckdb_publisher",
    "ParquetPublisher": "instro.lib.publishers.parquet_publisher",
}


def __getattr__(name: str) -> Any:
    # These modules import duckdb/pyarrow (the optional `storage` extra), so load them on first use.
    if name in _STORAGE_PUBLISHERS:
        return getattr(importlib.import_module(_STORAGE_PUBLISHERS[name]), name)
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
