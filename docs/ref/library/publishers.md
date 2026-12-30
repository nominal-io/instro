# Publishers

## Publisher Protocol & Base Classes

```{eval-rst}
.. autosummary::
   :toctree: .
   :nosignatures:

   ~instro.lib.publishers.publisher.Publisher
   ~instro.lib.publishers.publisher.BufferedPublisher
   ~instro.lib.publishers.publisher.BasicBufferedPublisher
   ~instro.lib.publishers.publisher.QueuedPublisher
   ~instro.lib.publishers.publisher.SharedPublisher
```

## File Publishers

```{eval-rst}
.. autosummary::
   :toctree: .
   :nosignatures:

   ~instro.lib.publishers.files.FilePublisher
   ~instro.lib.publishers.files.FileWriter
   ~instro.lib.publishers.files.JsonFileWriter
   ~instro.lib.publishers.files.JsonlFileWriter
   ~instro.lib.publishers.files.CsvFileWriter
   ~instro.lib.publishers.files.AvroFileWriter
```

## Nominal Core Publisher

```{eval-rst}
.. autosummary::
   :toctree: .
   :nosignatures:

   ~instro.lib.publishers.nominal_core.NominalCorePublisher
```

## Nominal Connect Publisher

```{eval-rst}
.. autosummary::
   :toctree: .
   :nosignatures:

   ~instro.lib.publishers.nominal_connect.NominalConnectPublisher
```

## Plotly Publisher

```{eval-rst}
.. autosummary::
   :toctree: .
   :nosignatures:

   ~instro.lib.publishers.plot.PlotlyPublisher
```

## DuckDB and Parquet Publishers

```{eval-rst}
.. autosummary::
   :toctree: .
   :nosignatures:

   ~instro.lib.publishers.duckdb_publisher.DuckDBPublisher
   ~instro.lib.publishers.parquet_publisher.ParquetPublisher
```

## Recording Format

```{eval-rst}
.. autosummary::
   :toctree: .
   :nosignatures:

   ~instro.lib.publishers.recording.RecordingEncoder
   ~instro.lib.publishers.recording.EncodedBatch
```

## Channel Buffers

```{eval-rst}
.. autosummary::
   :toctree: .
   :nosignatures:

   ~instro.lib.publishers.channel_buffer.ChannelBufferPublisher
   ~instro.lib.publishers.channel_buffer.DequeInMemoryPublisher
   ~instro.lib.publishers.channel_buffer.NumpyInMemoryPublisher
   ~instro.lib.publishers.channel_buffer.NumpyRingBuffer
   ~instro.lib.publishers.channel_buffer.ChannelNotFoundError
   ~instro.lib.publishers.channel_buffer.ChannelValueTimeoutError
```
