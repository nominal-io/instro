"""Example: Publishers: publish DuckDB.

Demonstrates recording measurements to a local DuckDB file (DuckDBPublisher), then querying it.
VirtualDMM simulates readings in-process, so this runs as-is.

Requires the storage extra:
    pip install "instro[storage]"
"""

import duckdb

from instro import InstroDMM, MeasurementFunction
from instro.drivers import VirtualDMM
from instro.lib import DuckDBPublisher

publisher = DuckDBPublisher("./captures/dmm_capture.duckdb")

driver = VirtualDMM({MeasurementFunction.DC_VOLTAGE: 3.3})
with InstroDMM(name="myDMM", driver=driver, publishers=[publisher]) as dmm:
    for _ in range(5):
        dmm.read_dc_voltage()
        dmm.read_resistance()

# The publisher flushed and closed with the instrument, so the file is ready to query
con = duckdb.connect(str(publisher.path), read_only=True)
print(f"Wrote {publisher.path}:")
print(
    con.execute(
        "SELECT channel, count(*) AS samples, avg(value_float64) AS mean FROM records GROUP BY channel ORDER BY channel"
    ).fetchall()
)
con.close()
