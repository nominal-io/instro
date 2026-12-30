"""Example: Publishers: publish Parquet.

Records a virtual DMM to a Parquet dataset (ParquetPublisher), then queries it with DuckDB.
Requires the storage extra: pip install "instro[storage]"
"""

import duckdb

from instro import InstroDMM, MeasurementFunction
from instro.drivers import VirtualDMM
from instro.lib import ParquetPublisher

publisher = ParquetPublisher(directory="./captures/parquet", max_rows_per_file=1000)

with InstroDMM(name="myDMM", driver=VirtualDMM({MeasurementFunction.DC_VOLTAGE: 3.3}), publishers=[publisher]) as dmm:
    for _ in range(5):
        dmm.read_dc_voltage()

print(
    duckdb.sql(
        f"SELECT channel, count(*) AS samples, avg(value_float64) AS mean "
        f"FROM read_parquet('{publisher.directory}/part-*.parquet') GROUP BY channel"
    )
)
