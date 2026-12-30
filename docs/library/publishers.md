---
myst:
  html_meta:
    description: "How instro gets data to places"
---

# Publishers

{.lead}
How instro gets data to places

## Overview

Publishers are the mechanism by which `instro` handles data coming from instruments.  In the example, we add two {py:obj}`Publishers <instro.lib.publishers.publisher.Publisher>` to a `InstroDAQ`.

### Example

```python
from instro import InstroDAQ
from instro.drivers import LabJackTSeriesDriver
from instro.lib import FilePublisher, NominalCorePublisher

publishers = [
    NominalCorePublisher(dataset_rid="ri.catalog.main.dataset.abc123"),
    FilePublisher(directory="/tmp", format="jsonl")
]

daq = InstroDAQ(
    name="myDAQ",
    driver=LabJackTSeriesDriver(device_id="440020473"),
    publishers=publishers,
)
# All data automatically streams to Nominal Core
```

Every [`Measurement` and `Command`](/library/library.md#measurements-and-commands) is now recorded by each {py:obj}`Publisher <instro.lib.publishers.publisher.Publisher>` in `publishers`. An `Instrument` will `close()` all publishers when it closes.

**Note:** Do not attach the same ordinary {py:obj}`Publisher <instro.lib.publishers.publisher.Publisher>` instance to more than one instrument. Use [`SharedPublisher`](#sharedpublisher) when multiple instruments need to publish to one underlying destination.

## Built-in Publishers

`instro` provides the following built-in publishers.

### {py:obj}`FilePublisher <instro.lib.publishers.files.FilePublisher>`

Writes measurements and commands to a local file in Avro, CSV, or JSON Lines format.

**Constructor**
```py
FilePublisher(
    directory: str | Path | None = None,              # Created if missing; defaults to ./instro-measurements
    format: Literal["json", "jsonl", "csv", "avro"] = "avro",  # Output file format
    custom_file_name: str | None = None,              # Optional base name (no extension)
    *,
    file: IO | None = None,                           # Open stream to write to instead of a file
)
```

**Example:**

```python
from instro import InstroDAQ
from instro.drivers import LabJackTSeriesDriver
from instro.lib import FilePublisher

daq = InstroDAQ(
    name="myDAQ",
    driver=LabJackTSeriesDriver(device_id="440020473"),
    publishers=[FilePublisher(directory="./captures", format="avro")],
)
```
**Format tradeoffs:**
- **`avro`** (default): Compact binary format. Uses the same schema as Nominal Core ingest, so captured files can be uploaded after the fact without transformation. Recommended for production captures.
- **`csv`**: One row per `(timestamp, channel, value, tags)` tuple. Good for quick inspection in spreadsheet tools.
- **`jsonl`**: Newline-delimited JSON, one record per publish. Recommended when you want human-readable output: each record is appended and flushed in constant time, and every flushed line is a complete record.

**Streams:** pass an open stream as `file` instead of `directory`: binary for `avro`, text for `csv` and `jsonl` (`json` is not supported). The publisher leaves the stream open. See [Publishers: publish file stream](/examples/publishers/publish_file_stream.md).

### {py:obj}`NominalCorePublisher <instro.lib.publishers.nominal_core.NominalCorePublisher>`

Sends measurement and command data to [Nominal Core](https://nominal.io/products/core) datasets.

**Constructor Parameters:**

```python
NominalCorePublisher(
    dataset: str | Dataset,          # Required: RID of your Nominal dataset, or an already-fetched nominal.core.Dataset
    batch_size: int | None = None,   # Optional: Batch size before writing
    max_wait: timedelta | None = None,  # Optional: Max time before flush
    file_fallback: pathlib.Path | None = None,  # Optional: Path of fallback file (.avro) used if network connectivity is lost.
    profile: str | None = None,      # Optional: Nominal profile name, "default" when omitted
    api_key: str | None = None,      # Optional: API key for authentication
)
```

A RID is looked up with `api_key`, or else the on-disk `profile`. A `Dataset` already carries its client's credentials, so it takes neither. Older code passes the RID as `dataset_rid=`, which still works.

After construction, `dataset`, `dataset_rid`, `client`, `profile`, `batch_size`, `max_wait`, `file_fallback`, `write_stream` and `closed` are public attributes. The API key is not stored.

**Using your own client:** fetch the dataset with it, for example to use an API key with another deployment's base URL.

```python
from nominal.core import NominalClient
from instro.lib import NominalCorePublisher

client = NominalClient.from_token("<api key>", "https://api.gov.nominal.io/api")
publisher = NominalCorePublisher(client.get_dataset("ri.catalog.main.dataset.abc123"))
```

**Example:**

```python
from instro import InstroDAQ
from instro.drivers import LabJackTSeriesDriver
from instro.lib import NominalCorePublisher

DATASET_RID = "ri.catalog.main.dataset.abc123..."

daq = InstroDAQ(
    name="myDAQ",
    driver=LabJackTSeriesDriver(device_id="440020473"),
    publishers=[NominalCorePublisher(DATASET_RID)],
)
```

:::{note}
As a shorthand, pass `dataset_rid` to the instrument to create a `NominalCorePublisher`. It uses the `default` profile, unless you also pass `nominal_profile="<name>"` or an existing `nominal_client=`.
```py
daq = InstroDAQ(
    name="myDAQ",
    driver=LabJackTSeriesDriver(device_id="440020473"),
    dataset_rid="ri.catalog...",  # Automatically creates NominalCorePublisher
    nominal_profile="staging",    # Optional: on-disk profile to use instead of "default"
)
```
`dataset_rid`, `nominal_profile` and `nominal_client` are not added as default tags.
:::

:::{note}
**backup FilePublisher** If you only need a local file as a fallback for when network connectivity to Nominal Core is lost, use the `file_fallback` parameter on `NominalCorePublisher` instead of attaching a separate `FilePublisher`.
:::

### NominalConnectPublisher

Streams real-time data to Nominal Connect for live visualization and monitoring during tests that use the Nominal Connect Desktop Application. Nominal Connect apps can also install `instro` for you; see [Using Nominal Connect](/installation.md#using-nominal-connect).

**Constructor Parameters:**

```python
from connect_python import Client

NominalConnectPublisher(
    client: Client,     # Nominal Connect client instance
    stream_id: str      # Stream identifier for Connect
)
```

**Example, from a typical Connect app:**

```python
from instro import InstroDAQ
from instro.drivers import LabJackTSeriesDriver
from instro.lib import NominalConnectPublisher

import connect_python

@connect_python.main
def main(client: connect_python.Client):
    stream_id = "myDAQ-stream"

    daq = InstroDAQ(
        name="myDAQ",
        driver=LabJackTSeriesDriver(device_id="440020473"),
        publishers=[NominalConnectPublisher(client=client, stream_id=stream_id)],
    )
```

### {py:obj}`PlotlyPublisher <instro.lib.publishers.plot.PlotlyPublisher>`

Plots measurements and commands on a [Plotly](https://plotly.com/python/) figure, one trace per channel.

**Constructor Parameters:**

```python
PlotlyPublisher(
    figure: go.Figure | go.FigureWidget | None = None,  # Optional: figure to plot on; created and displayed when omitted
    max_points: int = 10_000,                           # Points kept per channel; older points drop off the plot
    flush_interval: float = 0.1,                        # Seconds between writes to the figure
)
```

`PlotlyPublisher` requires the `plot` optional dependency: `pip install "instro[plot]"`.

**Example:**

```python
import plotly.graph_objects as go

from instro import InstroPSU
from instro.drivers import SimulatedPSU
from instro.lib import PlotlyPublisher

figure = go.Figure(layout_title_text="PSU voltage sweep")

psu = InstroPSU(
    name="myPSU",
    driver=SimulatedPSU("TCPIP0::127.0.0.1::5025::SOCKET"),
    num_channels=2,
    publishers=[PlotlyPublisher(figure)],
)
```

See [Publishers: plot with Plotly](/examples/publishers/publish_plotly.md) for a full example.

### {py:obj}`DuckDBPublisher <instro.lib.publishers.duckdb_publisher.DuckDBPublisher>`

Records measurements and commands to one [DuckDB](https://duckdb.org) file that you query with SQL. If the file exists, the publisher appends to it. Rows are written in batches, and the file is checkpointed on close.

**Constructor Parameters:**

```python
DuckDBPublisher(
    path: str | Path | None = None,   # Database file; defaults to ./instro-measurements/instro-<UTC time>.duckdb
    *,
    flush_rows: int = 10_000,         # Write a batch after this many buffered rows
    flush_interval: float = 1.0,      # Or after this many seconds
)
```

`DuckDBPublisher` requires the `storage` optional dependency: `pip install "instro[storage]"`.

**Example:**

```python
from instro import InstroPSU
from instro.drivers import SimulatedPSU
from instro.lib import DuckDBPublisher

psu = InstroPSU(
    name="myPSU",
    driver=SimulatedPSU("TCPIP0::127.0.0.1::5025::SOCKET"),
    num_channels=2,
    publishers=[DuckDBPublisher("./capture.duckdb")],
)
```

**Tradeoffs:**
- One process writes the file at a time. Open it from another process only after the publisher closes.
- A crash loses the rows not yet written. For long unattended captures, use `ParquetPublisher`.

The file holds the tables `samples`, `batches`, `channels` and `file_info`, and the `records` view described in [Recording format](#recording-format). See [Publishers: publish DuckDB](/examples/publishers/publish_duckdb.md) for a full example.

### {py:obj}`ParquetPublisher <instro.lib.publishers.parquet_publisher.ParquetPublisher>`

Records measurements and commands to a directory of [Parquet](https://parquet.apache.org) files. It starts a new `part-NNNNN.parquet` file (zstd compressed) when the current one reaches a row or time limit.

**Constructor Parameters:**

```python
ParquetPublisher(
    directory: str | Path | None = None,   # Dataset directory; defaults to ./instro-measurements/instro-<UTC time>/
    *,
    max_rows_per_file: int = 1_000_000,    # Start a new part file after this many rows
    max_file_seconds: float = 60.0,        # Or after this many seconds
)
```

`ParquetPublisher` requires the `storage` optional dependency: `pip install "instro[storage]"`.

**Example:**

```python
from instro import InstroPSU
from instro.drivers import SimulatedPSU
from instro.lib import ParquetPublisher

psu = InstroPSU(
    name="myPSU",
    driver=SimulatedPSU("TCPIP0::127.0.0.1::5025::SOCKET"),
    num_channels=2,
    publishers=[ParquetPublisher("./capture")],
)
```

**Tradeoffs:**
- Every part file you can see is complete, so you can read the directory while the capture runs, and from several processes.
- A crash loses at most the rows still in the in-memory buffer.
- Each part file uses the `records` schema in [Recording format](#recording-format). The directory also holds `_instro.json`, which records the schema version.

See [Publishers: publish Parquet](/examples/publishers/publish_parquet.md) for a full example.

### Which publisher to use

- Upload to Nominal later: `FilePublisher` with `avro`.
- Query locally with SQL: `DuckDBPublisher`.
- Long unattended captures, or several processes: `ParquetPublisher`.

## Recording format

`DuckDBPublisher` and `ParquetPublisher` share one schema. It is a stable contract: `schema_version` is 1, and a change that breaks readers raises it. The version is stored in the DuckDB `file_info` table and in `_instro.json`.

Both formats expose one row per sample in a long table named `records`. In the DuckDB file, `records` is a view over the normalized tables. In a Parquet dataset, each part file holds `records` rows.

| Column | Type | Description |
|---|---|---|
| `timestamp_ns` | int64 | Sample time, in nanoseconds since the Unix epoch. |
| `channel` | string | Channel name. |
| `record_kind` | string | `measurement` or `command`. |
| `value_float64` | float64 | Value of a numeric channel; null for a string channel. |
| `value_string` | string | Value of a string channel; null for a numeric channel. |
| `tags_json` | string | Tags of the published record as a JSON object; null when there are none. |
| `ingest_seq` | int64 | Position of the published record, counting from 0. Samples from one `Measurement` share it. |
| `ingest_time_ns` | int64 | Time the publisher received the record, in nanoseconds since the Unix epoch. |

A channel is either numeric or string, and keeps that type for the whole recording. Exactly one of `value_float64` and `value_string` is non-null in each row.

The DuckDB tables `samples`, `batches` and `channels` use the same names as instro-ui recordings, with fewer columns. Read `records` in any of these ways:

```python
import duckdb

con = duckdb.connect("./capture.duckdb", read_only=True)
df = con.sql(
    "SELECT timestamp_ns, value_float64 FROM records WHERE channel = 'myPSU.ch1.current'"
).df()

# A Parquet dataset reads the same way
df = duckdb.sql("SELECT * FROM read_parquet('./capture/part-*.parquet')").df()
```

```python
import pandas as pd
import polars as pl

df = pd.read_parquet("./capture")
lf = pl.scan_parquet("./capture/part-*.parquet")
```

## Attaching Publishers
{py:obj}`Publishers <instro.lib.publishers.publisher.Publisher>`   can be attached after Instrument construction also.

```python
...
daq = InstroDAQ(name="myDAQ", driver=LabJackTSeriesDriver(device_id="440020473"))
daq.add_publisher(NominalCorePublisher(dataset_rid="ri.catalog..."))
```

## Custom Publisher

All {py:obj}`Publisher <instro.lib.publishers.publisher.Publisher>` implementations follow a simple protocol with two required methods `publish` and `close`:

```python
from typing import Protocol

from instro.lib import Command, Measurement

class Publisher(Protocol):
    def publish(self, data: Measurement | Command, **kwargs) -> None:
        """Called each time the instrument generates data"""
        ...

    def close(self) -> None:
        """Called when the owning instrument is closed"""
        ...
```
* `publish`: returns [`Measurements` and `Commands`](/library/library.md#measurements-and-commands).
* `close`: release resources owned by the {py:obj}`Publisher <instro.lib.publishers.publisher.Publisher>`. The parent instrument calls `close()` during teardown.

 **Example**
 The example below prints to the console every time a `Measurement` is published corresponding to a predefined {abbr}`channel (A named signal for a series of measurements or computed values, example: voltage, pressure, system state.)` name.

```python
from instro.lib import Command, Measurement

class PrintChannelPublisher:
    def __init__(self, channel_name: str):
        self.channel_name = channel_name

    def publish(self, data: Measurement | Command, **kwargs) -> None:
        try:
            if isinstance(data, Measurement):
                if data.channel_data.get(self.channel_name, None):
                    print(f"{self.channel_name}: {data.latest}")
        except Exception as e:
            print(f"Error publishing data: {e}")

    def close(self) -> None:
        pass
```

## Publisher Wrappers

Publisher wrappers modify the behavior of other publishers by adding buffering, asynchronous processing, or explicit shared ownership. They are composable.

### SharedPublisher

`SharedPublisher` coordinates shared ownership of one underlying publisher across multiple instruments. The default model is still exclusive ownership: one publisher instance belongs to one instrument. Use `SharedPublisher` only when multiple instruments must publish to the same file, stream, client, or other sink.

Each instrument receives its own `SharedPublisher` handle. Closing one instrument closes only that handle. The underlying publisher closes after the last shared handle closes.

**When to use:**
- Multiple instruments should write to the same local capture file
- Multiple instruments should publish to the same custom sink
- The underlying publisher owns a resource that should stay open until all instruments finish

**Parameters:**

```python
SharedPublisher(
    publisher: Publisher  # The underlying publisher to share
)
```

**Example:**

```python
from instro.lib import FilePublisher, SharedPublisher

file_publisher = FilePublisher(directory="./captures", format="avro")
shared_publisher = SharedPublisher(file_publisher)

primary_psu.add_publisher(shared_publisher)
secondary_psu.add_publisher(shared_publisher.clone())

primary_psu.close()    # Leaves the underlying FilePublisher open.
secondary_psu.close()  # Closes the underlying FilePublisher.
```

See [Publishers: publish shared](/examples/publishers/publish_shared.md) for a full example.

### BasicBufferedPublisher

`BasicBufferedPublisher` collects data in memory and publishes in batches, reducing the overhead of frequent publish calls. It is the concrete implementation of the abstract `BufferedPublisher` base, so instantiate `BasicBufferedPublisher`.

**When to use:**
- You're making many small publish calls and want to reduce overhead
- You want to batch data before sending to a remote service
- Network or I/O latency is impacting performance

**Parameters:**

```python
BasicBufferedPublisher(
    publisher: Publisher,    # The publisher to wrap
    buffer_size: int = 1000  # Flush when buffer reaches this size
)
```

**Example:**

```python
import time
from instro import InstroPSU
from instro.drivers import SimulatedPSU
from instro.lib import BasicBufferedPublisher, Command, Measurement

# Custom publisher that prints to console
class PrintChannelPublisher:
    def __init__(self, channel_name: str):
        self.channel_name = channel_name

    def publish(self, data: Measurement | Command, **kwargs):
        if isinstance(data, Measurement):
            if data.channel_data.get(self.channel_name, None):
                print(f"{self.channel_name}: {data.latest}")

    def close(self):
        print("Publisher closed")

# Wrap the custom publisher with buffering
print_publisher = PrintChannelPublisher(channel_name="myPSU.ch1.current")
buffered_publisher = BasicBufferedPublisher(print_publisher, buffer_size=5)

psu = InstroPSU(
    name="myPSU",
    driver=SimulatedPSU("TCPIP0::127.0.0.1::5025::SOCKET"),
    num_channels=2,
)
psu.add_publisher(buffered_publisher)

psu.open()
psu.output_enable(True, channel=1)

# Console output only appears every 5 measurements (when buffer flushes)
for v in range(12):
    psu.set_voltage(v * 0.1, channel=1)
    psu.get_current(channel=1)
    time.sleep(0.1)

psu.close()  # Remaining buffer is automatically flushed
```

:::{note}
The buffer is automatically flushed when it reaches capacity or when `close()` is called, ensuring no data is lost.
:::

### QueuedPublisher

Offloads publishing to a background thread, making publish calls non-blocking and preventing slow publishers from impacting instrument operations.

**When to use:**
- Publishing is slow (network latency, disk I/O) and blocking your test loop
- You want instrument operations to proceed immediately without waiting for publish
- You need guaranteed throughput for time-critical measurements

**Parameters:**

```python
QueuedPublisher(
    publisher: Publisher,           # The publisher to wrap
    max_queue_size: int = 1000,     # Maximum queue size
    wait_for_queue: bool = False    # Wait for queue to empty on close
)
```

If the wrapped publisher raises, the error is logged and that item is dropped; the background thread keeps publishing the rest of the queue.

**Example:**

```python
import time
from instro import InstroPSU
from instro.drivers import SimulatedPSU
from instro.lib import Command, Measurement, QueuedPublisher

# Custom publisher with artificial delay to simulate slow I/O
class SlowPublisher:
    def publish(self, data: Measurement | Command, **kwargs):
        time.sleep(0.1)  # Simulate slow network or disk I/O
        print(f"Published {len(data.channel_data)} channels")

    def close(self):
        print("Publisher closed")

# Wrap the slow publisher with queuing
slow_publisher = SlowPublisher()
queued_publisher = QueuedPublisher(
    slow_publisher,
    max_queue_size=100,
    wait_for_queue=True  # Ensure all data is sent before closing
)

psu = InstroPSU(
    name="myPSU",
    driver=SimulatedPSU("TCPIP0::127.0.0.1::5025::SOCKET"),
    num_channels=2,
)
psu.add_publisher(queued_publisher)

psu.open()
psu.output_enable(True, channel=1)

# Publishing happens in background - no blocking!
for v in range(10):
    start = time.time()
    psu.set_voltage(v, channel=1)
    psu.get_current(channel=1)
    print(f"Loop iteration: {time.time() - start:.4f}s")  # Very fast!

psu.close()  # Waits for queue to empty before closing
```

:::{tip}
Using `QueuedPublisher` can dramatically improve test performance when publishing is a bottleneck. The background thread handles all I/O while your test continues uninterrupted.
:::
